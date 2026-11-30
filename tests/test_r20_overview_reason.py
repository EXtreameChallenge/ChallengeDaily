"""R20 overview-summary 原因码回归。

覆盖静默空串分支：no_api_key / busy / circuit_open / rate_limited / no_activity。
每个用例清空概览缓存，避免命中上一条用例的缓存；summary 字段始终保留（向后兼容）。
"""
import pytest

import config
import ai_client
import routes.agent as agent


@pytest.fixture(autouse=True)
def _clear_overview_cache():
    agent._overview_cache.clear()
    yield
    agent._overview_cache.clear()


def test_no_api_key_returns_reason(authed_client, monkeypatch):
    monkeypatch.setattr(config, "AI_API_KEY", "")
    resp = authed_client.get("/api/ai/overview-summary")
    body = resp.get_json()
    assert resp.status_code == 200
    assert body["reason"] == "no_api_key"
    assert body["summary"] == ""


def test_busy_when_lock_held(authed_client, monkeypatch):
    monkeypatch.setattr(config, "AI_API_KEY", "test-key")
    agent._overview_lock.acquire()
    try:
        resp = authed_client.get("/api/ai/overview-summary")
        body = resp.get_json()
        assert body["reason"] == "busy"
        assert body["summary"] == ""
    finally:
        agent._overview_lock.release()


def test_circuit_open_reason(authed_client, monkeypatch):
    monkeypatch.setattr(config, "AI_API_KEY", "test-key")
    monkeypatch.setattr(ai_client, "_cb_check", lambda: False)
    resp = authed_client.get("/api/ai/overview-summary")
    body = resp.get_json()
    assert body["reason"] == "circuit_open"
    assert body["summary"] == ""


def test_rate_limited_reason(authed_client, monkeypatch):
    monkeypatch.setattr(config, "AI_API_KEY", "test-key")
    monkeypatch.setattr(ai_client, "_cb_check", lambda: True)
    monkeypatch.setattr(ai_client, "_rate_limit_check", lambda model_type="text": False)
    resp = authed_client.get("/api/ai/overview-summary")
    body = resp.get_json()
    assert body["reason"] == "rate_limited"
    assert body["summary"] == ""


def test_no_activity_reason(authed_client, monkeypatch, temp_db):
    monkeypatch.setattr(config, "AI_API_KEY", "test-key")
    monkeypatch.setattr(ai_client, "_cb_check", lambda: True)
    monkeypatch.setattr(ai_client, "_rate_limit_check", lambda model_type="text": True)
    resp = authed_client.get("/api/ai/overview-summary")
    body = resp.get_json()
    assert body["reason"] == "no_activity"
    assert body["summary"] == ""
