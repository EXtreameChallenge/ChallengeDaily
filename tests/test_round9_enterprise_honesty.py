"""轮9 企业域诚实化回归：B22/B11/B23/B26/B29 的硬断言。"""
import json
import os

import config
from enterprise_features import telemetry
from report_channels import WeComReportChannel


def test_b22_core_endpoints_do_not_include_scaffold(authed_client):
    import routes
    import enterprise_plugin

    # R17: 新增 relay 蓝图（relay_bp），蓝图 60→61；实测 61
    assert len(routes.ALL_BLUEPRINTS) == 61
    # 轮10：原 937 - 510 个 P 系列端点 + 2 个真实模板端点 = 429
    # R16: +1 真实端点 POST /api/mubu/import-opml（原 429 快照已过期）
    # R17: +5 真实路由，端点 430→435；R18-B: +3 真实路由（survey/results、config GET、config PUT），435→438
    # R20: +1 真实路由 POST /api/mubu/report（Electron 上报 cookie 有效态），438→439；实测 439
    assert sum(len(bp.deferred_functions) for bp in routes.ALL_BLUEPRINTS) == 439
    assert len(enterprise_plugin.load_blueprints()) == 43

    status = authed_client.get("/api/enterprise/plugin/status").get_json()
    assert status["configured"] is False
    assert status["registered"] is False
    assert status["manifest_blueprints"] == 43
    assert status["manifest_endpoints"] == 811


def test_b22_clipboard_core_still_registered(authed_client):
    # 剪贴板 3 个端点留在 core，不能随 43 域一起移走
    resp = authed_client.get("/api/platform/clipboard")
    assert resp.status_code == 200
    assert "items" in resp.get_json()


def test_b22_plugin_registers_only_when_enabled(monkeypatch):
    from flask import Flask
    import enterprise_plugin

    monkeypatch.setenv("CHALLENGEDAILY_ENTERPRISE_PLUGIN", "1")
    app = Flask(__name__)
    status = enterprise_plugin.register(app)
    assert status["enabled"] is True
    assert status["registered"] is True
    assert status["blueprints"] == 43
    assert status["endpoints"] == 811
    assert len(app.url_map._rules) == 812  # 811 个 API 规则 + Flask 自带 static


def test_b11_enterprise_demo_modules_do_not_fake_success(authed_client, monkeypatch):
    import enterprise_features
    # 浏览器打开走系统 webbrowser；桩掉真实调用，避免测试拉起本机默认浏览器
    monkeypatch.setattr(enterprise_features.webbrowser, "open", lambda url: True)

    # 凭证门控模块：未配置必填凭证 → 412 + 具体缺失字段，不写假账号/任务/绑定
    gated = {
        "/api/enterprise/publisher/bind": ({"platform": "douyin", "account": "x"}, {"platform_token"}),
        "/api/enterprise/publisher/task": ({"videoPath": "x.mp4", "platforms": ["douyin"]}, {"platform_token"}),
        "/api/enterprise/wechat/begin": ({}, {"appid", "secret"}),
        "/api/enterprise/miniprogram/sync": ({}, {"appid", "secret"}),
    }
    for path, (payload, fields) in gated.items():
        resp = authed_client.post(path, json=payload)
        data = resp.get_json()
        assert resp.status_code == 412, path
        assert data["ok"] is False, path
        assert set(data["missing_credentials"]) == fields, path

    # 本地真实实现：浏览器打开（无外部凭证）
    deep = authed_client.post("/api/enterprise/browser/deepseek", json={"prompt": "x"})
    assert deep.status_code == 200
    deep_body = deep.get_json()
    assert deep_body["ok"] is True
    assert "deepseek.com" in deep_body["url"]

    # 学生提交：本地落库、待人工复核，绝不自动通过
    student = authed_client.post("/api/enterprise/student/submit", json={"email": "student@example.com"})
    assert student.status_code == 200
    student_body = student.get_json()
    assert student_body["ok"] is True
    assert student_body["verified"] is False
    assert student_body["status"] == "pending_manual_review"

    # 问卷本地往返：种子问卷提交 → 成功落库
    active = authed_client.get("/api/enterprise/survey/active").get_json()
    assert active["ok"] is True and active["surveys"]
    sid = active["surveys"][0]["id"]
    submitted = authed_client.post(
        "/api/enterprise/survey/submit",
        json={"survey_id": sid, "answers": {"focus": 4}},
    )
    assert submitted.status_code == 200
    assert submitted.get_json()["ok"] is True

    # 仍为占位的模块：MCP 新增保持 501 not_implemented，不回假成功
    mcp = authed_client.post("/api/enterprise/mcp/add", json={"name": "x", "command": "x"})
    assert mcp.status_code == 501
    mcp_data = mcp.get_json()
    assert mcp_data["status"] == "not_implemented"
    assert mcp_data["implemented"] is False

    # 只读状态：本地真实状态回传（凭证未配置如实标注），不把空数据伪装成真实空态
    state_real = {
        "/api/enterprise/publisher/accounts": {"configured": False},
        "/api/enterprise/wechat/state": {"configured": False, "bound": False},
        "/api/enterprise/miniprogram/status": {"configured": False, "synced": False},
        "/api/enterprise/student/status": {"verified": False},
        "/api/enterprise/survey/active": {"ok": True},
    }
    for path, expect in state_real.items():
        data = authed_client.get(path).get_json()
        for key, value in expect.items():
            assert data[key] == value, path

    # 仍为演示占位的只读模块：明确标注 not_implemented/demo
    for path in ["/api/enterprise/mcp/list", "/api/enterprise/festival/info"]:
        data = authed_client.get(path).get_json()
        assert data["status"] == "not_implemented", path
        assert data["demo"] is True, path
        assert data["implemented"] is False, path


