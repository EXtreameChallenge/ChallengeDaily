"""R20 隔离门禁：证明 pytest 使用的库路径与生产 userData 路径不同。

生产目录：``%APPDATA%/challenge-daily/backend-data``（Electron userData），
旧版 ``~/.challenge-daily/backend-data``。本文件两条用例在隔离环境下必须通过；
若数据目录被外部环境指向生产路径，conftest.py 会在收集阶段直接 fail。
"""
import os
from pathlib import Path

import pytest

import config


def _prod_dirs():
    dirs = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        dirs.append(Path(appdata) / "challenge-daily" / "backend-data")
    dirs.append(Path.home() / ".challenge-daily" / "backend-data")
    return [p.resolve() for p in dirs]


def test_data_dir_points_to_temp_not_production():
    env_dir = Path(os.environ["CHALLENGE_DAILY_DATA_DIR"]).resolve()
    data_dir = Path(config.DATA_DIR).resolve()
    for prod in _prod_dirs():
        assert env_dir != prod, f"环境数据目录指向生产路径: {env_dir}"
        assert data_dir != prod, f"解析后数据目录指向生产路径: {data_dir}"
        try:
            data_dir.relative_to(prod)
            pytest.fail(f"数据目录位于生产路径之下: {data_dir}")
        except ValueError:
            pass


def test_env_var_set_to_isolated_temp_dir():
    env_dir = Path(os.environ["CHALLENGE_DAILY_DATA_DIR"])
    assert env_dir, "CHALLENGE_DAILY_DATA_DIR 未设置，测试可能回退到开发 data 目录"
    name = env_dir.name
    assert "challengedaily_test_" in name or name.startswith("cd_"), (
        f"数据目录不像临时隔离目录: {env_dir}"
    )
