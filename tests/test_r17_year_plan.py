"""R17: 年度目标（plan_type=year）持久化回归。

独立可跑说明：本文件不导入 routes / server。Linux 环境下 routes 包
初始化链路会拉起 services/app_tracker（依赖 ctypes.windll），属已知
环境阻断；年度目标的真实存储在 db_layers.planning 层，直接对该层做
保存→重连→读回一致性校验。
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CHALLENGE_DAILY_DATA_DIR", tempfile.mkdtemp(prefix="cd_r17_"))

from legacy_aliases import install  # noqa: E402

install()

import db  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """把 DB_PATH 指到临时文件并完成迁移初始化（镜像 tests/conftest 的 temp_db）。"""
    db_path = tmp_path / "r17_year.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.close_thread_conn()
    db._wal_initialized = False
    db.init_db()
    yield db_path
    db.close_thread_conn()
    db._wal_initialized = False


def test_year_meta_save_and_readback(temp_db):
    """year 类型目标保存后，同连接读回标题与目标一致。"""
    db.update_plan_meta(plan_type="year", plan_key="2026",
                        title="年度主线", goal="考研上岸")
    meta = db.get_plan_meta("year", "2026")
    assert meta is not None
    assert meta["plan_type"] == "year"
    assert meta["title"] == "年度主线"
    assert meta["goal"] == "考研上岸"


def test_year_meta_roundtrip_after_reopen(temp_db):
    """模拟进程重启：关闭线程连接后重新读取，year 记录仍在（落盘非内存态）。"""
    db.update_plan_meta("year", "2026", "标题A", "目标A")
    db.close_thread_conn()  # 重启后线程局部连接失效，下次读取按 DB_PATH 重建
    meta = db.get_plan_meta("year", "2026")
    assert meta is not None
    assert meta["title"] == "标题A"
    assert meta["goal"] == "目标A"


def test_year_meta_does_not_collide_with_month_week(temp_db):
    """同 plan_key 不同 plan_type 互不覆盖（plan_meta 唯一键为 (plan_type, plan_key)）。"""
    db.update_plan_meta("year", "2026", "年目标", "年目标描述")
    db.update_plan_meta("month", "2026-07", "月目标", "月目标描述")
    year_meta = db.get_plan_meta("year", "2026")
    month_meta = db.get_plan_meta("month", "2026-07")
    assert year_meta["title"] == "年目标"
    assert month_meta["title"] == "月目标"


def test_plan_type_whitelist():
    """白名单包含 year，非法层级被拒。"""
    from db_layers.planning import PLAN_TYPES, is_valid_plan_type
    assert "year" in PLAN_TYPES
    assert is_valid_plan_type("year")
    assert is_valid_plan_type("month")
    assert is_valid_plan_type("week")
    assert not is_valid_plan_type("decade")
    assert not is_valid_plan_type("")