def test_b11_internal_demo_classes_do_not_fake_success(monkeypatch):
    import enterprise_features
    from enterprise_features import (
        publisher, wechat, browser_auto, mcp_manager, mini_sync,
        student_verification, efficiency_festival, survey_system,
    )

    # 桩掉系统浏览器调用，避免测试拉起本机默认浏览器
    monkeypatch.setattr(enterprise_features.webbrowser, "open", lambda url: True)

    # 凭证门控：缺凭证返回 ok=False + 具体缺失字段清单
    pub_task = publisher.create_task("x.mp4", ["douyin"])
    assert pub_task["ok"] is False
    assert set(pub_task["missing_credentials"]) == {"platform_token"}

    wx = wechat.begin_bind()
    assert wx["ok"] is False
    assert set(wx["missing_credentials"]) == {"appid", "secret"}

    mp = mini_sync.sync_now()
    assert mp["ok"] is False
    assert set(mp["missing_credentials"]) == {"appid", "secret"}

    # 浏览器：真实走 webbrowser（桩系统调用），回传打开 URL
    chat = browser_auto.open_chatgpt("x")
    assert chat["engine"] == "webbrowser"
    assert "chatgpt.com" in chat["url"]
    assert chat["opened"] is True

    # MCP / 效率节：保持占位，不回假成功
    mcp = mcp_manager.add("x", "x")
    assert mcp["ok"] is False
    assert mcp["status"] == "not_implemented"
    fest = efficiency_festival.get_info()
    assert fest["active"] is False
    assert fest["status"] == "not_implemented"

    # 学生提交：本地落库、待人工复核，绝不自动通过
    sub = student_verification.submit("x@example.com")
    assert sub["ok"] is True
    assert sub["verified"] is False
    assert sub["status"] == "pending_manual_review"

    # 问卷：种子问卷可读；非法 id 如实报错，不臆造结果
    active = survey_system.get_active()
    assert active["ok"] is True
    assert active["surveys"]
    assert survey_system.submit("x", {})["ok"] is False


def test_b23_cv_no_random_faces_or_barcodes():
    from cv_engine import FaceDetector, BarcodeScanner, OCRExtractor

    face = FaceDetector.detect(640, 480)
    assert face["count"] == 0 and face["faces"] == []
    assert face["status"] == "not_implemented" and face["implemented"] is False

    barcode = BarcodeScanner.scan("image-1")
    assert barcode["data"] is None and barcode["type"] is None
    assert barcode["confidence"] == 0.0
    assert barcode["status"] == "not_implemented" and barcode["implemented"] is False

    ocr = OCRExtractor.extract("image-1")
    assert ocr["fields"] == {} and ocr["confidence"] == 0.0
    assert ocr["status"] == "not_implemented" and ocr["implemented"] is False


def test_b26_telemetry_default_off_and_toggle(tmp_path, monkeypatch):
    import enterprise_store
    enterprise_store.telemetry_clear()
    config.save_settings({**config.load_settings(), "telemetry_enabled": False})
    try:
        assert telemetry.track("capture_failed", {"stage": "screenshot"}) is False
        assert enterprise_store.telemetry_count() == 0

        config.save_settings({**config.load_settings(), "telemetry_enabled": True})
        assert telemetry.track("capture_failed", {"stage": "screenshot"}) is True
        events = telemetry.get_events()
        assert len(events) == 1
        assert events[0]["event"] == "capture_failed"
        assert events[0]["data"]["stage"] == "screenshot"
        assert enterprise_store.telemetry_count() == 1
    finally:
        config.save_settings({**config.load_settings(), "telemetry_enabled": False})
        enterprise_store.telemetry_clear()


def test_b29_wecom_webhook_payload_and_errcode(monkeypatch):
    captured = {}

    class FakeResponse:
        def __init__(self, body):
            self.body = body

        def read(self):
            return json.dumps(self.body).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=15):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return FakeResponse({"errcode": 0, "errmsg": "ok"})

    monkeypatch.setattr("report_channels.urllib.request.urlopen", fake_urlopen)
    channel = WeComReportChannel({
        "webhook_url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test-key"
    })
    result = channel.submit("今天完成了 B29", "2026-11-21")
    assert result["success"] is True
    assert result["channel"] == "wecom_report"
    assert captured["body"]["msgtype"] == "markdown"
    assert "工作日报 2026-11-21" in captured["body"]["markdown"]["content"]
    assert "今天完成了 B29" in captured["body"]["markdown"]["content"]

    # 非群机器人地址必须拒绝，避免把 webhook 配成任意 URL
    bad = WeComReportChannel({"webhook_url": "https://example.com/hook"}).submit("x")
    assert bad["success"] is False
    assert "企业微信群机器人地址" in bad["message"]
