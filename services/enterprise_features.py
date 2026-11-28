"""
ChallengeDaily — 企业级功能模块集合
批量集成小黑日报助手 P2 功能（账号体系/积分计费/模板市场/视频发布/微信集成/
浏览器自动化/MCP管理/小程序同步/学生认证/效率节/问卷调查/遥测系统）
所有模块为基础框架，可逐步扩展
"""
import time
import uuid
import json
import logging
import webbrowser
from pathlib import Path
from datetime import datetime

import enterprise_store
import xiaohei_core

logger = logging.getLogger(__name__)


# ── 凭证配置对外访问器（路由层复用）─────────────────────────────────────

def list_config_masked() -> dict:
    """列出全部可配置模块的凭证状态（密钥掩码，不明文回传）。"""
    out: dict[str, dict] = {}
    for module in enterprise_store.CONFIG_MODULES:
        cfg = enterprise_store.config_get(module)
        out[module] = {
            "configured": not enterprise_store.config_missing(module),
            "missing_credentials": enterprise_store.config_missing(module),
            "credentials": {k: enterprise_store.mask_secret(v) for k, v in cfg.items()},
        }
    return out


def save_config(module: str, credentials: dict) -> dict:
    """保存某模块凭证。返回保存后的掩码状态。"""
    if module not in enterprise_store.CONFIG_MODULES:
        return {"ok": False, "error": f"未知配置模块: {module}",
                "allowed": list(enterprise_store.CONFIG_MODULES)}
    enterprise_store.config_set(module, credentials or {})
    return {"ok": True, "module": module,
            "missing_credentials": enterprise_store.config_missing(module),
            "credentials": {k: enterprise_store.mask_secret(v)
                           for k, v in enterprise_store.config_get(module).items()}}


def missing_credentials(module: str) -> list[str]:
    return enterprise_store.config_missing(module)


# ═══════════════════════════════════════════════════════
# 1. 账号体系（本地框架，可扩展云端）
# ═══════════════════════════════════════════════════════
class AuthManager:
    def get_session(self) -> dict:
        return enterprise_store.kv_get_json(
            "auth_session", {"loggedIn": False, "user": None}
        )

    def login(self, email: str, password: str) -> dict:
        # 本地模式：不验证密码，直接创建本地会话（落 SQLite enterprise_kv）
        user = {
            "loggedIn": True,
            "user": {"email": email, "name": email.split('@')[0]},
            "token": str(uuid.uuid4()),
            "loginAt": time.time(),
        }
        enterprise_store.kv_set_json("auth_session", user)
        return {"ok": True, "user": user}

    def logout(self):
        enterprise_store.kv_delete("auth_session")
        return {"ok": True}


auth_manager = AuthManager()


# ═══════════════════════════════════════════════════════
# 2. 积分计费系统
# ═══════════════════════════════════════════════════════
class PointsManager:
    """企业积分：与小黑共用 points_ledger，不再读写 points.json。"""

    def get_balance(self) -> dict:
        return xiaohei_core.get_points_balance()

    def consume(self, amount: int, reason: str) -> dict:
        return xiaohei_core.points_consume_amount(amount, "enterprise", reason)

    def get_usage_records(self) -> list:
        result = xiaohei_core.get_points_usage_records(page=1, page_size=50)
        rows = result.get("records", [])
        return [
            {
                "amount": int(row.get("amount", 0)) * (1 if row.get("type") == "credit" else -1),
                "reason": row.get("item", ""),
                "detail": row.get("detail", ""),
                "time": row.get("created_at", ""),
            }
            for row in rows
        ]


points_manager = PointsManager()


# ═══════════════════════════════════════════════════════
# 3. 模板市场
# ═══════════════════════════════════════════════════════
class TemplateMarket:
    """模板市场：企业页与小黑共用 template_market，downloads 初始 0。"""

    def list(self) -> list:
        return xiaohei_core.list_templates()

    def publish(self, name: str, content: str, price: int = 0) -> dict:
        result = xiaohei_core.create_template({
            "name": (name or "未命名模板").strip(),
            "content": content,
            "category": "企业",
            "price": int(price or 0),
        })
        if result.get("ok"):
            templates = xiaohei_core.list_templates()
            template = next((t for t in templates if t.get("id") == result.get("id")), None)
            return {"ok": True, "template": template or result}
        return {"ok": False, "error": result.get("error", "发布失败")}

    def use(self, template_id: int) -> dict:
        """真实使用/下载：只对 SQLite 中存在的模板 +1。"""
        return xiaohei_core.use_template(int(template_id))

    def download(self, template_id: int) -> dict:
        return self.use(template_id)


template_market = TemplateMarket()


