"""Demo page polish: honest copy, key field, HTML 404s, hidden API docs."""
import importlib

import pytest
from fastapi.testclient import TestClient

from app import config
import app.main as main


@pytest.fixture
def client():
    with TestClient(main.app) as test_client:
        yield test_client


def _reload_app():
    importlib.reload(config)
    return importlib.reload(main)


def test_health_and_calls_stay_json(client):
    health = client.get("/health", headers={"Accept": "text/html"})
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    calls = client.get("/calls", headers={"Accept": "text/html"})
    assert calls.status_code == 200
    assert calls.headers["content-type"].startswith("application/json")
    assert any(c["company"] == "Fernworks" and c["stage"] == "discovery" for c in calls.json())


def test_page_states_the_demo_outcome_and_drops_the_browser_prompt(client):
    html = client.get("/").text
    assert "prompt(" not in html
    assert "Access key missing or invalid" not in html
    assert 'id="keyfield"' in html
    assert 'id="keysave"' in html
    assert "mailto:surajsantlaniwork@gmail.com" in html
    assert "gtm_demo_key" in html
    assert "Locked" in html and "Unlocked" in html
    assert "synthetic transcripts" in html
    assert "fictional" in html
    assert "Sample results" in html and "Run live" in html
    assert "Lumenfield" in html
    assert "5/8" in html and "8/8" in html
    assert "4/8" not in html
    assert "https://github.com/rudegoat/call-intel" in html
    assert "https://gtm-hub-bice.vercel.app" in html
    assert "Built by Suraj Santlani" in html
    assert "https://in.linkedin.com/in/freelancersuraj" in html
    assert 'id="walkthrough" hidden' in html
    assert "WEBHOOK_SECRET" not in html
    # Company and stage are separate text nodes, so they cannot glue together.
    assert "textContent = call.company" in html or 'el("td", null, call.company)' in html
    assert "access key field in Run live" in html
    assert 'type="url"' not in html
    assert "Please enter a URL" not in html
    assert 'id="tab-live" aria-selected="true"' in html
    assert html.index("Run live") < html.index("Sample results")
    assert 'id="try-live"' in html
    assert "Watch walkthrough" in html
    assert "Use your own keys" in html
    assert 'id="ownkey"' in html
    assert "Remember on this device" in html
    assert "platform.claude.com/keys/api-keys" in html
    assert "never stored server-side or logged" in html
    assert "Issued by Suraj" in html
    assert "safe-area-inset-left" in html
    assert "max-width: 1120px" in html
    assert "font-size: 48px" in html and "line-height: 56px" in html
    assert "font-size: 34px" in html and "line-height: 40px" in html
    assert "font-size: 28px" in html and "line-height: 36px" in html
    assert 'id="live-form"' in html
    assert 'id="run-submit"' in html
    assert 'addEventListener("submit"' in html
    assert ".small:not(.btn)" in html
    assert "a.btn:not(.ghost)" in html
    assert "background: #4F46E5" in html
    assert "outline: 2px solid #0A0A0A" in html


def test_unknown_browser_route_is_html_and_api_clients_stay_json(client):
    browser = client.get("/no-such-page", headers={"Accept": "text/html,application/xhtml+xml"})
    assert browser.status_code == 404
    assert "text/html" in browser.headers["content-type"]
    assert "This page isn't part of the demo" in browser.text
    assert "Back to Call Intelligence" in browser.text
    assert not browser.text.lstrip().startswith("{")

    api = client.get("/no-such-page", headers={"Accept": "application/json"})
    assert api.status_code == 404
    assert api.json() == {"detail": "Not Found"}

    default = client.get("/no-such-page")
    assert default.status_code == 404
    assert default.json() == {"detail": "Not Found"}


def test_api_404s_stay_json_for_browsers(client):
    missing = client.get("/transcript/no-such-call", headers={"Accept": "text/html"})
    assert missing.status_code == 404
    assert missing.json()["detail"] == "unknown call no-such-call"


def test_invalid_access_key_is_still_json_401(monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "sekrit")
    with TestClient(main.app) as client:
        res = client.post(
            "/process",
            json={"call_id": "call-01"},
            headers={"Accept": "text/html"},
        )
    assert res.status_code == 401
    assert res.json()["detail"] == "invalid access key"


