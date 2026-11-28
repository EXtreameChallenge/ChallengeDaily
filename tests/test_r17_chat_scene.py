"""R17: 聊天 scene 白名单与场景提示词映射回归。

独立可跑：不导入 routes/server 包（其初始化链路在 Linux 拉起
app_tracker/ctypes.windll，属已知环境阻断）。validators 模块通过
预置空 routes 包桩直接加载，绕过包 __init__。
"""
import os
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CHALLENGE_DAILY_DATA_DIR", tempfile.mkdtemp(prefix="cd_r17_scene_"))

# 预置 routes 包桩，避免触发 routes/__init__.py 的 Windows 依赖链
_orig_routes = sys.modules.get("routes")
_orig_validators = sys.modules.get("routes.validators")
_routes_pkg = types.ModuleType("routes")
_routes_pkg.__path__ = [str(ROOT / "routes")]
sys.modules["routes"] = _routes_pkg

from legacy_aliases import install  # noqa: E402

install()

import pytest  # noqa: E402
from services.chat_scenes import (  # noqa: E402
    SCENE_KEYS, SCENE_PROMPTS, is_valid_scene, resolve_scene, scene_prompt,
)
from routes import validators  # noqa: E402

# 收集阶段即还原真实 routes 包：pytest 收集先于任何 fixture 收尾，
# 若留桩在 sys.modules，后续测试模块的 `import routes` 会绑定到空桩。
if _orig_routes is not None:
    sys.modules["routes"] = _orig_routes
else:
    sys.modules.pop("routes", None)
if _orig_validators is None:
    sys.modules.pop("routes.validators", None)


def test_scene_prompts_cover_all_keys():
    assert set(SCENE_PROMPTS) == set(SCENE_KEYS)
    for key, prompt in SCENE_PROMPTS.items():
        assert "【当前场景" in prompt
        assert len(prompt) > 10


def test_resolve_scene_falls_back_to_general():
    assert resolve_scene("study_tutor") == "study_tutor"
    assert resolve_scene(None) == "general"
    assert resolve_scene("not_a_scene") == "general"
    assert is_valid_scene(None) is True
    assert is_valid_scene("time_analysis") is True
    assert is_valid_scene("hacker") is False


def test_validator_accepts_known_scene():
    model = validators.AIChatRequest(message="你好", scene="journal_reflection")
    assert model.scene == "journal_reflection"


def test_validator_default_scene_is_general():
    model = validators.AIChatRequest(message="你好")
    assert model.scene == "general"


def test_validator_rejects_unknown_scene():
    with pytest.raises(Exception):
        validators.AIChatRequest(message="你好", scene="fake_scene")


def test_scene_prompt_matches_validator_whitelist():
    """validators Literal 枚举与 chat_scenes 白名单必须一致。"""
    import typing
    scene_field = validators.AIChatRequest.model_fields["scene"]
    allowed = set(typing.get_args(scene_field.annotation)[0].__args__)
    assert allowed == set(SCENE_KEYS)
