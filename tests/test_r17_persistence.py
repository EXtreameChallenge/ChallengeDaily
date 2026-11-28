"""R17: 通知历史 / 搜索建议 V41 持久化回归。

独立可跑：直接走 db_layers.persistence 与两个服务类，不经过
routes/server（Linux 下 routes 链路拉起 app_tracker/ctypes.windll，
属已知环境阻断）。
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CHALLENGE_DAILY_DATA_DIR", tempfile.mkdtemp(prefix="cd_r17_persist_"))

from legacy_aliases import install  # noqa: E402

install()

import db  # noqa: E402
import pytest  # noqa: E402
from db_layers import persistence  # noqa: E402
from services.cross_platform import SystemNotifier  # noqa: E402
from services.smart_search import SearchSuggester  # noqa: E402


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "r17_persist.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.close_thread_conn()
    db._wal_initialized = False
    db.init_db()
    yield db_path
    db.close_thread_conn()
    db._wal_initialized = False


def test_v41_tables_created_and_migration_idempotent(temp_db):
    db.init_db()  # 重复执行不报错（幂等）
    with db.get_conn() as conn:
        tables = {r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "notification_history" in tables
    assert "search_suggestions" in tables
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT value FROM schema_version WHERE key='version'").fetchone()
    assert int(row["value"]) == db.SCHEMA_VERSION == 41


def test_notification_write_readback_and_unread(temp_db):
    notifier = SystemNotifier()
    n1 = notifier.notify("标题一", "正文一", category="info")
    n2 = notifier.notify("标题二", "正文二", priority="high")
    assert n1["id"] is not None and n2["id"] is not None

    all_items = notifier.get_all()
    assert len(all_items) == 2
    # 倒序：最新在前
    assert all_items[0]["title"] == "标题二"

    notifier.mark_read(n1["id"])
    unread = notifier.get_unread()
    assert [n["id"] for n in unread] == [n2["id"]]


def test_notification_survives_reopen(temp_db):
    notifier = SystemNotifier()
    notifier.notify("跨重启通知", "正文")
    # 模拟重启：关闭线程局部连接，下次读取按 DB_PATH 重建
    db.close_thread_conn()
    db._wal_initialized = False
    reopened = SystemNotifier()
    items = reopened.get_all()
    assert len(items) == 1
    assert items[0]["title"] == "跨重启通知"


def test_notification_pagination(temp_db):
    for i in range(5):
        persistence.insert_notification(f"通知{i}", f"正文{i}")
    page1 = persistence.list_notifications_paged(limit=2, offset=0)
    page2 = persistence.list_notifications_paged(limit=2, offset=2)
    assert len(page1) == 2 and len(page2) == 2
    ids1 = {r["id"] for r in page1}
    ids2 = {r["id"] for r in page2}
    assert ids1.isdisjoint(ids2)


def test_suggestion_record_and_suggest(temp_db):
    suggester = SearchSuggester()
    suggester.record("focus mode")
    suggester.record("focus mode")
    suggester.record("folder structure")

    fo = suggester.suggest("fol")
    assert [s["suggestion"] for s in fo] == ["folder structure"]

    popular = suggester.get_popular()
    assert popular[0]["suggestion"] == "focus mode"
    assert popular[0]["frequency"] == 2


def test_suggestion_survives_reopen(temp_db):
    suggester = SearchSuggester()
    suggester.record("persistence test")
    db.close_thread_conn()
    db._wal_initialized = False
    reopened = SearchSuggester()
    popular = reopened.get_popular()
    assert any(s["suggestion"] == "persistence test" and s["frequency"] == 1 for s in popular)


def test_clear_notifications(temp_db):
    notifier = SystemNotifier()
    notifier.notify("待清空", "正文")
    notifier.clear_all()
    assert notifier.get_all() == []
    assert persistence.count_notifications() == 0
