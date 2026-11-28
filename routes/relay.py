"""R17: 接力卡片动作执行端点。

请求体::

    { "action": "<RelayActionType>", "data": { ... }, "confirm": true, "card_id": "..." }

响应（支持/不支持均显式标注）::

    { "action": ..., "supported": bool, "status": "ok|error|skipped",
      "result": {...} | null, "reason": str | null }
"""
import logging

from flask import Blueprint, jsonify, request

from services.relay_engine import ALL_ACTION_TYPES, execute_action

logger = logging.getLogger(__name__)

bp = Blueprint("relay", __name__, url_prefix="/api/relay")


@bp.route("/actions", methods=["POST"])
def run_action():
    """执行单个接力动作；不支持的动作返回 supported:false + 原因。

    顶层 ``confirm`` 会并入动作数据再传引擎（兼容 ``data`` 内嵌套 confirm；
    顶层显式传入优先），保证 block_app 二次确认能抵达执行器。
    """
    body = request.get_json(force=True, silent=True) or {}
    action_type = body.get("action") or body.get("type")
    if not action_type:
        return jsonify({"error": "action 必填"}), 400
    if action_type not in ALL_ACTION_TYPES:
        return jsonify({"action": action_type, "supported": False,
                        "status": "skipped", "result": None,
                        "reason": "未知动作类型"}), 400
    action_data = dict(body.get("data") or {})
    if "confirm" in body:
        action_data["confirm"] = body["confirm"]
    try:
        result = execute_action(action_type, action_data)
        return jsonify(result)
    except Exception as e:
        logger.error(f"接力动作执行失败: {e}", exc_info=True)
        return jsonify({"action": action_type, "supported": False,
                        "status": "error", "result": None, "reason": "服务异常"}), 500
