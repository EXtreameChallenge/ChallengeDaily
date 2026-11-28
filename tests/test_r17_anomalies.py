"""R17: 六类行为异常检测服务回归。

独立可跑：仅走 db 层与 services/anomaly_detector，不经过 routes/server
（Linux 下 routes 链路拉起 app_tracker/ctypes.windll，属已知环境阻断）。
"""
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CHALLENGE_DAILY_DATA_DIR", tempfile.mkdtemp(prefix="cd_r17_anom_"))

from legacy_aliases import install  # noqa: E402

install()

import db  # noqa: E402
import pytest  # noqa: E402
from services.anomaly_detector import detect_anomalies  # noqa: E402


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "r17_anom.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.close_thread_conn()
    db._wal_initialized = False
    db.init_db()
    yield db_path
    db.close_thread_conn()
    db._wal_initialized = False


def _add_activity(target_date: str, hhmm: str, category: str, app: str = "Code") -> None:
    db.insert_activity(
        timestamp=f"{target_date} {hhmm}:00",
        screenshot="", app_name=app, window_title="win",
        category=category, summary="", interval_sec=60,
    )


def _types(result: dict) -> set[str]:
    return {a["type"] for a in result["anomalies"]}


def test_empty_db_only_report_missing(temp_db):
    today = date.today().isoformat()
    result = detect_anomalies(today)
    assert _types(result) == {"daily_report_missing"}
    assert len(result["rules"]) == 6


def test_late_night_activity_detected(temp_db):
    today = date.today().isoformat()
    for i in range(31):  # 31 × 60s ≥ 30 分钟阈值
        _add_activity(today, f"23:{i:02d}", "开发", "Code")
    result = detect_anomalies(today)
    assert "late_night_activity" in _types(result)


def test_single_app_overuse_detected(temp_db):
    today = date.today().isoformat()
    with db.get_conn() as conn:
        conn.execute(
            "INSERT INTO app_usage (app_name, window_title, start_time, end_time, duration_sec) "
            "VALUES (?, ?, ?, ?, ?)",
            ("VideoApp", "player", f"{today} 10:00:00", f"{today} 13:20:00", 200 * 60),
        )
        conn.commit()
    result = detect_anomalies(today)
    assert "single_app_overuse" in _types(result)


def test_sedentary_no_switch_detected(temp_db):
    from datetime import datetime, timedelta
    today = date.today().isoformat()
    base = datetime.fromisoformat(f"{today} 09:00:00")
    for i in range(91):  # 91 × 60s ≥ 90 分钟阈值，时间戳逐条递增不撞唯一索引
        ts = (base + timedelta(minutes=i)).strftime("%Y-%m-%d %H:%M:%S")
        db.insert_activity(
            timestamp=ts, screenshot="", app_name="Code", window_title="win",
            category="开发", summary="", interval_sec=60,
        )
    result = detect_anomalies(today)
    assert "sedentary_no_switch" in _types(result)


def test_collection_gap_detected(temp_db):
    today = date.today().isoformat()
    _add_activity(today, "09:00", "开发")
    _add_activity(today, "09:40", "开发")  # 间隔 40 分钟 > 30 分钟阈值
    result = detect_anomalies(today)
    assert "collection_gap" in _types(result)


def test_category_shift_detected(temp_db):
    today = date.today().isoformat()
    # 10 条样本，7 条分心类（生活/娱乐/休息）→ 占比 70% ≥ 60%
    for i in range(7):
        _add_activity(today, f"10:{i:02d}", "娱乐", "Video")
    for i in range(3):
        _add_activity(today, f"11:{i:02d}", "开发")
    result = detect_anomalies(today)
    assert "category_shift" in _types(result)


def test_report_missing_cleared_after_report(temp_db):
    today = date.today().isoformat()
    with db.get_conn() as conn:
        conn.execute(
            "INSERT INTO reports (report_date, content) VALUES (?, ?)",
            (today, "日报正文"),
        )
        conn.commit()
    result = detect_anomalies(today)
    assert "daily_report_missing" not in _types(result)


def test_days7_hit_carries_date(temp_db):
    """近 7 天窗口命中带命中当日 date；昨日深夜活跃在 days=7 下被检出。"""
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    for i in range(31):
        _add_activity(yesterday, f"23:{i:02d}", "开发", "Code")

    result = detect_anomalies(date.today().isoformat(), days=7)
    assert result["days"] == 7
    assert result["window"]["end"] == date.today().isoformat()
    late = [a for a in result["anomalies"] if a["type"] == "late_night_activity"]
    assert len(late) == 1
    assert late[0]["date"] == yesterday


def test_days1_misses_yesterday_hit(temp_db):
    """days=1 只看今天，昨日的异常不计入。"""
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    for i in range(31):
        _add_activity(yesterday, f"23:{i:02d}", "开发", "Code")

    result = detect_anomalies(date.today().isoformat(), days=1)
    assert "late_night_activity" not in _types(result)


def test_anomaly_days_clamped_in_service(temp_db):
    """路由层对非法 days 返回 400；服务层兜底钳制到 1-30。"""
    today = date.today().isoformat()
    assert detect_anomalies(today, days=40)["days"] == 30
    assert detect_anomalies(today, days=0)["days"] == 1