def test_docs_hidden_unless_enabled(monkeypatch):
    monkeypatch.delenv("ENABLE_API_DOCS", raising=False)
    reloaded = _reload_app()
    try:
        with TestClient(reloaded.app) as client:
            for path in ("/docs", "/redoc", "/openapi.json"):
                res = client.get(path, headers={"Accept": "application/json"})
                assert res.status_code == 404, path
                assert res.json()["detail"] == "Not Found"
            browser = client.get("/docs", headers={"Accept": "text/html"})
            assert browser.status_code == 404
            assert "text/html" in browser.headers["content-type"]
    finally:
        monkeypatch.delenv("ENABLE_API_DOCS", raising=False)
        _reload_app()


def test_docs_exposed_when_flag_set(monkeypatch):
    monkeypatch.setenv("ENABLE_API_DOCS", "true")
    reloaded = _reload_app()
    try:
        with TestClient(reloaded.app) as client:
            schema = client.get("/openapi.json")
            assert schema.status_code == 200
            assert schema.json()["info"]["title"] == "call-intel"
            assert client.get("/docs").status_code == 200
            assert client.get("/redoc").status_code == 200
            # The catch-all must not swallow real routes while docs are on.
            assert client.get("/health").status_code == 200
    finally:
        monkeypatch.delenv("ENABLE_API_DOCS", raising=False)
        _reload_app()


def test_samples_need_no_key_and_match_the_fixtures(client):
    res = client.get("/samples")
    assert res.status_code == 200
    body = res.json()
    assert body["metrics"]["calls"] == 9
    assert body["metrics"]["accounts"] == 6
    assert body["metrics"]["threads"] == 3
    assert body["metrics"]["coverage_before"] == 5
    assert body["metrics"]["coverage_after"] == 8
    assert body["metrics"]["progression_company"] == "Lumenfield"
    assert "synthetic" in body["provenance"].lower()
    html = client.get("/").text
    assert "5/8 → 8/8" in html or "5/8 → 8/8" in html.replace("→", "→")
    assert "Lumenfield" in html


def test_walkthrough_video_and_poster_are_served(client):
    video = client.get("/walkthrough.mp4")
    assert video.status_code == 200
    assert video.headers["content-type"].startswith("video/mp4")
    assert len(video.content) > 1000
    poster = client.get("/walkthrough.jpg")
    assert poster.status_code == 200
    assert poster.headers["content-type"].startswith("image/jpeg")
    assert poster.content[:3] == b"\xff\xd8\xff"
    page = client.get("/", headers={"Accept": "text/html"})
    assert 'poster="/walkthrough.jpg"' in page.text
    assert 'preload="metadata"' in page.text
    assert "playsinline" in page.text
    assert "controls" in page.text


def test_live_run_does_not_write_and_rate_limits(monkeypatch):
    monkeypatch.setenv("DEMO_RATE_PER_HOUR", "1")
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("UPSTASH_REDIS_REST_TOKEN", raising=False)
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "ENABLE_WRITES", False)
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "sekrit")
    from app import ratelimit
    ratelimit._hits.clear()
    ratelimit._daily_total[0] = 0
    ratelimit._day_stamp[0] = ""

    def boom(*_args, **_kwargs):
        raise AssertionError("external write")

    monkeypatch.setattr("app.runner.get_deals_client", boom)
    monkeypatch.setattr("app.runner.send_digest", boom)
    headers = {"X-Webhook-Secret": "sekrit"}
    with TestClient(main.app) as client:
        first = client.post("/process", json={"call_id": "call-01", "writeback": True}, headers=headers)
        assert first.status_code == 200, first.text
        body = first.json()
        assert body["wrote"] is False
        assert body["deal_id"] == ""
        assert body["would_write"].startswith("Would write:")
        assert "HubSpot" in body["would_write"]
        assert "Traceback" not in first.text
        second = client.post("/process", json={"call_id": "call-01"}, headers=headers)
        assert second.status_code == 429
        assert "live runs" in second.json()["detail"].lower()
        assert second.headers["retry-after"]
        assert "Traceback" not in second.text
