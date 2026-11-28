"""R18-B 后端补丁包回归（独立可跑，--noconftest）。

覆盖：
- PDF 真实压缩（Pillow 生成含图 PDF → 字节下降 → pikepdf 可重开）
- relay 四类动作：navigate / show_insight / take_break / block_app 两阶段
- 企业域：本地问卷落库往返、凭证配置掩码 + 412、学生提交待复核、浏览器真打开

Linux 下全套 pytest 会被 services/app_tracker.py 的 ctypes.windll 阻断，
本文件自举 sys.path + legacy_aliases，不经 conftest；需要直导 routes 子模块时
桩 sys.modules["routes"]，并在模块体尾部还原。
"""
import io
import json
import os
import sys
import tempfile
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CHALLENGE_DAILY_DATA_DIR", tempfile.mkdtemp(prefix="cd_r18b_"))

from legacy_aliases import install  # noqa: E402

install()

import db  # noqa: E402


# ── 夹具 ──────────────────────────────────────────────────────────────

@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "r18b.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.close_thread_conn()
    db._wal_initialized = False
    db.init_db()
    yield db_path
    db.close_thread_conn()
    db._wal_initialized = False


@pytest.fixture
def stub_routes():
    """桩 routes 包，绕过 routes/__init__ 全量蓝图导入链（windll 阻断）。

    尾部还原：测试结束移除桩并恢复原 sys.modules 条目。
    """
    stub = types.ModuleType("routes")
    stub.__path__ = [str(ROOT / "routes")]
    old = sys.modules.get("routes")
    sys.modules["routes"] = stub
    yield stub
    sys.modules.pop("routes", None)
    if old is not None:
        sys.modules["routes"] = old


@pytest.fixture
def app_client(temp_db, stub_routes):
    from flask import Flask
    from routes.enterprise_routes import enterprise_bp
    from routes.tools_routes import tools_bp
    from routes.relay import bp as relay_bp

    app = Flask(__name__)
    app.register_blueprint(enterprise_bp)
    app.register_blueprint(tools_bp)
    app.register_blueprint(relay_bp)
    return app.test_client()


