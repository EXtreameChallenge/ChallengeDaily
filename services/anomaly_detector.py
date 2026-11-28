"""R17: 行为异常检测服务（6 类规则）。

文档依据：WORKBENCH_LOOP_PLAN.md P1-3-2 —— `/api/stats/anomalies`
检测 6 类异常，每项含严重程度与可解释证据。所有规则只读取真实落库数据，
**不写死命中结果、不使用 random**；无样本时对应规则不产生命中。

数据源表：
- ``activities``：timestamp / app_name / category / interval_sec
- ``app_usage``：app_name / start_time / duration_sec
- ``reports``：report_date

六类规则与阈值（阈值为模块常量，改动需同步 docstring）：

1. ``late_night_activity`` 深夜高活跃（severity=medium）
   时段 22:00–06:00 的活动累计时长 ≥ 30 分钟
   （记录数 × SCREENSHOT_INTERVAL_SEC ≥ 1800 秒）。
2. ``single_app_overuse`` 单应用超时长（severity=medium）
   单日单应用累计时长 ≥ 180 分钟（10800 秒）；优先 app_usage，
   无 app_usage 记录时回退 activities 估算。
3. ``sedentary_no_switch`` 久坐无切换（severity=medium）
   最长连续同分类会话 ≥ 90 分钟（记录数 × interval_sec ≥ 5400 秒）。
4. ``collection_gap`` 采集断档（severity=high）
   活跃日内相邻两条 activities 记录间隔 > 30 分钟（1800 秒）。
5. ``category_shift`` 分类骤变（severity=low）
   分心类（生活/娱乐/休息）记录占比 ≥ 60% 且当日记录 ≥ 10 条；
   同时给出前 7 天基线占比供对照。
6. ``daily_report_missing`` 日报缺失（severity=low）
   目标日（非未来日）在 reports 表无对应日报记录。
"""
import logging
from datetime import date, datetime, timedelta

import db

logger = logging.getLogger(__name__)

# ── 阈值常量（秒 / 分钟 / 比例） ──
LATE_NIGHT_MIN_MINUTES = 30          # 深夜活跃最低累计时长
APP_OVERUSE_SEC = 180 * 60           # 单应用超时长阈值 180 分钟
SEDENTARY_SEC = 90 * 60              # 久坐无切换阈值 90 分钟
GAP_SEC = 30 * 60                     # 采集断档间隔阈值 30 分钟
DISTRACTION_CATS = {"生活", "娱乐", "休息"}
SHIFT_MIN_RECORDS = 10                # 分类骤变最小样本量
SHIFT_DISTRACTION_RATIO = 0.60       # 分心类占比阈值
BASELINE_DAYS = 7                     # 分类骤变对照基线天数

RULES_DOC = [
    {"type": "late_night_activity", "severity": "medium",
     "rule": "22:00–06:00 活动累计 ≥ 30 分钟"},
    {"type": "single_app_overuse", "severity": "medium",
     "rule": "单日单应用累计 ≥ 180 分钟"},
    {"type": "sedentary_no_switch", "severity": "medium",
     "rule": "最长连续同分类会话 ≥ 90 分钟无切换"},
    {"type": "collection_gap", "severity": "high",
     "rule": "相邻活动记录间隔 > 30 分钟"},
    {"type": "category_shift", "severity": "low",
     "rule": "分心类占比 ≥ 60% 且样本 ≥ 10 条（对照前 7 天基线）"},
    {"type": "daily_report_missing", "severity": "low",
     "rule": "目标日 reports 表无日报记录"},
]


