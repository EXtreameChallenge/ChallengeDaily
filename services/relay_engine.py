"""R17: 接力引擎（Relay）后端执行器。

前端 RelayEngine 定义了 10 类接力动作；本轮把**能用现有后端能力真实完成**
的动作接到 db 层，无法在后端真实完成的动作在响应里显式标
``supported: False`` 并给出原因，不再做"假执行"。

动作支持矩阵：

| 动作 type            | 后端是否可执行 | 落地方式 / 不支持原因 |
|----------------------|----------------|------------------------|
| ``create_todo``     | ✅ 可执行      | db.insert_todo 创建当日待办 |
| ``complete_todo``    | ✅ 可执行      | db.update_todo 置 completed |
| ``create_goal``     | ✅ 可执行      | db.create_goal 创建长期目标 |
| ``create_habit``     | ✅ 可执行      | db.insert_habit 创建习惯 |
| ``write_diary``      | ✅ 可执行      | db.upsert_diary 写入当日日记 |
| ``start_pomodoro``   | ✅ 可执行      | db.insert_pomodoro_session 起一个 running 番茄 |
| ``navigate``         | ❌ 不支持      | 纯前端路由跳转，后端不持有界面状态 |
| ``show_insight``     | ❌ 不支持      | 纯前端展示动作（打开洞察面板） |
| ``take_break``       | ❌ 不支持      | 后端无休息计时/提醒存储，节奏由客户端倒计时处理 |
| ``block_app``        | ❌ 不支持      | 现有规则为持久分类标签，无限时屏蔽；硬锁机依赖 Windows 原生接口 |
"""
import logging
from datetime import date

import db

logger = logging.getLogger(__name__)

# 前端 RelayActionType 全集（与 client/src/components/relay/RelayEngine.tsx 对齐）
ALL_ACTION_TYPES = (
    "start_pomodoro", "complete_todo", "create_todo", "create_goal",
    "create_habit", "block_app", "navigate", "show_insight",
    "take_break", "write_diary",
)

_UNSUPPORTED_REASONS = {
    "navigate": "纯前端路由跳转，由客户端处理，后端无对应动作",
    "show_insight": "纯前端展示动作（打开洞察面板），后端不持有界面状态",
    "take_break": "现有后端无休息计时/提醒存储，休息节奏由客户端倒计时处理",
    "block_app": "现有应用规则为持久分类标签，无限时屏蔽能力；硬锁机依赖 Windows 原生接口，后端不跨平台执行",
}


def _create_todo(data: dict) -> dict:
    title = str(data.get("title") or data.get("todo_title") or "接力待办").strip()[:200]
    todo_id = db.insert_todo(
        title=title,
        category=data.get("category", "开发"),
        assigned_date=date.today().isoformat(),
    )
    return {"id": todo_id, "title": title}


def _complete_todo(data: dict) -> dict:
    todo_id = data.get("todo_id") or data.get("id")
    if not todo_id:
        return {"status": "error", "reason": "缺少 todo_id"}
    with db.get_conn() as conn:
        row = conn.execute("SELECT id FROM todos WHERE id=?", (int(todo_id),)).fetchone()
    if row is None:
        return {"status": "error", "reason": f"待办 {todo_id} 不存在"}
    db.update_todo(int(todo_id), status="completed")
    return {"id": int(todo_id)}


def _create_goal(data: dict) -> dict:
    title = str(data.get("title") or data.get("goal_title") or "接力改进目标").strip()[:200]
    goal_id = db.create_goal(title=title, description=str(data.get("description") or "")[:500])
    return {"id": goal_id, "title": title}


def _create_habit(data: dict) -> dict:
    name = str(data.get("name") or data.get("habit_name") or "接力习惯").strip()[:100]
    habit_id = db.insert_habit(name=name)
    return {"id": habit_id, "name": name}


def _write_diary(data: dict) -> dict:
    content = str(data.get("content") or data.get("note") or data.get("highlight") or "").strip()[:2000]
    db.upsert_diary(diary_date=date.today().isoformat(), content=content)
    return {"diary_date": date.today().isoformat(), "chars": len(content)}


def _start_pomodoro(data: dict) -> dict:
    task = str(data.get("task") or data.get("title") or "接力专注").strip()[:200]
    duration_min = int(data.get("duration_min") or 25)
    now = date.today().isoformat() + " " + "00:00:00"
    session_id = db.insert_pomodoro_session(
        start_time=now, end_time=None, duration_min=duration_min,
        task=task, category=data.get("category", "开发"),
        status="running", interrupted_count=0, source="relay",
    )
    try:
        from event_bus import push_event
        push_event("pomodoro_update", {"action": "start", "session_id": session_id,
                                       "duration_min": duration_min, "task": task})
    except Exception as e:
        logger.warning("接力番茄 SSE 推送失败（不影响落库）: %s", e)
    return {"id": session_id, "duration_min": duration_min, "task": task}


_HANDLERS = {
    "create_todo": _create_todo,
    "complete_todo": _complete_todo,
    "create_goal": _create_goal,
    "create_habit": _create_habit,
    "write_diary": _write_diary,
    "start_pomodoro": _start_pomodoro,
}


def execute_action(action_type: str, data: dict | None = None) -> dict:
    """执行单个接力动作。

    返回::

        {
          "action": <type>,
          "supported": bool,
          "status": "ok" | "error" | "skipped",
          "result": {...} | None,
          "reason": str | None
        }
    """
    data = data or {}
    if action_type not in ALL_ACTION_TYPES:
        return {"action": action_type, "supported": False, "status": "skipped",
                "result": None, "reason": "未知动作类型"}

    if action_type in _UNSUPPORTED_REASONS:
        return {"action": action_type, "supported": False, "status": "skipped",
                "result": None, "reason": _UNSUPPORTED_REASONS[action_type]}

    handler = _HANDLERS.get(action_type)
    if handler is None:
        return {"action": action_type, "supported": False, "status": "skipped",
                "result": None, "reason": "动作未接入执行器"}

    try:
        result = handler(data)
        if isinstance(result, dict) and result.get("status") == "error":
            return {"action": action_type, "supported": True, "status": "error",
                    "result": None, "reason": result.get("reason")}
        return {"action": action_type, "supported": True, "status": "ok",
                "result": result, "reason": None}
    except Exception as e:
        logger.warning("接力动作 %s 执行失败: %s", action_type, e)
        return {"action": action_type, "supported": True, "status": "error",
                "result": None, "reason": f"执行异常: {e}"}
