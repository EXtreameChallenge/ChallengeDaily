"""R18: 联网搜索（web_search）+ 深度思考（deep_think）契约回归。

独立可跑说明：本文件不导入 routes 包 __init__ / server。Linux 环境下
routes 包初始化链路会拉起 services/app_tracker（依赖 ctypes.windll），
属已知环境阻断；routes.chat 通过预置空 routes 包桩直接加载，并重载
openai/screenshot/prompt 等顶层重依赖桩，绕过 Windows 链路。

运行：
    python3 -m pytest tests/test_r18_websearch_deepthink.py -q --noconftest -o addopts=""
"""
import json
import os
import sys
import tempfile
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CHALLENGE_DAILY_DATA_DIR", tempfile.mkdtemp(prefix="cd_r18_"))

# ── 预置 routes 包桩，避免触发 routes/__init__.py 的 Windows 依赖链 ──
# 收集阶段即还原：空桩若留在 sys.modules，后续测试模块的 `import screenshot`
# 会绑定到空桩（单跑通过、全量跑才暴露的顺序污染）。
_orig_stubbed = {n: sys.modules.get(n) for n in ("routes", "openai", "screenshot", "prompt")}
_routes_pkg = types.ModuleType("routes")
_routes_pkg.__path__ = [str(ROOT / "routes")]
sys.modules["routes"] = _routes_pkg

# ── ai_client 顶层重依赖桩（openai 包在 Linux 测试环境未安装）──
def _stub_module(name: str, **attrs) -> None:
    m = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(m, key, value)
    sys.modules[name] = m


_stub_module("openai", OpenAI=object)
_stub_module("screenshot", encode_image_to_base64=lambda *a, **k: "")
_stub_module("prompt", SYSTEM_PROMPT="", build_user_prompt=lambda *a, **k: "")

from legacy_aliases import install  # noqa: E402

install()

import db  # noqa: E402
import core.config as config  # noqa: E402
import services.web_search as web_search  # noqa: E402
import services.deep_thinking as deep_thinking  # noqa: E402
import routes.chat as chat_mod  # noqa: E402

# 模块体尾部还原被桩占用的顶层模块，避免污染全量收集。
for _n, _o in _orig_stubbed.items():
    if _o is not None:
        sys.modules[_n] = _o
    else:
        sys.modules.pop(_n, None)


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """把 DB_PATH 指到临时文件并完成迁移初始化（镜像 conftest 的 temp_db）。"""
    db_path = tmp_path / "r18.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.close_thread_conn()
    db._wal_initialized = False
    db.init_db()
    yield db_path
    db.close_thread_conn()
    db._wal_initialized = False


# ═══════════════════════════════════════════════════════════════
# web_search 服务层
# ═══════════════════════════════════════════════════════════════


class _FakeDDGS:
    def __init__(self, raw=None, raises=None):
        self._raw = raw or []
        self._raises = raises

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def text(self, query, **kwargs):
        if self._raises:
            raise self._raises
        return self._raw


def _install_ddgs(monkeypatch, raw=None, raises=None):
    fake = types.ModuleType("ddgs")
    fake.DDGS = lambda *a, **k: _FakeDDGS(raw=raw, raises=raises)
    monkeypatch.setitem(sys.modules, "ddgs", fake)


def test_search_ok_sources_structure(monkeypatch):
    """搜索成功：来源含 title/url/snippet，URL 为 http/https 且去重。"""
    raw = [
        {"title": "A 文档", "href": "https://example.com/a", "body": "摘要甲"},
        {"title": "B 文档", "url": "https://example.com/b", "body": "摘要乙"},
        {"title": "A 重复", "href": "https://example.com/a", "body": "重复"},
    ]
    _install_ddgs(monkeypatch, raw=raw)
    monkeypatch.setattr(web_search, "_fetch_excerpt", lambda url: "抽取正文")

    result = web_search.search_web("Flask SSE")
    assert result.status == "ok"
    assert len(result.sources) == 2
    for src in result.sources:
        assert src["url"].startswith(("http://", "https://"))
        assert "title" in src and "snippet" in src


