"""R19-T2 / S3 前后端接口契约同步测试。

门禁职责：
    - 静态比对后端 ``routes`` 蓝图注册表 + ``server.py`` 应用级路由与
      前端 ``client/src`` API 调用（method + path）；
    - 发现未登记的 missing_route / method_mismatch / scene_key_drift /
      pending_review_expired / unregistered_dynamic 即失败；
    - 已批准豁免见 ``scripts/contract_whitelist.json`` 的 ``entries``；
      待裁决疑似漂移见 ``pending_review``（reason/due/status），只告警不阻断，
      到期未闭环转硬漂移；闭环后须移除。
    - 动态 URL 按 ``dynamic_urls`` 分流：internal / external / registered，
      registered 展开为已登记端点并纳入注册表比对。

隔离约定：
    - 本测试不导入后端 Flask 应用，不触发 ctypes.windll 链路；
    - 仅依赖标准库与 ``scripts/contract_check.py``；
    - 不修改 ``tests/test_round9_enterprise_honesty.py`` 快照。

独立运行（不加载根 conftest，避免 legacy alias / Windows 专用链路）::

    pytest tests/test_contract_sync.py --noconftest -o addopts="" -q
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"

# 保证无论从哪个目录启动都能导入契约检查器；不改写 sys.modules，无需还原。
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import contract_check as cc  # noqa: E402


# ── 注册表/调用提取完整性 ────────────────────────────────────────────────

def test_backend_registry_non_empty():
    routes = cc.extract_backend_routes(cc.ROUTES_DIR, cc.APP_FILE)
    assert routes, "后端路由注册表不应为空"
    paths = {(r.method, r.path) for r in routes}
    # 历史漂移样本回归锚点（五次历史漂移中已修复的契约点）
    assert ("POST", "/api/mubu/import-opml") in paths          # import-opml 断链
    assert ("GET", "/api/week-plan/meta") in paths            # week-plan-meta 读
    assert ("PUT", "/api/week-plan/meta") in paths            # week-plan-meta 写
    assert ("GET", "/api/stats/date/:param") in paths        # days/date 窗口
    # server.py 应用级路由必须纳入注册表（蓝图目录之外）
    assert ("GET", "/api/events/stream") in paths
    assert ("GET", "/api/health") in paths


def test_frontend_calls_extracted():
    wl = cc.load_whitelist()
    calls, unresolved = cc.extract_frontend_calls(cc.FRONTEND_DIR, wl.dynamic_urls)
    assert calls, "前端 API 调用不应提取为空"
    keys = {(c.method, c.path) for c in calls}
    assert ("POST", "/api/mubu/import-opml") in keys
    assert ("PUT", "/api/week-plan/meta") in keys
    # 外部天气/地理编码 URL 不应混入后端契约集合
    assert not any(p.startswith("http://") or p.startswith("https://")
                   for _, p in keys)
    # 14 处动态 URL 全部分流登记，无未登记业务 URL
    assert not [u for u in unresolved if u.kind == "unregistered"], \
        "存在未在白名单登记类别的动态 URL"


# ── 门禁主断言：当前基线不得存在未登记硬漂移 ──────────────────────────────

def test_no_unregistered_hard_drift():
    drifts, _unresolved, meta = cc.compare()
    hard = [d for d in drifts if d.category in cc.HARD_CATEGORIES]
    assert not hard, "发现未登记契约漂移：\n" + "\n".join(
        f"  [{d.category}] {d.method} {d.path} — {d.detail} ({d.source})"
        for d in hard
    )
    # 动态 URL 登记类别数量与基线一致（防回归悄悄新增未登记项）
    summary = meta["summary"]
    assert summary["unregistered_dynamic"] == 0
    assert summary["max_unregistered_dynamic"] == cc.MAX_UNREGISTERED_DYNAMIC


def test_scene_keys_aligned():
    backend = cc.extract_backend_scene_keys()
    frontend = cc.extract_frontend_scene_keys(cc.FRONTEND_DIR)
    assert backend, "后端 SCENE_KEYS 不应为空"
    unknown = sorted(frontend - backend)
    assert not unknown, f"前端场景键不在后端白名单: {unknown}"


# ── 待复核清单必须留痕（reason / due / status，禁止长期滞留） ─────────────

def test_pending_review_entries_have_reason_and_due():
    wl = cc.load_whitelist()
    for key, meta in wl.pending.items():
        assert meta["reason"].strip(), f"待复核条目 {key} 必须填写原因/证据"
        assert meta["due"], f"待复核条目 {key} 必须填写到期日 due（YYYY-MM-DD）"
        assert meta["status"] in ("open", "closed")


def test_pending_review_not_expired():
    wl = cc.load_whitelist()
    today = date.today().isoformat()
    for key, meta in wl.pending.items():
        if meta["status"] == "closed":
            continue
        assert meta["due"] >= today, \
            f"待复核条目 {key} 已到期（due={meta['due']}）仍未闭环，必须闭环或移出清单"


def test_expired_pending_becomes_hard_drift(monkeypatch):
    wl = cc.load_whitelist()
    # 测试自载到期载体，不依赖生产 whitelist 是否挂某具体条目；
    # 验证机制：pending 超过 due 未闭环即转 pending_review_expired 硬漂移。
    wl.pending["__test_expired_pending__"] = {
        "reason": "测试载体：构造已到期未闭环的待复核条目，验证到期转硬漂移机制。",
        "due": (date.today() - timedelta(days=1)).isoformat(),
        "status": "open",
    }
    monkeypatch.setattr(cc, "load_whitelist", lambda: wl)
    drifts, _u, _m = cc.compare()
    assert any(d.category == "pending_review_expired" for d in drifts)


# ── 白名单解析形态：exit 2 与漂移 exit 1 区分；entries 缺失时不误收注释键 ──

def test_malformed_whitelist_exits_2(tmp_path, monkeypatch):
    bad = tmp_path / "bad.json"
    bad.write_text("{ not json", encoding="utf-8")
    monkeypatch.setattr(cc, "WHITELIST_FILE", bad)
    assert cc.main([]) == 2


def test_entries_absent_does_not_treat_comment_as_exempt():
    wl = cc.load_whitelist()
    # 根节点 _comment / pending_review 不得被当作 approved 豁免键
    assert "_comment" not in wl.approved
    assert "pending_review" not in wl.approved
    assert "POST /api/enterprise/browser/:param" in wl.approved


def test_pending_entry_missing_due_rejected():
    with pytest.raises(cc.WhitelistError):
        cc._validate_pending("GET /api/backup", {"reason": "x"})


# ── 合成对照：检查器必须真能抓出缺失路由与方法不一致 ──────────────────────

def _write_synthetic_repo(tmp_path: Path, frontend_lines: list[str]):
    be = tmp_path / "be"
    be.mkdir()
    (be / "sample.py").write_text(
        'from flask import Blueprint\n'
        'bp = Blueprint("sample", __name__, url_prefix="/api/sample")\n'
        '@bp.route("/items", methods=["GET"])\n'
        'def items():\n'
        '    return {}\n',
        encoding="utf-8",
    )
    fe = tmp_path / "fe"
    fe.mkdir()
    (fe / "a.ts").write_text("\n".join(frontend_lines), encoding="utf-8")
    return be, fe


def test_synthetic_missing_route_detected(tmp_path, monkeypatch):
    be, fe = _write_synthetic_repo(tmp_path, [
        'export const f = () => request("/api/sample/nope", { method: "POST" })',
    ])
    monkeypatch.setattr(cc, "ROUTES_DIR", be)
    monkeypatch.setattr(cc, "FRONTEND_DIR", fe)
    drifts, _unresolved, _meta = cc.compare()
    cats = {(d.category, d.method, d.path) for d in drifts}
    assert ("missing_route", "POST", "/api/sample/nope") in cats


def test_synthetic_method_mismatch_detected(tmp_path, monkeypatch):
    be, fe = _write_synthetic_repo(tmp_path, [
        'export const f = () => request("/api/sample/items", { method: "DELETE" })',
    ])
    monkeypatch.setattr(cc, "ROUTES_DIR", be)
    monkeypatch.setattr(cc, "FRONTEND_DIR", fe)
    drifts, _unresolved, _meta = cc.compare()
    cats = {(d.category, d.method, d.path) for d in drifts}
    assert ("method_mismatch", "DELETE", "/api/sample/items") in cats


def test_synthetic_unregistered_dynamic_detected(tmp_path, monkeypatch):
    be, fe = _write_synthetic_repo(tmp_path, [
        'const u = getUrl()\n'
        'export const f = () => fetch(u, { method: "GET" })',
    ])
    monkeypatch.setattr(cc, "ROUTES_DIR", be)
    monkeypatch.setattr(cc, "FRONTEND_DIR", fe)
    monkeypatch.setattr(cc, "load_whitelist",
                        lambda: cc.Whitelist(dynamic_urls=[]))
    drifts, unresolved, _meta = cc.compare()
    assert [u for u in unresolved if u.kind == "unregistered"]
    assert any(d.category == "unregistered_dynamic" for d in drifts)


def test_registered_dynamic_endpoint_checked_against_backend(tmp_path, monkeypatch):
    be, fe = _write_synthetic_repo(tmp_path, [
        'const u = `/api/sample/items?token=${t}`\n'
        'export const f = () => EventSource(u)',
    ])
    monkeypatch.setattr(cc, "ROUTES_DIR", be)
    monkeypatch.setattr(cc, "FRONTEND_DIR", fe)
    wl = cc.Whitelist(dynamic_urls=[{
        "file": "a.ts", "call": "EventSource", "kind": "registered",
        "method": "GET", "path": "/api/sample/items", "reason": "synthetic",
    }])
    monkeypatch.setattr(cc, "load_whitelist", lambda: wl)
    drifts, _u, _m = cc.compare()
    cats = {(d.category, d.method, d.path) for d in drifts}
    # 已登记动态端点与后端注册一致 → 不产生漂移
    assert not any("sample/items" in p for _, _, p in cats)


# ── 归一化单测 ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,expected", [
    ("/api/activities?date=2026-11-29", "/api/activities"),
    ("/api/todos/${id}", "/api/todos/:param"),
    ("/api/goal/<int:gid>", "/api/goal/:param"),
    ("/api/app-usage${params}", "/api/app-usage"),
    ("/api/x//y/", "/api/x/y"),
    ("/api/x/${qs ? '?' + qs : ''}", "/api/x"),
])
def test_normalize_path(raw, expected):
    assert cc.normalize_path(raw) == expected
