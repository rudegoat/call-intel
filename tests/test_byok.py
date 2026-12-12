"""Visitor keys replace the owner's key for one request and are never logged."""
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config
import app.main as main
from app import ratelimit


VISITOR = "sk-ant-api03-visitor-SHOULD-NOT-LEAK"
OWNER = "sk-ant-owner-SHOULD-NOT-LEAK"
MODEL_JSON = (
    '{"company":"Lumenfield","call_stage":"discovery","sentiment":"neutral",'
    '"summary":"visitor-key-run-marker","meddpicc":{}}'
)


@pytest.fixture
def clean_limits():
    ratelimit._hits.clear()
    ratelimit._daily_total[0] = 0
    ratelimit._day_stamp[0] = ""
    yield
    ratelimit._hits.clear()
    ratelimit._daily_total[0] = 0
    ratelimit._day_stamp[0] = ""


def _fake_messages(seen):
    def fake_post(url, headers=None, json=None, timeout=None):
        seen["url"] = url
        seen["key"] = (headers or {}).get("x-api-key")
        seen["max_tokens"] = (json or {}).get("max_tokens")
        seen["prompt"] = (json or {})["messages"][0]["content"]
        seen["calls"] = seen.get("calls", 0) + 1

        class Resp:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return {"content": [{"text": MODEL_JSON}]}

        return Resp()

    return fake_post


def test_visitor_key_is_forwarded_and_not_logged(monkeypatch, caplog, clean_limits):
    monkeypatch.setattr(config, "MOCK", False)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", OWNER)
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "sekrit")
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("UPSTASH_REDIS_REST_TOKEN", raising=False)
    seen = {}
    monkeypatch.setattr("app.extractor.httpx.post", _fake_messages(seen))
    caplog.set_level(logging.DEBUG)
    with TestClient(main.app) as client:
        res = client.post("/process", json={"call_id": "call-01", "anthropic_api_key": VISITOR})
    assert res.status_code == 200, res.text
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    assert seen["key"] == VISITOR
    assert seen["key"] != OWNER
    assert seen["calls"] == 1
    assert seen["max_tokens"] == config.MAX_OUTPUT_TOKENS
    assert seen["max_tokens"] <= 4096
    assert "Elena" in seen["prompt"] or "Lumenfield" in seen["prompt"]
    assert len(seen["prompt"]) < config.MAX_TRANSCRIPT_CHARS + 20000
    body = res.text
    assert res.json()["extraction"]["summary"] == "visitor-key-run-marker"
    assert VISITOR not in body
    assert OWNER not in body
    assert "SHOULD-NOT-LEAK" not in body
    assert "SHOULD-NOT-LEAK" not in caplog.text
    assert VISITOR not in caplog.text


def test_owner_key_is_used_only_with_the_demo_secret(monkeypatch, caplog, clean_limits):
    monkeypatch.setattr(config, "MOCK", False)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", OWNER)
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "sekrit")
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("UPSTASH_REDIS_REST_TOKEN", raising=False)
    seen = {}
    monkeypatch.setattr("app.extractor.httpx.post", _fake_messages(seen))
    caplog.set_level(logging.DEBUG)
    with TestClient(main.app) as client:
        missing = client.post("/process", json={"call_id": "call-01"})
        assert missing.status_code == 401
        assert seen == {}
        ok = client.post(
            "/process",
            json={"call_id": "call-01"},
            headers={"X-Webhook-Secret": "sekrit"},
        )
    assert ok.status_code == 200, ok.text
    assert seen["key"] == OWNER
    assert OWNER not in ok.text
    assert OWNER not in caplog.text


def test_bad_visitor_key_does_not_fall_back_to_the_owner(monkeypatch, clean_limits):
    monkeypatch.setattr(config, "MOCK", False)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", OWNER)
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "sekrit")

    def boom(*_args, **_kwargs):
        raise AssertionError("model was called")

    monkeypatch.setattr("app.extractor.httpx.post", boom)
    with TestClient(main.app) as client:
        domain = client.post(
            "/process",
            json={"call_id": "call-01", "anthropic_api_key": "www.contenttorque.com"},
            headers={"X-Webhook-Secret": "sekrit"},
        )
        admin = client.post(
            "/process",
            json={"call_id": "call-01", "anthropic_api_key": "sk-ant-admin-SHOULD-NOT-LEAK"},
            headers={"X-Webhook-Secret": "sekrit"},
        )
    assert domain.status_code == 422
    assert "www.contenttorque.com" not in domain.text
    assert "Please enter a URL" not in domain.text
    assert "sk-ant-" in domain.json()["detail"]
    assert admin.status_code == 422
    assert "SHOULD-NOT-LEAK" not in admin.text
    assert "Admin" in admin.json()["detail"]


def test_rejected_provider_key_is_not_echoed(monkeypatch, caplog, clean_limits):
    monkeypatch.setattr(config, "MOCK", False)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", OWNER)
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("UPSTASH_REDIS_REST_TOKEN", raising=False)
    caplog.set_level(logging.DEBUG)

    def fake_post(url, headers=None, json=None, timeout=None):
        key = headers["x-api-key"]
        request = httpx.Request("POST", url)
        response = httpx.Response(401, request=request, text="authentication_error " + key)
        raise httpx.HTTPStatusError("401", request=request, response=response)

    monkeypatch.setattr("app.extractor.httpx.post", fake_post)
    with TestClient(main.app) as client:
        res = client.post("/process", json={"call_id": "call-01", "anthropic_api_key": VISITOR})
    assert res.status_code == 401
    assert "rejected" in res.json()["detail"].lower()
    assert VISITOR not in res.text
    assert VISITOR not in caplog.text


def test_byok_limit_is_looser_and_leaves_the_owner_budget(monkeypatch, clean_limits):
    monkeypatch.setenv("DEMO_RATE_PER_HOUR", "1")
    monkeypatch.setenv("DEMO_DAILY_CAP", "2")
    monkeypatch.setenv("BYOK_RATE_PER_HOUR", "3")
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "ENABLE_WRITES", False)
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "sekrit")
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("UPSTASH_REDIS_REST_TOKEN", raising=False)
    key = "sk-ant-api03-" + ("a" * 24)
    with TestClient(main.app) as client:
        for _ in range(3):
            res = client.post("/process", json={"call_id": "call-01", "anthropic_api_key": key})
            assert res.status_code == 200, res.text
            assert key not in res.text
        blocked = client.post("/process", json={"call_id": "call-01", "anthropic_api_key": key})
        assert blocked.status_code == 429
        assert key not in blocked.text
        assert "live runs" in blocked.json()["detail"]
        owner = client.post(
            "/process",
            json={"call_id": "call-01"},
            headers={"X-Webhook-Secret": "sekrit"},
        )
        assert owner.status_code == 200, owner.text
        second = client.post(
            "/process",
            json={"call_id": "call-02"},
            headers={"X-Webhook-Secret": "sekrit"},
        )
        # Owner hour cap is 1, so the second owner run is limited even though BYOK did not spend it.
        assert second.status_code == 429