def test_search_error_on_engine_failure(monkeypatch):
    """四级回退全部失败：status=error，sources 必为空（禁止空列表假成功）。"""

    class _Timeout(Exception):
        pass

    _install_ddgs(monkeypatch, raises=_Timeout("startpage timed out"))

    def _bing_raise(query, max_results=6):
        raise _Timeout("cn.bing.com timed out")

    monkeypatch.setattr(web_search, "_bing_search", _bing_raise)
    monkeypatch.setattr(web_search, "_baidu_search", lambda query, max_results=6: [])
    monkeypatch.setattr(web_search, "_sogou_search", lambda query, max_results=6: [])
    result = web_search.search_web("任意问题")
    assert result.status == "error"
    assert result.sources == []
    assert result.error and ("ddgs" in result.error or "bing" in result.error)


def test_search_empty_query_error(monkeypatch):
    """空查询直接报错，不调用搜索引擎。"""
    called = {"n": 0}

    class _CountingDDGS(_FakeDDGS):
        def text(self, query, **kwargs):
            called["n"] += 1
            return []

    fake = types.ModuleType("ddgs")
    fake.DDGS = lambda *a, **k: _CountingDDGS()
    monkeypatch.setitem(sys.modules, "ddgs", fake)

    result = web_search.search_web("   ")
    assert result.status == "error"
    assert called["n"] == 0


def test_search_error_when_no_valid_url(monkeypatch):
    """结果里没有合法 http(s) URL 且 Bing 回退也无结果：按失败处理。"""
    raw = [
        {"title": "非法链接", "href": "javascript:alert(1)", "body": "x"},
        {"title": "缺 URL", "body": "y"},
    ]
    _install_ddgs(monkeypatch, raw=raw)
    monkeypatch.setattr(web_search, "_bing_search", lambda query, max_results=6: [])
    monkeypatch.setattr(web_search, "_baidu_search", lambda query, max_results=6: [])
    monkeypatch.setattr(web_search, "_sogou_search", lambda query, max_results=6: [])
    result = web_search.search_web("问题")
    assert result.status == "error"
    assert result.sources == []


def test_build_sources_context_numbering():
    """来源上下文按 [n] 编号，含 URL 与引用约束。"""
    sources = [
        {"title": "甲", "url": "https://example.com/1", "snippet": "s1"},
        {"title": "乙", "url": "https://example.com/2", "snippet": "s2"},
    ]
    ctx = web_search.build_sources_context(sources)
    assert "[1] 甲" in ctx and "https://example.com/1" in ctx
    assert "[2] 乙" in ctx and "https://example.com/2" in ctx
    assert "[n]" in ctx  # 引用约束说明
    assert web_search.build_sources_context([]) == ""


# ── be3b: cn.bing.com 直连回退与解析 ──

_BING_HTML_TWO = """
<html><body><ol id="b_results">
<li class="b_algo">
  <h2><a href="https://example.com/flask">Flask 框架指南</a></h2>
  <div class="b_caption"><p>Flask 是一个轻量 Python Web 框架。</p></div>
</li>
<li class="b_algo">
  <h2><a href="https://example.com/sse">SSE 流式输出教程</a></h2>
  <div class="b_caption"><p>Server-Sent Events 用于服务端推送。</p></div>
</li>
</ol></body></html>
"""


def test_parse_bing_html_basic():
    """Bing 结果页解析：标题/URL/摘要与 b_algo 结构对应。"""
    records = web_search._parse_bing_html(_BING_HTML_TWO)
    assert len(records) == 2
    assert records[0]["title"] == "Flask 框架指南"
    assert records[0]["url"] == "https://example.com/flask"
    assert "轻量" in records[0]["snippet"]
    assert records[1]["url"] == "https://example.com/sse"


def test_parse_bing_html_skips_invalid_and_dedup():
    """非法协议链接跳过，同 URL 去重。"""
    html = """
    <li class="b_algo"><h2><a href="javascript:alert(1)">脚本链接</a></h2></li>
    <li class="b_algo"><h2><a href="https://example.com/a">合法 A</a></h2><p>摘要 A</p></li>
    <li class="b_algo"><h2><a href="https://example.com/a">重复 A</a></h2><p>重复</p></li>
    """
    records = web_search._parse_bing_html(html)
    assert len(records) == 1
    assert records[0]["url"] == "https://example.com/a"


def test_parse_bing_html_empty_page():
    """无 b_algo 结构的页面返回空列表，不伪造结果。"""
    assert web_search._parse_bing_html("<html><body>无结果</body></html>") == []


