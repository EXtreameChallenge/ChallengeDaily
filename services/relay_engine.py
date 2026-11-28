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
| ``navigate``         | ✅ 可执行      | 校验合法前端路由后回传 route，由前端执行跳转 |
| ``show_insight``     | ✅ 可执行      | 调 deep_analysis.generate_deep_insights 返回真实洞察 payload |
| ``take_break``       | ✅ 可执行      | break_sessions 表落库一条真实休息会话 |
| ``block_app``        | ✅ 可执行      | psutil 两阶段：无 confirm 仅返回匹配进程预览；confirm:true 才终止 |
"""
import logging
import os
from datetime import date, datetime

import db

logger = logging.getLogger(__name__)

# 前端 RelayActionType 全集（与 client/src/components/relay/RelayEngine.tsx 对齐）
ALL_ACTION_TYPES = (
    "start_pomodoro", "complete_todo", "create_todo", "create_goal",
    "create_habit", "block_app", "navigate", "show_insight",
    "take_break", "write_diary",
)

# 合法前端路由白名单（SPA 内部路径）；其余路径后端拒绝回传，避免被当成外链打开
_ALLOWED_ROUTES = {
    "/", "/overview", "/todos", "/goals", "/habits", "/diary", "/diaries",
    "/insight", "/insights", "/reports", "/stats", "/templates", "/settings",
    "/profile", "/leaderboard", "/work-records", "/calendar", "/achievements",
}
_ALLOWED_ROUTE_PREFIXES = ("/todos/", "/goals/", "/habits/", "/diary/", "/templates/")


def _validate_route(route: str) -> tuple[bool, str]:
    """校验路由是合法的 SPA 内部路径。返回 (是否合法, 原因)。"""
    route = str(route or "").strip()
    if not route:
        return False, "缺少 route 字段"
    if "://" in route or route.startswith("//"):
        return False, "仅允许站内路由，不允许外链"
    if not route.startswith("/"):
        return False, "路由必须以 / 开头"
    if ".." in route:
        return False, "路由包含非法路径片段"
    if route in _ALLOWED_ROUTES or any(route.startswith(p) for p in _ALLOWED_ROUTE_PREFIXES):
        return True, ""
    return False, f"路由不在前端白名单内: {route}"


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


def _navigate(data: dict) -> dict:
    route = data.get("route") or data.get("path") or data.get("target")
    ok, reason = _validate_route(route)
    if not ok:
        return {"status": "error", "reason": reason}
    return {"route": str(route).strip()}


def _show_insight(data: dict) -> dict:
    try:
        import deep_analysis
        insights = deep_analysis.generate_deep_insights()
    except Exception as e:
        return {"status": "error", "reason": f"洞察生成失败: {e}"}
    return {"insights": insights}


def _take_break(data: dict) -> dict:
    try:
        duration_min = int(data.get("duration_min") or 5)
    except (TypeError, ValueError):
        return {"status": "error", "reason": "duration_min 必须是整数"}
    duration_min = max(1, min(120, duration_min))
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db.get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO break_sessions (start_time, end_time, duration_min, source, status) "
            "VALUES (?,?,?,?,?)",
            (now, None, duration_min, "relay", "completed"),
        )
        conn.commit()
        session_id = cur.lastrowid
    return {"duration_min": duration_min, "session_id": session_id}


def _match_processes(keyword: str) -> list[dict]:
    import psutil

    kw = keyword.lower()
    me = os.getpid()
    matched: list[dict] = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if proc.pid == me:
                continue
            info = proc.info
            name = info.get("name") or ""
            cmdline = " ".join(info.get("cmdline") or [])
            if kw and (kw in name.lower() or kw in cmdline.lower()):
                matched.append({"pid": proc.pid, "name": name, "cmdline": cmdline})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return matched


def _block_app(data: dict) -> dict:
    keyword = str(
        data.get("app") or data.get("process") or data.get("keyword") or data.get("name") or ""
    ).strip()
    if not keyword:
        return {"status": "error", "reason": "缺少待阻断的应用名/进程名"}
    confirm = bool(data.get("confirm", False))
    try:
        import psutil
    except ImportError:
        return {"status": "error", "reason": "psutil 未安装，无法枚举/阻断进程"}

    matched = _match_processes(keyword)
    # 两阶段：无 confirm 只返回预览列表，绝不终止进程
    if not confirm:
        return {
            "confirm": False,
            "preview": matched,
            "matched": len(matched),
            "action": "preview",
            "note": "需 confirm:true 才会终止匹配进程",
        }

    terminated, failed = [], []
    for item in matched:
        try:
            proc = psutil.Process(item["pid"])
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except psutil.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
            terminated.append({"pid": item["pid"], "name": item["name"]})
        except psutil.NoSuchProcess:
            failed.append({"pid": item["pid"], "reason": "进程已退出"})
        except Exception as e:
            failed.append({"pid": item["pid"], "reason": str(e)})
    return {
        "confirm": True,
        "terminated": terminated,
        "failed": failed,
        "matched": len(matched),
        "action": "terminate",
    }


_HANDLERS = {
    "create_todo": _create_todo,
    "complete_todo": _complete_todo,
    "create_goal": _create_goal,
    "create_habit": _create_habit,
    "write_diary": _write_diary,
    "start_pomodoro": _start_pomodoro,
    "navigate": _navigate,
    "show_insight": _show_insight,
    "take_break": _take_break,
    "block_app": _block_app,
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
