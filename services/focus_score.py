"""R17: 统一专注分（Focus Score）聚合服务。

文档依据：WORKBENCH_LOOP_PLAN.md P0-1-1 —— `/api/stats/focus-score`
融合 5 套评分维度，返回 ``{ score, grade, breakdown, trend }``。

五维与权重（权重为固定值，总和 1.00；改动权重需同步文档）：

| 维度 key            | 权重 | 数据源（真实落库表）                         | 子分口径                       |
|---------------------|------|----------------------------------------------|--------------------------------|
| ``productivity``    | 0.40 | activities / pomodoro_sessions               | growth_service 生产力分 0-100  |
| ``pomodoro_quality`` | 0.25 | pomodoro_sessions                           | 番茄质量分 0-100               |
| ``attention``       | 0.20 | activities                                   | 注意力指数 focus_efficiency 0-100 |
| ``task_completion`` | 0.10 | todos                                        | 当日待办完成率 0-100           |
| ``habit_completion``| 0.05 | habits / habit_logs                          | 当日习惯达成率 0-100           |

口径说明：
- 所有子分均由当日真实记录计算，**不写死数值、不使用 random**；
- 某维度当日无样本或查询异常时，``available=False``、子分记 0，并在
  ``samples`` 中标注样本量；总分仍按固定权重加权（无样本维度不产生贡献）；
- ``trend`` 为最近 7 天（含今天）每日总分，逐日 best-effort 计算。
"""
import logging
from datetime import date, timedelta

import db

logger = logging.getLogger(__name__)

# 五维权重（与文档公式一致，总和必须为 1.00）
WEIGHTS = {
    "productivity": 0.40,
    "pomodoro_quality": 0.25,
    "attention": 0.20,
    "task_completion": 0.10,
    "habit_completion": 0.05,
}

_DIM_LABELS = {
    "productivity": "生产力分",
    "pomodoro_quality": "番茄质量分",
    "attention": "注意力指数",
    "task_completion": "任务完成率",
    "habit_completion": "习惯完成率",
}


def _grade(score: float) -> str:
    """等级阈值与 routes/stats.py 的 FocusScoreCalendar 保持一致。"""
    if score >= 90:
        return "S"
    if score >= 75:
        return "A"
    if score >= 60:
        return "B"
    if score >= 40:
        return "C"
    return "D"


def _productivity_dim(target_date: str) -> dict:
    """生产力分：复用 growth_service.compute_productivity_score。"""
    try:
        import growth_service  # legacy alias → services/growth_service
        result = growth_service.compute_productivity_score(target_date)
        score = float(result.get("score", 0) or 0)
        samples = int(result.get("total_active_min", 0) or 0)
        available = samples > 0
        return {"score": round(min(max(score, 0), 100), 1) if available else 0.0,
                "available": available, "samples": samples}
    except Exception as e:
        logger.warning("productivity 维度计算失败 %s: %s", target_date, e)
        return {"score": 0.0, "available": False, "samples": 0}


def _pomodoro_quality_dim(target_date: str) -> dict:
    """番茄质量分：复用 db.get_pomodoro_quality_score。"""
    try:
        result = db.get_pomodoro_quality_score(target_date)
        score = float(result.get("score", 0) or 0)
        samples = int(result.get("total", 0) or 0)
        available = samples > 0
        return {"score": round(min(max(score, 0), 100), 1) if available else 0.0,
                "available": available, "samples": samples}
    except Exception as e:
        logger.warning("pomodoro_quality 维度计算失败 %s: %s", target_date, e)
        return {"score": 0.0, "available": False, "samples": 0}


def _focus_efficiency(activities: list[dict]) -> float:
    """专注效率（与 report_layers.aggregation._compute_attention_index 同口径）。

    按分类切分连续会话：深度会话（时长 ≥ 25 分钟）占比 × 100 × 2，封顶 100。
    此处不导入 aggregation 模块——该模块顶层硬依赖 Windows 的 app_tracker，
    在 Linux 测试环境不可用；纯计算逻辑在此自包含复刻。
    """
    from config import SCREENSHOT_INTERVAL_SEC
    if not activities:
        return 0.0
    ordered = sorted(activities, key=lambda a: a.get("timestamp", ""))
    sessions: list[int] = []
    current_cat = ordered[0].get("category")
    current_count = 1
    for act in ordered[1:]:
        if act.get("category") == current_cat:
            current_count += 1
        else:
            sessions.append(current_count)
            current_cat = act.get("category")
            current_count = 1
    sessions.append(current_count)
    total = len(sessions)
    if total == 0:
        return 0.0
    deep = sum(1 for cnt in sessions if cnt * SCREENSHOT_INTERVAL_SEC >= 25 * 60)
    return round(min(100, deep / total * 100 * 2), 1)


