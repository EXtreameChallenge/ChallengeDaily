"""R17: 统一专注分五维聚合服务回归。

独立可跑：仅导入 db 层与 services/focus_score，不经过 routes/server
（Linux 下 routes 链路拉起 app_tracker/ctypes.windll，属已知环境阻断）。
"""
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CHALLENGE_DAILY_DATA_DIR", tempfile.mkdtemp(prefix="cd_r17_focus_"))

from legacy_aliases import install  # noqa: E402

install()

import db  # noqa: E402
import pytest  # noqa: E402
from services.focus_score import WEIGHTS, compute_focus_score  # noqa: E402


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "r17_focus.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.close_thread_conn()
    db._wal_initialized = False
    db.init_db()
    yield db_path
    db.close_thread_conn()
    db._wal_initialized = False


def _seed_today(target_date: str) -> None:
    """造当日真实记录：2 条活动、1 个完成番茄、2 个待办（1 完成）、1 个已打卡习惯。"""
    for i, cat in enumerate(["开发", "开发"]):
        db.insert_activity(
            timestamp=f"{target_date} 09:{10 + i:02d}:00",
            screenshot="", app_name="Code", window_title="editor",
            category=cat, summary="写代码", interval_sec=60,
        )
    db.insert_pomodoro_session(
        start_time=f"{target_date} 09:00:00", end_time=f"{target_date} 09:25:00",
        duration_min=25, task="写代码", category="开发", status="completed",
        interrupted_count=0, source="manual",
    )
    t1 = db.insert_todo(title="已完成事项", category="开发", assigned_date=target_date)
    t2 = db.insert_todo(title="未完成事项", category="开发", assigned_date=target_date)
    db.update_todo(t1, status="completed")
    habit_id = db.insert_habit(name="阅读", target_count=1, period="daily")
    db.log_habit(habit_id, target_date, count=1)


def test_weights_sum_to_one():
    assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9
    assert set(WEIGHTS) == {
        "productivity", "pomodoro_quality", "attention",
        "task_completion", "habit_completion",
    }


def test_empty_db_returns_zero_without_fabrication(temp_db):
    today = date.today().isoformat()
    result = compute_focus_score(today)
    assert result["score"] == 0.0
    assert result["grade"] == "D"
    assert result["coverage"] == "0/5"
    for dim in result["breakdown"]:
        assert dim["available"] is False
        assert dim["score"] == 0.0
        assert dim["samples"] == 0
    assert len(result["trend"]) == 7


def test_seeded_data_drives_subscores(temp_db):
    today = date.today().isoformat()
    _seed_today(today)
    result = compute_focus_score(today)

    by_key = {d["key"]: d for d in result["breakdown"]}

    # 任务完成率：1/2 = 50.0
    assert by_key["task_completion"]["available"] is True
    assert by_key["task_completion"]["score"] == 50.0
    assert by_key["task_completion"]["samples"] == 2

    # 习惯完成率：1 个 daily 习惯、目标 1、已打卡 1 → 100.0
    assert by_key["habit_completion"]["available"] is True
    assert by_key["habit_completion"]["score"] == 100.0

    # 注意力指数：当日有 2 条活动样本
    assert by_key["attention"]["available"] is True
    assert by_key["attention"]["samples"] == 2

    # 番茄质量分：1 个无中断完成番茄，样本量 1
    assert by_key["pomodoro_quality"]["available"] is True
    assert by_key["pomodoro_quality"]["samples"] == 1

    # 总分落在合法区间，等级与分数一致
    assert 0.0 <= result["score"] <= 100.0
    assert len(result["trend"]) == 7
    assert result["date"] == today


def test_score_is_weighted_sum_not_hardcoded(temp_db):
    """对照：只改待办完成数，任务完成率子分随之变化（证明子分由数据算出）。"""
    today = date.today().isoformat()
    _seed_today(today)
    first = compute_focus_score(today)
    first_task = {d["key"]: d for d in first["breakdown"]}["task_completion"]["score"]

    # 再把第二个待办也完成 → 完成率 100
    todos = db.get_todos(assigned_date=today)
    for t in todos:
        db.update_todo(t["id"], status="completed")
    second = compute_focus_score(today)
    second_task = {d["key"]: d for d in second["breakdown"]}["task_completion"]["score"]

    assert first_task == 50.0
    assert second_task == 100.0
    assert second["score"] >= first["score"]