def test_search_falls_back_to_bing(monkeypatch):
    """ddgs 失败后回退 Bing：来源来自 Bing 解析结果，status=ok。"""

    class _Timeout(Exception):
        pass

    _install_ddgs(monkeypatch, raises=_Timeout("ddgs down"))
    bing_records = [
        {"title": "Bing 结果甲", "url": "https://example.com/1", "snippet": "摘要甲"},
        {"title": "Bing 结果乙", "url": "https://example.com/2", "snippet": "摘要乙"},
    ]
    monkeypatch.setattr(web_search, "_bing_search", lambda query, max_results=6: bing_records)
    monkeypatch.setattr(web_search, "_fetch_excerpt", lambda url: "")
    result = web_search.search_web("测试问题")
    assert result.status == "ok"
    assert [s["url"] for s in result.sources] == [
        "https://example.com/1",
        "https://example.com/2",
    ]


# ═══════════════════════════════════════════════════════════════
# deep_thinking 服务层
# ═══════════════════════════════════════════════════════════════


class _Message:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, message=None, delta=None):
        self.message = message
        self.delta = delta


class _Resp:
    def __init__(self, message=None, chunks=None):
        self.choices = [_Choice(message=message)]
        self._chunks = chunks or []

    def __iter__(self):
        return iter(self._chunks)


class _Delta:
    def __init__(self, reasoning=None, content=None):
        self.reasoning_content = reasoning
        self.content = content
        self.tool_calls = None


def _make_stream_client(chunks):
    class _Completions:
        def create(self, **kwargs):
            return _Resp(chunks=chunks)

    class _Chat:
        completions = _Completions()

    class _Client:
        chat = _Chat()

    return _Client()


def test_reasoning_passthrough_emits_thinking():
    """路径 A：reasoning_content 增量透传为 thinking 事件，content 透传为 content 事件。"""
    chunks = [
        _Resp(chunks=[]),  # 占位避免空 choices 干扰
    ]
    chunk_list = [
        type("C", (), {"choices": [_Choice(delta=_Delta(reasoning="先想："))]}),
        type("C", (), {"choices": [_Choice(delta=_Delta(reasoning="拆解问题"))]}),
        type("C", (), {"choices": [_Choice(delta=_Delta(content="结论："))]}),
    ]
    client = _make_stream_client(chunk_list)
    events = []

    out = deep_thinking.run_reasoning(client, "model", [{"role": "user", "content": "q"}], events.append)

    think_events = [e for e in events if e["type"] == "thinking"]
    content_events = [e for e in events if e["type"] == "content"]
    assert [e["content"] for e in think_events] == ["先想：", "拆解问题"]
    assert [e["content"] for e in content_events] == ["结论："]
    assert out["mode"] == "reasoning"
    assert out["reasoning"] == "先想：拆解问题"
    assert out["content"] == "结论："


def _make_script_client(script):
    """非流式脚本客户端：按调用顺序依次返回 script 中的文本。"""
    state = {"i": 0}

    class _Completions:
        def create(self, **kwargs):
            text = script[min(state["i"], len(script) - 1)]
            state["i"] += 1
            return _Resp(message=_Message(text))

    class _Chat:
        completions = _Completions()

    class _Client:
        chat = _Chat()

    return _Client()


def test_orchestration_step_count_capped(monkeypatch):
    """编排：规划出 5 个子步时截断到 ≤4；thinking_step 真实携带产物。"""
    plan_json = json.dumps(
        {
            "steps": [
                {"title": f"步骤{i}", "prompt": f"任务{i}"} for i in range(5)
            ]
        }
    )
    script = [plan_json] + [f"子步{i}产物" for i in range(4)] + ["复盘要点", "最终回答"]
    client = _make_script_client(script)
    events = []

    out = deep_thinking.run_orchestration(
        client, "model", [{"role": "user", "content": "q"}], "q", events.append
    )

    step_events = [e for e in events if e["type"] == "thinking_step"]
    assert out["mode"] == "orchestration"
    assert out["step_count"] <= deep_thinking.MAX_SUBSTEPS
    assert out["step_count"] == 4
    # 规划(step0) + 4 子步 + 复盘(step5)
    assert len(step_events) == 6
    assert out["content"] == "最终回答"
    assert out["elapsed_ms"] >= 0