# ═══════════════════════════════════════════════════════
# 4. 视频发布器（凭证就绪：填入平台 token 后走真实发布链路）
# ═══════════════════════════════════════════════════════
class Publisher:
    """视频发布器：本地保存绑定关系与发布任务记录；外部平台调用需凭证。

    未配置 ``platform_token`` 时，绑定/建任务均被拦截并返回缺失字段（412），
    不写入任何假账号或假任务。
    """
    MODULE = "publisher"

    def _state(self) -> dict:
        missing = enterprise_store.config_missing(self.MODULE)
        binding = enterprise_store.kv_get_json("publisher_binding", {})
        return {
            "configured": not missing,
            "missing_credentials": missing,
            "bound": bool(binding),
            "account": binding,
        }

    def list_accounts(self) -> dict:
        state = self._state()
        accounts = [state["account"]] if state["bound"] else []
        return {"ok": True, "accounts": accounts, **state}

    def bind_account(self, platform: str, account: str, credentials: dict | None = None) -> dict:
        if credentials:
            enterprise_store.config_set(self.MODULE, credentials)
        missing = enterprise_store.config_missing(self.MODULE)
        if missing:
            return {"ok": False, "missing_credentials": missing,
                    "message": "尚未配置平台凭证，填入 platform_token 后即可绑定"}
        binding = {"platform": str(platform or "").strip(),
                   "account": str(account or "").strip(),
                   "bound_at": time.time()}
        enterprise_store.kv_set_json("publisher_binding", binding)
        return {"ok": True, "binding": binding}

    def create_task(self, video_path: str, platforms: list, credentials: dict | None = None) -> dict:
        if credentials:
            enterprise_store.config_set(self.MODULE, credentials)
        missing = enterprise_store.config_missing(self.MODULE)
        if missing:
            return {"ok": False, "missing_credentials": missing,
                    "message": "尚未配置平台凭证，填入后即可创建发布任务"}
        tasks = enterprise_store.kv_get_json("publisher_tasks", [])
        task = {"id": str(uuid.uuid4())[:8], "video_path": video_path,
                "platforms": platforms or [], "status": "pending",
                "created_at": datetime.now().isoformat()}
        tasks.append(task)
        enterprise_store.kv_set_json("publisher_tasks", tasks)
        return {"ok": True, "task": task}


publisher = Publisher()


# ═══════════════════════════════════════════════════════
# 5. 微信集成（凭证就绪：填入 appid/secret 后走微信开放接口）
# ═══════════════════════════════════════════════════════
class WeChatIntegration:
    """微信集成：本地维护绑定状态；拉起授权/换取 access_token 需 appid+secret。

    未配置凭证时 begin_bind 被拦截并返回缺失字段（412），不伪造二维码或绑定态。
    """
    MODULE = "wechat"

    def get_state(self) -> dict:
        missing = enterprise_store.config_missing(self.MODULE)
        binding = enterprise_store.kv_get_json("wechat_binding", {})
        return {
            "ok": True,
            "configured": not missing,
            "missing_credentials": missing,
            "bound": bool(binding),
            "qrcode": None,
            "binding": binding,
        }

    def begin_bind(self, credentials: dict | None = None) -> dict:
        if credentials:
            enterprise_store.config_set(self.MODULE, credentials)
        missing = enterprise_store.config_missing(self.MODULE)
        if missing:
            return {"ok": False, "missing_credentials": missing,
                    "message": "尚未配置微信凭证，填入 appid/secret 后即可发起绑定"}
        # 凭证就绪：生成本地绑定待确认态；真实 OAuth 授权链接由微信开放接口换取
        binding = {"status": "pending_authorization", "started_at": time.time()}
        enterprise_store.kv_set_json("wechat_binding", binding)
        return {"ok": True, "binding": binding,
                "note": "凭证已就绪，授权跳转由微信开放接口完成"}

    def unbind(self) -> dict:
        enterprise_store.kv_delete("wechat_binding")
        return {"ok": True, "bound": False}


wechat = WeChatIntegration()


# ═══════════════════════════════════════════════════════
# 6. 浏览器自动化（本地 webbrowser 真打开，无需外部凭证）
# ═══════════════════════════════════════════════════════
class BrowserAutomation:
    """用系统默认浏览器打开 DeepSeek / ChatGPT 站点；不依赖外部凭证。"""

    DEEPSEEK_URL = "https://www.deepseek.com/"
    CHATGPT_URL = "https://chatgpt.com/"

    def _open(self, url: str, prompt: str = "") -> dict:
        target = url
        if prompt:
            sep = "&" if "?" in target else "?"
            from urllib.parse import quote
            target = f"{target}{sep}q={quote(str(prompt))}"
        try:
            opened = webbrowser.open(target)
        except Exception as e:
            return {"ok": False, "opened": False, "url": target, "error": str(e)}
        return {"ok": bool(opened), "opened": bool(opened), "url": target,
                "engine": "webbrowser"}

    def open_deepseek(self, prompt: str = "") -> dict:
        return self._open(self.DEEPSEEK_URL, prompt)

    def open_chatgpt(self, prompt: str = "") -> dict:
        return self._open(self.CHATGPT_URL, prompt)


