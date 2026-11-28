"""R17: 接力引擎后端执行器回归。

独立可跑：直接对 services/relay_engine 做 db 层真实落库校验，
不经过 routes/server（Linux 下 routes 链路拉起 app_tracker/ctypes.windll，
属已知环境阻断）。
"""
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CHALLENGE_DAILY_DATA_DIR", tempfile.mkdtemp(prefix="cd_r17_relay_"))

from legacy_aliases import install  # noqa: E402

install()

import db  # noqa: E402
import pytest  # noqa: E402
from services.relay_engine import ALL_ACTION_TYPES, execute_action  # noqa: E402


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "r17_relay.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.close_thread_conn()
    db._wal_initialized = False
    db.init_db()
    yield db_path
    db.close_thread_conn()
    db._wal_initialized = False


def test_create_todo_persists(temp_db):
    res = execute_action("create_todo", {"title": "接力待办事项"})
    assert res["supported"] is True
    assert res["status"] == "ok"
    todo_id = res["result"]["id"]
    todos = db.get_todos()
    assert any(t["id"] == todo_id and t["title"] == "接力待办事项" for t in todos)


def test_complete_todo_persists(temp_db):
    todo_id = db.insert_todo(title="待完成", assigned_date=date.today().isoformat())
    res = execute_action("complete_todo", {"todo_id": todo_id})
    assert res["supported"] is True and res["status"] == "ok"
    todo = next(t for t in db.get_todos() if t["id"] == todo_id)
    assert todo["status"] == "completed"


def test_complete_todo_missing_id_error(temp_db):
    res = execute_action("complete_todo", {})
    assert res["status"] == "error"
    assert "todo_id" in res["reason"]


def test_complete_todo_nonexistent_error(temp_db):
    res = execute_action("complete_todo", {"todo_id": 999999})
    assert res["status"] == "error"
    assert "不存在" in res["reason"]


def test_create_goal_persists(temp_db):
    res = execute_action("create_goal", {"title": "年度改进目标"})
    assert res["supported"] is True and res["status"] == "ok"
    goals = db.get_goals()
    assert any(g["id"] == res["result"]["id"] for g in goals)


def test_create_habit_persists(temp_db):
    res = execute_action("create_habit", {"name": "每日复盘"})
    assert res["supported"] is True and res["status"] == "ok"
    habits = db.get_habits()
    assert any(h["id"] == res["result"]["id"] for h in habits)


def test_write_diary_persists(temp_db):
    res = execute_action("write_diary", {"content": "接力记录：今天完成了任务"})
    assert res["supported"] is True and res["status"] == "ok"
    diary = db.get_diary(date.today().isoformat())
    assert diary is not None
    assert "接力记录" in diary["content"]


def test_start_pomodoro_persists(temp_db):
    res = execute_action("start_pomodoro", {"task": "接力专注", "duration_min": 25})
    assert res["supported"] is True and res["status"] == "ok"
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM pomodoro_sessions WHERE id=?",
                            (res["result"]["id"],)).fetchone()
    assert row is not None
    assert row["status"] == "running"
    assert row["source"] == "relay"


def test_r18b_four_actions_wired_to_handlers(temp_db):
    # R18-B：navigate/show_insight/take_break/block_app 已接入执行器，
    # 不再走 unsupported 分支（block_app 仍为预览/确认两阶段）。
    from services.relay_engine import _HANDLERS
    for action in ["navigate", "show_insight", "take_break", "block_app"]:
        assert action in _HANDLERS

    preview = execute_action("block_app", {"app": "no-such-proc-xyz"})
    assert preview["supported"] is True
    assert preview["result"]["confirm"] is False


def test_unknown_action_type_skipped(temp_db):
    res = execute_action("teleport", {})
    assert res["supported"] is False
    assert res["status"] == "skipped"


def test_all_frontend_action_types_covered():
    # 前端 10 类动作要么接入执行器，要么在不支持清单里显式说明
    assert set(ALL_ACTION_TYPES) == {
        "start_pomodoro", "complete_todo", "create_todo", "create_goal",
        "create_habit", "block_app", "navigate", "show_insight",
        "take_break", "write_diary",
    }
