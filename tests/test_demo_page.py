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
    assert "live demo instance on synthetic transcripts and demo data" in html
    assert "9 calls across 6 accounts" in html
    assert "8/8" in html
    assert "4/8" in html and "7/8" in html
    # Company and stage are real text, not only a flex gap. Fernworks' title
    # is "Fernworks intro", so "Fernworks discovery" exists only with this space.
    assert "esc(c.company)+'</span> '+" in html
    assert "esc(c.stage)+'</span> '+" in html
    assert "access key field at the top" in html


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