def test_orchestration_fallback_two_steps_on_bad_plan():
    """规划输出非 JSON 时回退到两个通用子步，编排仍可跑通。"""
    script = ["这是一段自然语言规划，没有 JSON。", "梳理产物", "结论产物", "复盘", "最终答案"]
    client = _make_script_client(script)
    events = []

    out = deep_thinking.run_orchestration(
        client, "model", [{"role": "user", "content": "q"}], "q", events.append
    )
    assert out["step_count"] == 2
    step_events = [e for e in events if e["type"] == "thinking_step"]
    assert len(step_events) == 4  # 规划 + 2 子步 + 复盘
    assert out["content"] == "最终答案"


def test_extract_json_strips_fence():
    """JSON 抽取支持 ```json 代码块围栏。"""
    fenced = '```json\n{"steps": [{"title": "t", "prompt": "p"}]}\n```'
    data = deep_thinking._extract_json_object(fenced)
    assert data is not None
    assert data["steps"][0]["title"] == "t"
    assert deep_thinking._extract_json_object("纯文本无 JSON") is None


# ═══════════════════════════════════════════════════════════════
# 落库 / V42 迁移
# ═══════════════════════════════════════════════════════════════


def test_meta_roundtrip_history(temp_db):
    """助手消息带 meta 落库后，历史回读附带 meta（序列化字符串口径）。"""
    meta = {
        "sources": [{"title": "甲", "url": "https://example.com/a", "snippet": "s"}],
        "thinking": {"mode": "orchestration", "steps": ["s1"], "reflection": "r"},
        "flags": {"web_search": True, "deep_think": True},
    }
    msg_id = db.insert_chat("assistant", "最终回答", meta=meta)
    history = db.get_chat_history(limit=20)
    item = next(h for h in history if h["id"] == msg_id)
    assert item["meta"] is not None
    assert item["meta"]["flags"] == {"web_search": True, "deep_think": True}
    # sources_json / thinking_json 为序列化字符串，前端 parseJsonArray 解析
    sources = json.loads(item["meta"]["sources_json"])
    thinking = json.loads(item["meta"]["thinking_json"])
    assert sources[0]["url"] == "https://example.com/a"
    assert thinking["mode"] == "orchestration"
    assert db.get_chat_meta(msg_id) == item["meta"]


def test_meta_empty_sources_thinking_null(temp_db):
    """空 sources/thinking 回读对应键为 null，与前端 parseJsonArray 容错对齐。"""
    msg_id = db.insert_chat(
        "assistant", "纯文本回答",
        meta={"sources": [], "thinking": {}, "flags": {"web_search": False, "deep_think": False}},
    )
    meta = db.get_chat_meta(msg_id)
    assert meta["sources_json"] is None
    assert meta["thinking_json"] is None
    assert meta["flags"] == {"web_search": False, "deep_think": False}


def test_legacy_message_meta_none(temp_db):
    """无 meta 的旧消息：历史项 meta 为 None（向后兼容，不 500）。"""
    msg_id = db.insert_chat("user", "老消息")
    history = db.get_chat_history(limit=20)
    item = next(h for h in history if h["id"] == msg_id)
    assert item["meta"] is None
    assert db.get_chat_meta(msg_id) is None


def test_v42_table_and_schema_version(temp_db):
    """V42：chat_message_meta 表存在且字段齐全；SCHEMA_VERSION=43（V42→V43 连续注册）。"""
    from core.db_migrations import SCHEMA_VERSION
    assert SCHEMA_VERSION == 43

    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='chat_message_meta'"
        ).fetchone()
        assert row is not None
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(chat_message_meta)")}
    assert {"message_id", "sources_json", "thinking_json", "flags"} <= cols


# ═══════════════════════════════════════════════════════════════
# 路由层契约（SSE 事件序列）
# ═══════════════════════════════════════════════════════════════


def test_as_bool_parsing():
    """请求开关宽松布尔解析。"""
    assert chat_mod._as_bool(True) is True
    assert chat_mod._as_bool("true") is True
    assert chat_mod._as_bool("on") is True
    assert chat_mod._as_bool(1) is True
    assert chat_mod._as_bool(False) is False
    assert chat_mod._as_bool(None) is False
    assert chat_mod._as_bool("0") is False
    assert chat_mod._as_bool("no") is False


