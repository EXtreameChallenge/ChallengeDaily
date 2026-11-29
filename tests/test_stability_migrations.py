"""R19-T3 稳定性基线：迁移幂等回归。

独立可跑（不依赖 conftest / routes/server 链路，避开 Linux 下
``services/app_tracker`` 的 ``ctypes.windll`` 阻断）：

    python3 -m pytest tests/test_stability_migrations.py -q \
        --noconftest -o addopts=""

覆盖：
- 临时库把 V1→V43 迁移重放两遍，断言无异常、表集合一致、各表行数一致；
- 到达当前 SCHEMA_VERSION；核心表齐备。

纪律：本文件只读写临时库，不触碰生产库；不 VACUUM。
"""
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CHALLENGE_DAILY_DATA_DIR", tempfile.mkdtemp(prefix="cd_r19_stab_"))

from legacy_aliases import install  # noqa: E402

install()

import db  # noqa: E402


def _ensure_vec(conn) -> bool:
    """在当前连接加载 sqlite_vec 扩展（复用 memory_engine 现成加载逻辑）。

    真实库含 vec0 虚表；未加载扩展时 COUNT/SELECT 报 ``no such module: vec0``。
    扩展不可用返回 False，测试按非向量库口径继续，不硬失败。
    """
    try:
        from services.memory_engine import _load_sqlite_vec

        return bool(_load_sqlite_vec(conn))
    except Exception:
        return False


def _snapshot() -> tuple[list[str], dict[str, int]]:
    """取库快照：排序后的表名 + 每张表的行数。"""
    with db.get_conn() as conn:
        _ensure_vec(conn)
        tables = [
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            ).fetchall()
        ]
        counts: dict[str, int] = {}
        for name in tables:
            row = conn.execute(f'SELECT COUNT(*) AS cnt FROM "{name}"').fetchone()
            counts[name] = row["cnt"]
    return tables, counts


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "r19_stability.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.close_thread_conn()
    db._wal_initialized = False
    db.init_db()
    with db.get_conn() as conn:
        _ensure_vec(conn)
    yield db_path
    db.close_thread_conn()
    db._wal_initialized = False


def test_replay_twice_tables_and_counts_consistent(temp_db):
    """迁移重放两遍：表集合、各表行数与 schema 版本完全一致，无异常。"""
    tables_first, counts_first = _snapshot()

    # 第二遍重放（已处于最新版本，所有版本分支应被跳过/IF NOT EXISTS 幂等）
    db.init_db()
    tables_second, counts_second = _snapshot()

    assert tables_first == tables_second, "两遍迁移后的表集合不一致"
    assert counts_first == counts_second, f"两遍迁移后行数不一致: {counts_first} vs {counts_second}"

    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT value FROM schema_version WHERE key='version'"
        ).fetchone()
    assert row is not None
    assert int(row["value"]) == db.SCHEMA_VERSION == 43


def test_fresh_db_reaches_current_version_with_core_tables(temp_db):
    """全新库迁移到 V43 后核心表齐备。"""
    expected = {
        "activities", "app_usage", "reports", "schema_version",
        "app_category_rules", "daily_profiles", "user_profile",
        "user_corrections", "pomodoro_sessions", "todos", "diaries",
        "achievements", "countdowns", "chat_history", "habits", "habit_logs",
        "plan_meta", "profile_analysis_cache",
        "surveys", "survey_responses", "enterprise_config",
        "student_submissions", "break_sessions",
    }
    tables, _ = _snapshot()
    missing = expected - set(tables)
    assert not missing, f"缺少核心表: {sorted(missing)}"
    assert len(tables) >= 40, f"表数量异常偏少: {len(tables)}"


def test_replay_idempotent_no_count_growth(temp_db):
    """重放不应产生重复基础数据/重复索引（行数零增长）。"""
    _, counts_before = _snapshot()
    for _ in range(2):
        db.init_db()
    _, counts_after = _snapshot()
    assert counts_before == counts_after


def test_vec0_virtual_table_snapshot_compatible(temp_db):
    """含 vec0 虚表的库：加载扩展后快照计数不报错（扩展缺失则跳过）。"""
    with db.get_conn() as conn:
        if not _ensure_vec(conn):
            pytest.skip("sqlite_vec 扩展不可用，跳过 vec0 兼容用例")
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS memories_vec USING vec0("
            "embedding float[4])"
        )
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS doc_chunks_vec USING vec0("
            "embedding float[4])"
        )
        conn.commit()

    tables, counts = _snapshot()
    assert "memories_vec" in tables
    assert "doc_chunks_vec" in tables
    assert counts["memories_vec"] == 0
    assert counts["doc_chunks_vec"] == 0
