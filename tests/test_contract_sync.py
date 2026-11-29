"""R19-T2 前后端接口契约同步测试。

门禁职责：
    - 静态比对后端 ``routes`` 注册表与前端 ``client/src`` API 调用（method + path）；
    - 发现未登记的 missing_route / method_mismatch / scene_key_drift 即失败；
    - 已批准豁免见 ``scripts/contract_whitelist.json`` 的 ``entries``；
      待裁决疑似漂移见 ``pending_review``，只告警不阻断，闭环后须移除。

隔离约定：
    - 本测试不导入后端 Flask 应用，不触发 ctypes.windll 链路；
    - 仅依赖标准库与 ``scripts/contract_check.py``；
    - 不修改 ``tests/test_round9_enterprise_honesty.py`` 快照。

独立运行（不加载根 conftest，避免 legacy alias / Windows 专用链路）::

    pytest tests/test_contract_sync.py --noconftest -o addopts="" -q
"""

from __future__ import annotations

import sys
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
    routes = cc.extract_backend_routes(cc.ROUTES_DIR)
    assert routes, "后端路由注册表不应为空"
    paths = {(r.method, r.path) for r in routes}
    # 历史漂移样本回归锚点（五次历史漂移中已修复的契约点）
    assert ("POST", "/api/mubu/import-opml") in paths          # import-opml 断链
    assert ("GET", "/api/week-plan/meta") in paths            # week-plan-meta 读
    assert ("PUT", "/api/week-plan/meta") in paths            # week-plan-meta 写
    assert ("GET", "/api/stats/date/:param") in paths        # days/date 窗口


def test_frontend_calls_extracted():
    calls, unresolved = cc.extract_frontend_calls(cc.FRONTEND_DIR)
    assert calls, "前端 API 调用不应提取为空"
    keys = {(c.method, c.path) for c in calls}
    assert ("POST", "/api/mubu/import-opml") in keys
    assert ("PUT", "/api/week-plan/meta") in keys
    # 外部天气/地理编码 URL 不应混入后端契约集合
    assert not any(p.startswith("http://") or p.startswith("https://")
                   for _, p in keys)


# ── 门禁主断言：当前基线不得存在未登记硬漂移 ──────────────────────────────

def test_no_unregistered_hard_drift():
    drifts, _unresolved, meta = cc.compare()
    hard = [d for d in drifts if d.category in cc.HARD_CATEGORIES]
    assert not hard, "发现未登记契约漂移：\n" + "\n".join(
        f"  [{d.category}] {d.method} {d.path} — {d.detail} ({d.source})"
        for d in hard
    )


def test_scene_keys_aligned():
    backend = cc.extract_backend_scene_keys()
    frontend = cc.extract_frontend_scene_keys(cc.FRONTEND_DIR)
    assert backend, "后端 SCENE_KEYS 不应为空"
    unknown = sorted(frontend - backend)
    assert not unknown, f"前端场景键不在后端白名单: {unknown}"


# ── 待复核清单必须留痕 ──────────────────────────────────────────────────

def test_pending_review_entries_have_reasons():
    _approved, pending = cc.load_whitelist()
    for key, reasons in pending.items():
        assert reasons, f"待复核条目 {key} 必须填写原因/证据"
        assert any(r.strip() for r in reasons)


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