def _consume_sse(response) -> list[dict]:
    """消费 SSE Response，解析出事件 dict 列表。"""
    events = []
    for frame in response.response:
        text = frame if isinstance(frame, str) else frame.decode("utf-8")
        for line in text.splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def _patch_route_prereqs(monkeypatch, fake_client):
    monkeypatch.setattr(config, "AI_API_KEY", "test-key")
    monkeypatch.setattr(config, "AGENT_ENGINE", "classic")
    monkeypatch.setattr(chat_mod, "_get_client", lambda: fake_client)
    monkeypatch.setattr(chat_mod, "_cb_check", lambda: True)
    monkeypatch.setattr(chat_mod, "_rate_limit_check", lambda *a, **k: True)
    monkeypatch.setattr(chat_mod, "_chat_rate_check", lambda: True)


def test_stream_orchestration_sse_events(temp_db, monkeypatch):
    """deep_think=true：编排模式发出 thinking_step / thinking_done(orchestration) / content / done。"""
    plan_json = json.dumps({"steps": [{"title": "梳理", "prompt": "拆解问题"}]})
    script = [plan_json, "梳理产物", "复盘要点", "最终回答"]
    fake_client = _make_script_client(script)
    _patch_route_prereqs(monkeypatch, fake_client)

    from flask import Flask

    app = Flask(__name__)
    with app.test_request_context(
        "/api/ai/chat/stream", method="POST", json={"message": "考研怎么规划", "deep_think": True}
    ):
        resp = chat_mod.ai_chat_stream()
        events = _consume_sse(resp)

    types_seq = [e["type"] for e in events]
    assert "thinking_step" in types_seq
    done_event = next(e for e in events if e["type"] == "thinking_done")
    assert done_event["mode"] == "orchestration"
    assert done_event["elapsed_ms"] >= 0
    assert "content" in types_seq and "done" in types_seq

    # 助手消息落库，flags 记录 deep_think=True
    history = db.get_chat_history(limit=20)
    assistant = [h for h in history if h["role"] == "assistant"]
    assert assistant and assistant[-1]["meta"]["flags"]["deep_think"] is True


def test_stream_web_search_sources_event(temp_db, monkeypatch):
    """web_search=true：先 sources 事件（真实 URL），来源写入消息 meta。"""
    fake_sources = [
        {"title": "甲", "url": "https://example.com/a", "snippet": "摘要甲"},
        {"title": "乙", "url": "https://example.com/b", "snippet": "摘要乙"},
    ]

    class _OkResult:
        status = "ok"
        sources = fake_sources
        error = None

    monkeypatch.setattr(web_search, "search_web", lambda q, **k: _OkResult())

    # 普通（非思考）应答：流式单轮无 tool call 即结束
    chunk = type("C", (), {"choices": [_Choice(delta=_Delta(content="普通回答"))]})
    client = _make_stream_client([chunk])
    _patch_route_prereqs(monkeypatch, client)

    from flask import Flask

    app = Flask(__name__)
    with app.test_request_context(
        "/api/ai/chat/stream",
        method="POST",
        json={"message": "今天有什么新闻", "web_search": True},
    ):
        resp = chat_mod.ai_chat_stream()
        events = _consume_sse(resp)

    sources_event = next(e for e in events if e["type"] == "sources")
    assert sources_event["sources"] == fake_sources
    # sources 在 content 之前发出
    types_seq = [e["type"] for e in events]
    src_idx = types_seq.index("sources")
    content_idx = types_seq.index("content")
    assert src_idx < content_idx

    history = db.get_chat_history(limit=20)
    assistant = [h for h in history if h["role"] == "assistant"][-1]
    assert json.loads(assistant["meta"]["sources_json"]) == fake_sources
    assert assistant["meta"]["flags"]["web_search"] is True


def test_stream_search_error_continues_answer(temp_db, monkeypatch):
    """搜索失败：发 search_error 事件后继续无来源回答，流正常结束 done。"""

    class _ErrResult:
        status = "error"
        sources = []
        error = "搜索引擎超时或不可用：TimeoutException: startpage timed out"

    monkeypatch.setattr(web_search, "search_web", lambda q, **k: _ErrResult())
    chunk = type("C", (), {"choices": [_Choice(delta=_Delta(content="无来源下的回答"))]})
    client = _make_stream_client([chunk])
    _patch_route_prereqs(monkeypatch, client)

    from flask import Flask

    app = Flask(__name__)
    with app.test_request_context(
        "/api/ai/chat/stream",
        method="POST",
        json={"message": "问题", "web_search": True},
    ):
        resp = chat_mod.ai_chat_stream()
        events = _consume_sse(resp)

    err_event = next(e for e in events if e["type"] == "search_error")
    assert "联网搜索失败" in err_event["content"]
    assert "done" in [e["type"] for e in events]
    history = db.get_chat_history(limit=20)
    assistant = [h for h in history if h["role"] == "assistant"][-1]
    assert assistant["meta"]["sources_json"] is None