def _make_image_pdf(path: Path, size: int = 1600) -> Path:
    """用 Pillow 生成一张含平滑渐变大图的真实 PDF。"""
    import numpy as np
    from PIL import Image

    yy, xx = np.mgrid[0:size, 0:size]
    arr = np.stack([
        (xx // 9).astype("uint8"),
        (yy // 9).astype("uint8"),
        np.full_like(xx, 128),
    ], axis=-1)
    Image.fromarray(arr, "RGB").save(str(path), "PDF", resolution=150.0)
    return path


# ── PDF 压缩 ───────────────────────────────────────────────────────────

def test_pdf_compress_real_shrink_and_reopen(app_client, tmp_path):
    src = _make_image_pdf(tmp_path / "src.pdf")
    input_bytes = src.stat().st_size
    resp = app_client.post("/api/tools/pdf/compress", json={
        "input": str(src), "level": "medium",
    })
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["ok"] is True
    assert body["compressed"] is True
    assert body["engine"] == "pikepdf+pillow"
    assert body["input_bytes"] == input_bytes
    assert body["output_bytes"] < body["input_bytes"]
    assert body["saved_pct"] > 0
    assert body["output"] and body["output"].lower().endswith(".pdf")

    import pikepdf
    pdf = pikepdf.Pdf.open(body["output"])
    assert len(pdf.pages) >= 1
    pdf.close()


def test_pdf_compress_rejects_bad_level(app_client, tmp_path):
    src = _make_image_pdf(tmp_path / "src.pdf", size=400)
    resp = app_client.post("/api/tools/pdf/compress", json={
        "input": str(src), "level": "ultra",
    })
    assert resp.status_code == 400
    assert resp.get_json()["ok"] is False


def test_pdf_compress_missing_and_missing_file(app_client, tmp_path):
    missing = app_client.post("/api/tools/pdf/compress", json={})
    assert missing.status_code == 400

    notfound = app_client.post("/api/tools/pdf/compress", json={
        "input": str(tmp_path / "nope.pdf"),
    })
    assert notfound.status_code == 404


def test_pdf_compress_honest_when_no_gain(app_client, tmp_path):
    # 极小纯色图：压后不一定减小；响应必须如实标注，不得冒充压缩成功
    from PIL import Image
    src = tmp_path / "tiny.pdf"
    Image.new("RGB", (64, 64), (200, 200, 200)).save(str(src), "PDF")
    resp = app_client.post("/api/tools/pdf/compress", json={"input": str(src)})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["ok"] is True
    if body["compressed"] is False:
        assert body["reason"]
        assert body["output"] is None


# ── relay 动作 ──────────────────────────────────────────────────────────

def test_relay_navigate_valid_route(temp_db):
    from services.relay_engine import execute_action
    res = execute_action("navigate", {"route": "/todos"})
    assert res["supported"] is True
    assert res["status"] == "ok"
    assert res["result"]["route"] == "/todos"


def test_relay_navigate_rejects_external_and_unknown(temp_db):
    from services.relay_engine import execute_action
    ext = execute_action("navigate", {"route": "https://evil.example.com/x"})
    assert ext["status"] == "error"
    unknown = execute_action("navigate", {"route": "/no-such-route-xyz"})
    assert unknown["status"] == "error"


def test_relay_show_insight_real_payload(temp_db):
    from services.relay_engine import execute_action
    res = execute_action("show_insight", {})
    assert res["supported"] is True
    insights = res["result"]["insights"]
    for key in ("weekly_stats", "trends", "patterns", "benchmark"):
        assert key in insights


def test_relay_take_break_persists(temp_db):
    from services.relay_engine import execute_action
    res = execute_action("take_break", {"duration_min": 8})
    assert res["supported"] is True
    sid = res["result"]["session_id"]
    assert res["result"]["duration_min"] == 8
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM break_sessions WHERE id=?", (sid,)).fetchone()
    assert row is not None
    assert row["duration_min"] == 8
    assert row["source"] == "relay"


def test_relay_block_app_preview_does_not_kill(temp_db):
    from services.relay_engine import execute_action
    res = execute_action("block_app", {"app": "definitely-no-such-process-xyz"})
    assert res["supported"] is True
    result = res["result"]
    assert result["confirm"] is False
    assert result["action"] == "preview"
    assert "preview" in result
    assert result["matched"] == 0


def test_relay_block_app_confirm_terminates_with_fake_psutil(temp_db, monkeypatch):
    from services import relay_engine

    class FakeProc:
        def __init__(self, pid):
            self.pid = pid
            self._name = f"fake-{pid}"

        def terminate(self):
            self._term = True

        def wait(self, timeout=2):
            return 0

        def kill(self):
            self._kill = True

    def fake_process_iter(attrs=None):
        return [types.SimpleNamespace(
            pid=1234, info={"pid": 1234, "name": "fake-app.exe",
                            "cmdline": ["fake-app.exe"]},
        )]

    fake_psutil = types.SimpleNamespace(
        process_iter=fake_process_iter, Process=FakeProc,
        NoSuchProcess=type("NoSuchProcess", (Exception,), {}),
        AccessDenied=type("AccessDenied", (Exception,), {}),
        TimeoutExpired=type("TimeoutExpired", (Exception,), {}),
    )
    monkeypatch.setitem(sys.modules, "psutil", fake_psutil)

    res = relay_engine.execute_action("block_app", {
        "app": "fake-app", "confirm": True,
    })
    assert res["supported"] is True
    result = res["result"]
    assert result["confirm"] is True
    assert result["action"] == "terminate"
    assert result["matched"] == 1
    assert result["terminated"][0]["pid"] == 1234


def test_relay_block_app_missing_keyword(temp_db):
    from services.relay_engine import execute_action
    res = execute_action("block_app", {})
    assert res["status"] == "error"
    assert "应用名" in res["reason"] or "进程名" in res["reason"]


# ── 企业域：问卷 / 配置 / 学生 / 浏览器 ────────────────────────────────

def test_survey_submit_roundtrip(app_client):
    active = app_client.get("/api/enterprise/survey/active").get_json()
    assert active["ok"] is True
    assert len(active["surveys"]) >= 1
    survey_id = active["surveys"][0]["id"]

    submit = app_client.post("/api/enterprise/survey/submit", json={
        "survey_id": survey_id,
        "answers": {"focus": 4, "mood": "平稳", "suggestion": "很好用"},
        "respondent": "tester",
    })
    assert submit.status_code == 200
    body = submit.get_json()
    assert body["ok"] is True
    assert body["status"] == "recorded"
    response_id = body["response_id"]

    results = app_client.get(f"/api/enterprise/survey/results?survey_id={survey_id}").get_json()
    assert results["ok"] is True
    assert any(r["id"] == response_id for r in results["responses"])


def test_config_masks_secret_and_412_when_missing(app_client):
    # 未配置小程序凭证：sync 必须 412 + 具体缺失字段
    gate = app_client.post("/api/enterprise/miniprogram/sync", json={})
    assert gate.status_code == 412
    gate_body = gate.get_json()
    assert gate_body["ok"] is False
    assert set(gate_body["missing_credentials"]) == {"appid", "secret"}

    # 写入 wechat 凭证
    put = app_client.put("/api/enterprise/config", json={
        "module": "wechat",
        "credentials": {"appid": "wx1234567890abcdef", "secret": "plain-secret-987654"},
    })
    assert put.status_code == 200
    assert put.get_json()["ok"] is True

    # GET 配置：密钥必须掩码，明文 secret 不得出现在响应里
    get = app_client.get("/api/enterprise/config").get_json()
    wechat_cfg = get["modules"]["wechat"]["credentials"]
    assert "•" in wechat_cfg["secret"]
    assert "plain-secret-987654" not in json.dumps(get, ensure_ascii=False)
    assert wechat_cfg["appid"].endswith("cdef")


def test_student_submit_pending_manual_review(app_client):
    submit = app_client.post("/api/enterprise/student/submit", json={
        "email": "student@example.com", "note": "2024 级人工智能专业",
    })
    assert submit.status_code == 200
    body = submit.get_json()
    assert body["ok"] is True
    assert body["verified"] is False
    assert body["status"] == "pending_manual_review"

    status = app_client.get("/api/enterprise/student/status").get_json()
    assert status["submitted"] is True
    assert status["verified"] is False
    assert status["status"] == "pending_manual_review"


def test_browser_open_calls_webbrowser(app_client, monkeypatch):
    import enterprise_features

    opened = []
    monkeypatch.setattr(enterprise_features.webbrowser, "open",
                         lambda url: opened.append(url) or True)

    deep = app_client.post("/api/enterprise/browser/deepseek", json={"prompt": "你好"})
    assert deep.status_code == 200
    deep_body = deep.get_json()
    assert deep_body["ok"] is True
    assert "deepseek.com" in deep_body["url"]

    chat = app_client.post("/api/enterprise/browser/chatgpt", json={})
    assert chat.status_code == 200
    assert "chatgpt.com" in chat.get_json()["url"]
    assert len(opened) == 2


def test_publisher_bind_412_without_token(app_client):
    resp = app_client.post("/api/enterprise/publisher/bind", json={
        "platform": "douyin", "account": "demo",
    })
    assert resp.status_code == 412
    body = resp.get_json()
    assert body["ok"] is False
    assert body["missing_credentials"] == ["platform_token"]


def test_relay_route_top_level_confirm_forwarded(app_client):
    """M1: 顶层 confirm:true 必须并入动作数据抵达引擎（block_app 二次确认）。"""
    confirmed = app_client.post("/api/relay/actions", json={
        "action": "block_app",
        "data": {"app": "no-such-process-xyz"},
        "confirm": True,
    })
    assert confirmed.status_code == 200
    confirmed_body = confirmed.get_json()
    assert confirmed_body["supported"] is True
    assert confirmed_body["result"]["confirm"] is True
    assert confirmed_body["result"]["action"] == "terminate"

    # 不带顶层 confirm 时仍是预览阶段，不触发终止
    preview = app_client.post("/api/relay/actions", json={
        "action": "block_app",
        "data": {"app": "no-such-process-xyz"},
    })
    preview_body = preview.get_json()
    assert preview_body["result"]["confirm"] is False
    assert preview_body["result"]["action"] == "preview"