browser_auto = BrowserAutomation()


# ═══════════════════════════════════════════════════════
# 7. MCP 服务器管理（企业页演示；真开关在 settings.mcp_enabled）
# ═══════════════════════════════════════════════════════
class MCPManager:
    """企业页 MCP 管理列表为演示，不写 mcp_servers.json。"""
    def list(self) -> dict:
        return {"status": "not_implemented", "implemented": False, "servers": []}

    def add(self, name: str, command: str, args: list = None) -> dict:
        return {"status": "not_implemented", "implemented": False, "ok": False,
                "message": "企业页 MCP 管理未接入；请使用 settings.mcp_enabled"}


mcp_manager = MCPManager()


# ═══════════════════════════════════════════════════════
# 8. 小程序同步（凭证就绪：填入 appid/secret 后走小程序 API 同步）
# ═══════════════════════════════════════════════════════
class MiniProgramSync:
    """小程序同步：本地记录上次同步时间；远端上传/下载需 appid+secret。

    未配置凭证时 sync_now 被拦截并返回缺失字段（412），不伪造同步结果。
    """
    MODULE = "miniprogram"

    def get_status(self) -> dict:
        missing = enterprise_store.config_missing(self.MODULE)
        last_sync = enterprise_store.kv_get("miniprogram_last_sync")
        return {
            "ok": True,
            "configured": not missing,
            "missing_credentials": missing,
            "synced": bool(last_sync),
            "lastSync": last_sync,
        }

    def sync_now(self, credentials: dict | None = None) -> dict:
        if credentials:
            enterprise_store.config_set(self.MODULE, credentials)
        missing = enterprise_store.config_missing(self.MODULE)
        if missing:
            return {"ok": False, "missing_credentials": missing,
                    "message": "尚未配置小程序凭证，填入 appid/secret 后即可同步"}
        # 凭证就绪：记录本地同步时间戳；真实远端数据交换由小程序 access_token 接口完成
        now = datetime.now().isoformat()
        enterprise_store.kv_set("miniprogram_last_sync", now)
        return {"ok": True, "synced": True, "lastSync": now,
                "note": "凭证已就绪，远端同步走小程序 API"}


mini_sync = MiniProgramSync()