# ═══════════════════════════════════════════════════════════════
# be3d: 百度 / 搜狗回退解析 + agno 默认路径开关接入
# ═══════════════════════════════════════════════════════════════


_BAIDU_HTML = """
<html><body>
<div class="result c-container">
  <h3><a href="/link?url=abc123">百度结果甲</a></h3>
  <div class="c-abstract">摘要甲：Flask 轻量框架。</div>
</div>
<div class="result">
  <h3><a href="https://example.com/bd2">百度结果乙</a></h3>
</div>
</body></html>
"""

_SOGOU_HTML = """
<html><body>
<div class="vrwrap">
  <h3><a href="/link?url=xyz789">搜狗结果甲</a></h3>
  <p class="str_info">摘要甲：SSE 服务端推送。</p>
</div>
<div class="vrwrap">
  <h3><a href="https://example.com/sg2">搜狗结果乙</a></h3>
</div>
</body></html>
"""


def test_parse_baidu_html_relative_link_prefixed():
    """百度：跳转链 /link?url= 补全 baidu 域名，标题/摘要正确。"""
    records = web_search._parse_baidu_html(_BAIDU_HTML)
    assert len(records) == 2
    assert records[0]["url"] == "https://www.baidu.com/link?url=abc123"
    assert records[0]["title"] == "百度结果甲"
    assert "轻量框架" in records[0]["snippet"]
    assert records[1]["url"] == "https://example.com/bd2"


def test_parse_sogou_html_relative_link_prefixed():
    """搜狗：/link?url= 补全 sogou 域名，标题/摘要正确。"""
    records = web_search._parse_sogou_html(_SOGOU_HTML)
    assert len(records) == 2
    assert records[0]["url"] == "https://www.sogou.com/link?url=xyz789"
    assert records[0]["title"] == "搜狗结果甲"
    assert "服务端推送" in records[0]["snippet"]
    assert records[1]["url"] == "https://example.com/sg2"


def test_fallback_chain_ddgs_bing_baidu_fail_then_sogou(monkeypatch):
    """引擎链：ddgs/Bing/百度均失败后，搜狗结果进入 sources。"""

    class _Boom(Exception):
        pass

    monkeypatch.setattr(web_search, "_ddgs_search", lambda q, n: (_ for _ in ()).throw(_Boom("ddgs down")))
    monkeypatch.setattr(web_search, "_bing_search", lambda q, max_results=6: (_ for _ in ()).throw(_Boom("bing down")))
    monkeypatch.setattr(web_search, "_baidu_search", lambda q, max_results=6: [])
    sogou_records = [{"title": "搜狗甲", "url": "https://example.com/sg1", "snippet": "s"}]
    monkeypatch.setattr(web_search, "_sogou_search", lambda q, max_results=6: sogou_records)
    monkeypatch.setattr(web_search, "_fetch_excerpt", lambda url: "")

    result = web_search.search_web("测试问题")
    assert result.status == "ok"
    assert result.sources[0]["url"] == "https://example.com/sg1"


class _FakeAgnoEngine:
    """模拟 agno 引擎：自行落库助手回复，记录上下文提示词。"""

    def __init__(self, capture: dict):
        self._capture = capture

    def stream_chat(self, user_message, history, context_hints=None):
        self._capture["called"] = True
        self._capture["context_hints"] = context_hints or {}
        db.insert_chat("assistant", "agno 回答")
        yield {"type": "content", "content": "agno 回答"}
        yield {"type": "done"}


class _FakeAgno:
    def __init__(self, capture: dict):
        self._capture = capture

    def get_engine(self, engine_type):
        return _FakeAgnoEngine(self._capture)


def _patch_agno(monkeypatch, capture: dict):
    monkeypatch.setattr(config, "AI_API_KEY", "test-key")
    monkeypatch.setattr(config, "AGENT_ENGINE", "agno")
    monkeypatch.setattr(chat_mod, "agent_engine", _FakeAgno(capture))