def _attention_dim(target_date: str) -> dict:
    """注意力指数：activities 分类会话切分 → 专注效率 focus_efficiency。"""
    try:
        activities = db.get_activities(target_date, target_date) or []
        if not activities:
            return {"score": 0.0, "available": False, "samples": 0}
        score = _focus_efficiency(activities)
        return {"score": round(min(max(score, 0), 100), 1),
                "available": True, "samples": len(activities)}
    except Exception as e:
        logger.warning("attention 维度计算失败 %s: %s", target_date, e)
        return {"score": 0.0, "available": False, "samples": 0}


def _task_completion_dim(target_date: str) -> dict:
    """当日待办完成率：completed / 当日待办总数 × 100。"""
    try:
        todos = db.get_todos(assigned_date=target_date) or []
        total = len(todos)
        if total == 0:
            return {"score": 0.0, "available": False, "samples": 0}
        done = sum(1 for t in todos if t.get("status") == "completed")
        return {"score": round(done / total * 100, 1), "available": True, "samples": total}
    except Exception as e:
        logger.warning("task_completion 维度计算失败 %s: %s", target_date, e)
        return {"score": 0.0, "available": False, "samples": 0}


def _habit_completion_dim(target_date: str) -> dict:
    """当日习惯达成率：已打卡量 / 目标量 × 100（仅统计 daily 习惯）。"""
    try:
        habits = db.get_habits() or []
        daily = [h for h in habits if h.get("period", "daily") == "daily"]
        if not daily:
            return {"score": 0.0, "available": False, "samples": 0}
        logged = db.get_habit_logs() or []
        logged_map = {r["habit_id"]: int(r.get("count", 1) or 1) for r in logged}
        target_total = 0
        done_total = 0
        for h in daily:
            target = max(1, int(h.get("target_count", 1) or 1))
            target_total += target
            done_total += min(logged_map.get(h["id"], 0), target)
        if target_total == 0:
            return {"score": 0.0, "available": False, "samples": 0}
        return {"score": round(done_total / target_total * 100, 1),
                "available": True, "samples": len(daily)}
    except Exception as e:
        logger.warning("habit_completion 维度计算失败 %s: %s", target_date, e)
        return {"score": 0.0, "available": False, "samples": 0}


_DIM_FUNCS = {
    "productivity": _productivity_dim,
    "pomodoro_quality": _pomodoro_quality_dim,
    "attention": _attention_dim,
    "task_completion": _task_completion_dim,
    "habit_completion": _habit_completion_dim,
}


def _score_for_day(target_date: str) -> dict:
    """计算单日五维明细与加权总分。"""
    breakdown = []
    total = 0.0
    available_dims = 0
    for key, weight in WEIGHTS.items():
        dim = _DIM_FUNCS[key](target_date)
        if dim["available"]:
            available_dims += 1
        total += dim["score"] * weight
        breakdown.append({
            "key": key,
            "label": _DIM_LABELS[key],
            "score": dim["score"],
            "weight": weight,
            "available": dim["available"],
            "samples": dim["samples"],
        })
    total = round(min(max(total, 0), 100), 1)
    return {
        "date": target_date,
        "score": total,
        "grade": _grade(total),
        "breakdown": breakdown,
        "available_dims": available_dims,
        "total_dims": len(WEIGHTS),
    }


def compute_focus_score(target_date: str | None = None) -> dict:
    """聚合当日统一专注分。

    返回结构::

        {
          "date": "YYYY-MM-DD",
          "score": 0-100,
          "grade": "S|A|B|C|D",
          "breakdown": [ {key,label,score,weight,available,samples}, ... ],
          "weights": { ...五维权重... },
          "coverage": "available_dims/total_dims",
          "trend": [ {"date":..., "score":...}, ... 最近 7 天 ]
        }
    """
    target_date = target_date or date.today().isoformat()
    current = _score_for_day(target_date)

    trend = []
    for offset in range(6, -1, -1):
        day = (date.fromisoformat(target_date) - timedelta(days=offset)).isoformat()
        day_result = _score_for_day(day)
        trend.append({"date": day, "score": day_result["score"]})

    return {
        "date": current["date"],
        "score": current["score"],
        "grade": current["grade"],
        "breakdown": current["breakdown"],
        "weights": dict(WEIGHTS),
        "coverage": f"{current['available_dims']}/{current['total_dims']}",
        "trend": trend,
    }