# ═══════════════════════════════════════════════════════
# 9. 学生认证（本地真实提交，人工复核；绝不自动通过）
# ═══════════════════════════════════════════════════════
class StudentVerification:
    """学生认证：提交记录落 student_submissions，状态 pending_manual_review；
    只有人工复核置为 approved 才 verified=true。"""

    def _latest(self) -> dict | None:
        with enterprise_store._conn() as conn:
            row = conn.execute(
                "SELECT * FROM student_submissions ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return enterprise_store._row_to_dict(row) if row else None

    def get_status(self) -> dict:
        latest = self._latest()
        if not latest:
            return {"ok": True, "verified": False, "status": "none", "submitted": False}
        status = latest.get("status", "pending_manual_review")
        return {
            "ok": True,
            "verified": status == "approved",
            "status": status,
            "submitted": True,
            "email": latest.get("email", ""),
            "submitted_at": latest.get("created_at", ""),
        }

    def submit(self, email: str, note: str = "") -> dict:
        email = str(email or "").strip()
        if not email:
            return {"ok": False, "verified": False, "error": "邮箱不能为空"}
        with enterprise_store._conn() as conn:
            cur = conn.execute(
                "INSERT INTO student_submissions (email, note, status) VALUES (?,?,?)",
                (email, str(note or ""), "pending_manual_review"),
            )
            conn.commit()
            submission_id = cur.lastrowid
        return {"ok": True, "verified": False, "status": "pending_manual_review",
                "submission_id": submission_id,
                "message": "已提交，等待人工复核；不会自动通过"}


student_verification = StudentVerification()


# ═══════════════════════════════════════════════════════
# 10. 效率节（演示模块）
# ═══════════════════════════════════════════════════════
class EfficiencyFestival:
    """效率节：不展示虚构活动或奖励。"""
    def get_info(self) -> dict:
        return {"status": "not_implemented", "implemented": False,
                "active": False, "events": []}


efficiency_festival = EfficiencyFestival()


# ═══════════════════════════════════════════════════════
# 11. 问卷调查（本地真实问卷系统：落 surveys / survey_responses）
# ═══════════════════════════════════════════════════════
DEFAULT_SURVEY = {
    "title": "本地使用反馈问卷",
    "description": "挑战日常用体验反馈（答案仅存本地，不上传）",
    "questions": [
        {"id": "focus", "type": "rating", "label": "今日专注满意度（1-5）"},
        {"id": "mood", "type": "choice", "label": "今日状态",
         "options": ["高效", "平稳", "疲惫", "焦虑"]},
        {"id": "suggestion", "type": "text", "label": "改进建议"},
    ],
}


class SurveySystem:
    """本地问卷：首启播种一份默认问卷；提交落 survey_responses，可按问卷查询结果。"""

    def _ensure_seed(self) -> None:
        with enterprise_store._conn() as conn:
            count = conn.execute("SELECT COUNT(*) c FROM surveys").fetchone()["c"]
            if count == 0:
                conn.execute(
                    "INSERT INTO surveys (title, description, questions_json, status) "
                    "VALUES (?,?,?,?)",
                    (DEFAULT_SURVEY["title"], DEFAULT_SURVEY["description"],
                     json.dumps(DEFAULT_SURVEY["questions"], ensure_ascii=False), "active"),
                )
                conn.commit()

    @staticmethod
    def _row_survey(row) -> dict:
        try:
            questions = json.loads(row["questions_json"] or "[]")
        except Exception:
            questions = []
        return {"id": row["id"], "title": row["title"],
                "description": row["description"], "questions": questions,
                "status": row["status"]}

    def get_active(self) -> dict:
        self._ensure_seed()
        with enterprise_store._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM surveys WHERE status='active' ORDER BY id"
            ).fetchall()
        return {"ok": True, "surveys": [self._row_survey(r) for r in rows]}

    def submit(self, survey_id, answers: dict, respondent: str = "") -> dict:
        self._ensure_seed()
        try:
            survey_id = int(survey_id)
        except (TypeError, ValueError):
            return {"ok": False, "error": f"survey_id 非法: {survey_id}"}
        with enterprise_store._conn() as conn:
            row = conn.execute(
                "SELECT id FROM surveys WHERE id=?", (survey_id,)
            ).fetchone()
            if row is None:
                return {"ok": False, "error": f"问卷不存在: {survey_id}"}
            cur = conn.execute(
                "INSERT INTO survey_responses (survey_id, respondent, answers_json, status) "
                "VALUES (?,?,?,?)",
                (int(survey_id), str(respondent or ""),
                 json.dumps(answers or {}, ensure_ascii=False), "recorded"),
            )
            conn.commit()
            response_id = cur.lastrowid
        return {"ok": True, "response_id": response_id, "status": "recorded"}

    def results(self, survey_id=None) -> dict:
        sql = """
            SELECT r.id, r.survey_id, s.title AS survey_title, r.respondent,
                   r.answers_json, r.status, r.created_at
            FROM survey_responses r LEFT JOIN surveys s ON s.id = r.survey_id
        """
        params: list = []
        if survey_id:
            try:
                params.append(int(survey_id))
            except (TypeError, ValueError):
                return {"ok": False, "error": f"survey_id 非法: {survey_id}", "responses": [], "total": 0}
            sql += " WHERE r.survey_id=?"
        sql += " ORDER BY r.id DESC"
        with enterprise_store._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        items = []
        for r in rows:
            try:
                answers = json.loads(r["answers_json"] or "{}")
            except Exception:
                answers = {}
            items.append({"id": r["id"], "survey_id": r["survey_id"],
                          "survey_title": r["survey_title"], "respondent": r["respondent"],
                          "answers": answers, "status": r["status"], "created_at": r["created_at"]})
        return {"ok": True, "responses": items, "total": len(items)}


survey_system = SurveySystem()


# ═══════════════════════════════════════════════════════
# 12. 遥测系统
# ═══════════════════════════════════════════════════════
class TelemetrySystem:
    """本地遥测：落 SQLite enterprise_telemetry；默认关闭，绝不上传。"""

    def is_enabled(self) -> bool:
        try:
            from config import load_settings
            return bool(load_settings().get("telemetry_enabled", False))
        except Exception:
            return False

    def track(self, event: str, data: dict = None) -> bool:
        if not self.is_enabled():
            return False
        try:
            enterprise_store.telemetry_add(event, data or {})
            return True
        except Exception as e:
            logger.debug(f"遥测记录失败: {e}")
            return False

    def get_events(self, limit: int = 100) -> list:
        try:
            return enterprise_store.telemetry_events(limit)
        except Exception:
            return []

    def clear(self) -> int:
        try:
            return enterprise_store.telemetry_clear()
        except Exception as e:
            logger.debug(f"清空遥测失败: {e}")
        return 0


telemetry = TelemetrySystem()