def test_agno_web_search_events_and_sources_injected(temp_db, monkeypatch):
    """agno 默认模式下 web_search 仍发出 sources 事件，来源注入 system_content。"""
    fake_sources = [
        {"title": "甲", "url": "https://example.com/a", "snippet": "摘要甲"},
        {"title": "乙", "url": "https://example.com/b", "snippet": "摘要乙"},
    ]

    class _OkResult:
        status = "ok"
        sources = fake_sources
        error = None

    monkeypatch.setattr(web_search, "search_web", lambda q, **k: _OkResult())
    capture: dict = {}
    _patch_agno(monkeypatch, capture)
    monkeypatch.setattr(chat_mod, "_get_client", lambda: _make_stream_client([]))
    monkeypatch.setattr(chat_mod, "_cb_check", lambda: True)
    monkeypatch.setattr(chat_mod, "_rate_limit_check", lambda *a, **k: True)
    monkeypatch.setattr(chat_mod, "_chat_rate_check", lambda: True)

    from flask import Flask

    app = Flask(__name__)
    with app.test_request_context(
        "/api/ai/chat/stream", method="POST",
        json={"message": "今天有什么新闻", "web_search": True},
    ):
        resp = chat_mod.ai_chat_stream()
        events = _consume_sse(resp)

    assert capture["called"] is True
    sources_event = next(e for e in events if e["type"] == "sources")
    assert sources_event["sources"] == fake_sources
    # 编号来源注入引擎 system_content
    system_prompt = capture["context_hints"].get("system_content", "")
    assert "https://example.com/a" in system_prompt

    history = db.get_chat_history(limit=20)
    assistant = [h for h in history if h["role"] == "assistant"][-1]
    assert json.loads(assistant["meta"]["sources_json"]) == fake_sources
    assert assistant["meta"]["flags"]["web_search"] is True


def test_agno_deep_think_runs_orchestration_not_engine(temp_db, monkeypatch):
    """agno 模式下 deep_think 走编排管线，不调用 agno 引擎。"""
    plan_json = json.dumps({"steps": [{"title": "梳理", "prompt": "拆解"}]})
    script = [plan_json, "梳理产物", "复盘要点", "最终回答"]
    capture: dict = {"called": False}
    _patch_agno(monkeypatch, capture)
    monkeypatch.setattr(chat_mod, "_get_client", lambda: _make_script_client(script))
    monkeypatch.setattr(chat_mod, "_cb_check", lambda: True)
    monkeypatch.setattr(chat_mod, "_rate_limit_check", lambda *a, **k: True)
    monkeypatch.setattr(chat_mod, "_chat_rate_check", lambda: True)

    from flask import Flask

    app = Flask(__name__)
    with app.test_request_context(
        "/api/ai/chat/stream", method="POST",
        json={"message": "考研怎么规划", "deep_think": True},
    ):
        resp = chat_mod.ai_chat_stream()
        events = _consume_sse(resp)

    assert capture["called"] is False  # 编排引擎无关，未走 agno
    assert "thinking_step" in [e["type"] for e in events]
    done_event = next(e for e in events if e["type"] == "thinking_done")
    assert done_event["mode"] == "orchestration"

    history = db.get_chat_history(limit=20)
    assistant = [h for h in history if h["role"] == "assistant"][-1]
    assert assistant["meta"]["flags"]["deep_think"] is True
    thinking = json.loads(assistant["meta"]["thinking_json"])
    assert thinking["mode"] == "orchestration"


def test_agno_both_off_unchanged(temp_db, monkeypatch):
    """两开关都关：agno 引擎原样执行，不产生 sources/thinking 事件与 meta。"""
    capture: dict = {"called": False}
    _patch_agno(monkeypatch, capture)
    monkeypatch.setattr(chat_mod, "_get_client", lambda: _make_stream_client([]))
    monkeypatch.setattr(chat_mod, "_cb_check", lambda: True)
    monkeypatch.setattr(chat_mod, "_rate_limit_check", lambda *a, **k: True)
    monkeypatch.setattr(chat_mod, "_chat_rate_check", lambda: True)

    from flask import Flask

    app = Flask(__name__)
    with app.test_request_context(
        "/api/ai/chat/stream", method="POST", json={"message": "你好"}
    ):
        resp = chat_mod.ai_chat_stream()
        events = _consume_sse(resp)

    assert capture["called"] is True
    types_seq = [e["type"] for e in events]
    assert "sources" not in types_seq
    assert "thinking_step" not in types_seq
    assert "thinking_done" not in types_seq

    history = db.get_chat_history(limit=20)
    assistant = [h for h in history if h["role"] == "assistant"][-1]
    assert assistant["meta"] is None
