"""R17: focus-score / anomalies 两端点 days 参数路由校验回归。

独立可跑：预置空 routes 包桩直接加载 routes.stats（绕过 routes/__init__
的 Windows 依赖链），在 Flask test_request_context 内校验 _parse_days_arg。
非法 days 选择 **400** 策略（不做静默钳制）；服务层另有 1-30 兜底钳制。
"""
import os
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CHALLENGE_DAILY_DATA_DIR", tempfile.mkdtemp(prefix="cd_r17_days_"))

_orig_routes = sys.modules.get("routes")
_orig_stats = sys.modules.get("routes.stats")
_routes_pkg = types.ModuleType("routes")
_routes_pkg.__path__ = [str(ROOT / "routes")]
sys.modules["routes"] = _routes_pkg

from legacy_aliases import install  # noqa: E402

install()

import pytest  # noqa: E402
from flask import Flask  # noqa: E402
from routes import stats  # noqa: E402

# 收集阶段即还原真实 routes 包：空桩若留在 sys.modules，后续测试模块的
# `import routes` 会绑定到空桩（单跑通过、全量跑才暴露的顺序污染）。
if _orig_routes is not None:
    sys.modules["routes"] = _orig_routes
else:
    sys.modules.pop("routes", None)
if _orig_stats is None:
    sys.modules.pop("routes.stats", None)

_app = Flask(__name__)


def _parse(query_string: str):
    with _app.test_request_context("/", query_string=query_string):
        return stats._parse_days_arg()


@pytest.mark.parametrize("query,expected_days,expected_err", [
    ("", 1, None),
    ("days=7", 7, None),
    ("days=30", 30, None),
    ("days=1", 1, None),
])
def test_days_accepted(query, expected_days, expected_err):
    days, err = _parse(query)
    assert err == expected_err
    assert days == expected_days


@pytest.mark.parametrize("query", ["days=0", "days=31", "days=-5", "days=abc"])
def test_days_rejected_400(query):
    days, err = _parse(query)
    assert days is None
    assert err is not None