def _parse_ts(raw: str) -> datetime | None:
    """解析 activities.timestamp；失败返回 None。"""
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw))
    except ValueError:
        try:
            return datetime.strptime(str(raw)[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None


def _activities_for(target_date: str) -> list[dict]:
    return db.get_activities(target_date, target_date) or []


def _check_late_night(activities: list[dict], interval_sec: int) -> dict | None:
    late = []
    for a in activities:
        dt = _parse_ts(a.get("timestamp", ""))
        if dt and (dt.hour >= 22 or dt.hour < 6):
            late.append(a)
    minutes = round(len(late) * interval_sec / 60, 1)
    if minutes >= LATE_NIGHT_MIN_MINUTES:
        hours = sorted({_parse_ts(a["timestamp"]).strftime("%H:00") for a in late if _parse_ts(a.get("timestamp", ""))})
        return {
            "type": "late_night_activity", "severity": "medium",
            "title": "深夜高活跃",
            "message": f"深夜时段累计活动 {minutes} 分钟，建议留意作息。",
            "evidence": {"records": len(late), "minutes": minutes, "hours": hours},
            "threshold": {"min_minutes": LATE_NIGHT_MIN_MINUTES},
        }
    return None


def _check_app_overuse(target_date: str) -> dict | None:
    """优先 app_usage 聚合；无记录时回退 activities 估算。"""
    app_sec: dict[str, int] = {}
    source = "app_usage"
    try:
        with db.get_conn() as conn:
            rows = conn.execute(
                "SELECT app_name, COALESCE(SUM(duration_sec), 0) AS sec "
                "FROM app_usage WHERE date(start_time) = ? GROUP BY app_name",
                (target_date,),
            ).fetchall()
        for r in rows:
            app_sec[r["app_name"]] = int(r["sec"] or 0)
    except Exception as e:
        logger.warning("app_usage 聚合失败: %s", e)

    if not app_sec:
        source = "activities"
        activities = _activities_for(target_date)
        interval = _interval_sec()
        for a in activities:
            app = a.get("app_name") or "未知应用"
            app_sec[app] = app_sec.get(app, 0) + interval

    overuse = [(app, sec) for app, sec in app_sec.items() if sec >= APP_OVERUSE_SEC]
    if overuse:
        app, sec = max(overuse, key=lambda x: x[1])
        return {
            "type": "single_app_overuse", "severity": "medium",
            "title": "单应用超时长",
            "message": f"「{app}」当日累计 {round(sec / 60, 1)} 分钟。",
            "evidence": {"app_name": app, "seconds": sec, "source": source},
            "threshold": {"min_seconds": APP_OVERUSE_SEC},
        }
    return None


def _interval_sec() -> int:
    try:
        from config import SCREENSHOT_INTERVAL_SEC
        return int(SCREENSHOT_INTERVAL_SEC)
    except Exception:
        return 60


def _check_sedentary(activities: list[dict], interval_sec: int) -> dict | None:
    ordered = sorted(activities, key=lambda a: a.get("timestamp", ""))
    longest = 0
    longest_cat = None
    cur_cat = None
    cur_count = 0
    for act in ordered:
        cat = act.get("category")
        if cat == cur_cat:
            cur_count += 1
        else:
            if cur_count > longest:
                longest, longest_cat = cur_count, cur_cat
            cur_cat, cur_count = cat, 1
    if cur_count > longest:
        longest, longest_cat = cur_count, cur_cat
    longest_sec = longest * interval_sec
    if longest_sec >= SEDENTARY_SEC:
        return {
            "type": "sedentary_no_switch", "severity": "medium",
            "title": "久坐无切换",
            "message": f"「{longest_cat or '其他'}」连续 {round(longest_sec / 60, 1)} 分钟未切换。",
            "evidence": {"category": longest_cat, "seconds": longest_sec, "records": longest},
            "threshold": {"min_seconds": SEDENTARY_SEC},
        }
    return None


def _check_gap(activities: list[dict]) -> dict | None:
    stamps = sorted(dt for dt in (_parse_ts(a.get("timestamp", "")) for a in activities) if dt)
    max_gap = 0
    gap_at = None
    for prev, curr in zip(stamps, stamps[1:]):
        delta = (curr - prev).total_seconds()
        if delta > max_gap:
            max_gap, gap_at = delta, (prev.isoformat(), curr.isoformat())
    if max_gap > GAP_SEC:
        return {
            "type": "collection_gap", "severity": "high",
            "title": "采集断档",
            "message": f"记录间隔最大 {round(max_gap / 60, 1)} 分钟，可能存在采集中断。",
            "evidence": {"gap_seconds": int(max_gap), "between": gap_at},
            "threshold": {"max_gap_seconds": GAP_SEC},
        }
    return None


def _distraction_ratio(activities: list[dict]) -> tuple[float, int]:
    if not activities:
        return 0.0, 0
    distract = sum(1 for a in activities if a.get("category") in DISTRACTION_CATS)
    return distract / len(activities), len(activities)


def _check_category_shift(target_date: str, activities: list[dict]) -> dict | None:
    ratio, total = _distraction_ratio(activities)
    if total < SHIFT_MIN_RECORDS or ratio < SHIFT_DISTRACTION_RATIO:
        return None
    # 前 7 天基线占比
    baseline_ratios = []
    target = date.fromisoformat(target_date)
    for offset in range(1, BASELINE_DAYS + 1):
        day = (target - timedelta(days=offset)).isoformat()
        base_acts = _activities_for(day)
        if base_acts:
            base_ratio, _ = _distraction_ratio(base_acts)
            baseline_ratios.append(base_ratio)
    baseline = round(sum(baseline_ratios) / len(baseline_ratios), 3) if baseline_ratios else None
    return {
        "type": "category_shift", "severity": "low",
        "title": "分类骤变",
        "message": f"分心类占比 {round(ratio * 100, 1)}%，高于日常基线。",
        "evidence": {"distraction_ratio": round(ratio, 3), "records": total,
                     "baseline_ratio": baseline},
        "threshold": {"min_records": SHIFT_MIN_RECORDS, "ratio": SHIFT_DISTRACTION_RATIO},
    }


def _check_report_missing(target_date: str) -> dict | None:
    if target_date > date.today().isoformat():
        return None
    try:
        with db.get_conn() as conn:
            row = conn.execute(
                "SELECT 1 FROM reports WHERE report_date = ?", (target_date,)
            ).fetchone()
    except Exception as e:
        logger.warning("reports 查询失败: %s", e)
        return None
    if row is None:
        return {
            "type": "daily_report_missing", "severity": "low",
            "title": "日报缺失",
            "message": f"{target_date} 尚未生成日报记录。",
            "evidence": {"report_date": target_date},
            "threshold": {"expected": "reports.report_date 存在记录"},
        }
    return None


def _window_days(target_date: str, days: int) -> list[str]:
    """返回以 target_date 为结尾、长度 days 的连续日期列表（升序）。"""
    end = date.fromisoformat(target_date)
    return [(end - timedelta(days=offset)).isoformat()
            for offset in range(days - 1, -1, -1)]


def detect_anomalies(target_date: str | None = None, days: int = 1) -> dict:
    """检测 6 类异常，返回可解释命中列表；支持单日（days=1，默认）或近 N 天窗口。

    口径：
    - ``days`` 合法范围 1-30；``target_date`` 为窗口结尾日。
    - 窗口内逐日跑全部规则，每条命中记录带 ``date``（命中当日）；
      各规则判定阈值与单日一致（见模块 docstring）。

    返回结构::

        {
          "date": "YYYY-MM-DD",
          "days": 1,
          "window": {"start": ..., "end": ..., "days": 1},
          "anomalies": [ {type, severity, title, message, evidence, threshold, date}, ... ],
          "rules": [ ...六类规则说明... ]
        }
    """
    target_date = target_date or date.today().isoformat()
    days = max(1, min(int(days), 30))
    window = _window_days(target_date, days)
    interval_sec = _interval_sec()

    anomalies: list[dict] = []
    for day in window:
        activities = _activities_for(day)
        checks = [
            lambda a=activities: _check_late_night(a, interval_sec),
            lambda d=day: _check_app_overuse(d),
            lambda a=activities: _check_sedentary(a, interval_sec),
            lambda a=activities: _check_gap(a),
            lambda d=day, a=activities: _check_category_shift(d, a),
            lambda d=day: _check_report_missing(d),
        ]
        for check in checks:
            try:
                hit = check()
            except Exception as e:
                logger.warning("异常规则执行失败 %s: %s", day, e)
                continue
            if hit:
                hit["date"] = day
                anomalies.append(hit)

    return {
        "date": target_date,
        "days": days,
        "window": {"start": window[0], "end": window[-1], "days": days},
        "anomalies": anomalies,
        "rules": RULES_DOC,
    }
