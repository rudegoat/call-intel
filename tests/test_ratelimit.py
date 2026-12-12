import httpx
import pytest

from app import ratelimit
from app.ratelimit import RateLimited, check, client_id_from


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("UPSTASH_REDIS_REST_TOKEN", raising=False)
    ratelimit._hits.clear()
    ratelimit._daily_total[0] = 0
    ratelimit._day_stamp[0] = ""
    yield
    ratelimit._hits.clear()
    ratelimit._daily_total[0] = 0
    ratelimit._day_stamp[0] = ""


def test_hour_limit_trips_then_reports_retry_after(monkeypatch):
    monkeypatch.setenv("DEMO_RATE_PER_HOUR", "3")
    for _ in range(3):
        check("1.2.3.4")
    with pytest.raises(RateLimited) as exc:
        check("1.2.3.4")
    assert exc.value.scope == "hour"
    assert exc.value.retry_after > 0
    assert "live runs" in str(exc.value)


def test_limits_are_per_client_for_the_hour(monkeypatch):
    monkeypatch.setenv("DEMO_RATE_PER_HOUR", "2")
    check("1.1.1.1")
    check("1.1.1.1")
    check("2.2.2.2")
    with pytest.raises(RateLimited):
        check("1.1.1.1")


def test_window_slides(monkeypatch):
    monkeypatch.setenv("DEMO_RATE_PER_HOUR", "2")
    monkeypatch.setattr(ratelimit, "WINDOW_SECONDS", 0)
    for _ in range(5):
        check("1.2.3.4")


def test_daily_cap_is_shared_across_visitors(monkeypatch):
    monkeypatch.setenv("DEMO_RATE_PER_HOUR", "100")
    monkeypatch.setenv("DEMO_DAILY_CAP", "4")
    check("1.1.1.1")
    check("2.2.2.2")
    check("3.3.3.3")
    check("4.4.4.4")
    with pytest.raises(RateLimited) as exc:
        check("5.5.5.5")
    assert exc.value.scope == "daily"


def test_client_id_prefers_forwarded_header():
    class Req:
        headers = {"x-forwarded-for": "203.0.113.9, 70.41.3.18"}
        client = type("C", (), {"host": "10.0.0.1"})()

    assert client_id_from(Req()) == "203.0.113.9"

    class Direct:
        headers: dict = {}
        client = type("C", (), {"host": "10.0.0.1"})()

    assert client_id_from(Direct()) == "10.0.0.1"


def test_upstash_counters_are_used_when_configured(monkeypatch):
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://example.upstash.io")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "token")
    seen = {}

    class Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return [
                {"result": 0}, {"result": 1}, {"result": 1},
                {"result": 1}, {"result": 1}, {"result": 1},
            ]

    def fake_post(url, headers=None, json=None, timeout=None):
        seen["url"] = url
        seen["auth"] = headers["Authorization"]
        seen["commands"] = json
        return Resp()

    monkeypatch.setattr(ratelimit.httpx, "post", fake_post)
    check("203.0.113.9")
    assert seen["url"] == "https://example.upstash.io/pipeline"
    assert seen["auth"] == "Bearer token"
    assert seen["commands"][2][0] == "ZCARD"
    assert seen["commands"][4][0] == "INCR"


def test_upstash_daily_cap_returns_429_scope(monkeypatch):
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://example.upstash.io")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "token")
    monkeypatch.setenv("DEMO_DAILY_CAP", "40")

    class Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return [
                {"result": 0}, {"result": 1}, {"result": 1},
                {"result": 1}, {"result": 41}, {"result": 1},
            ]

    monkeypatch.setattr(ratelimit.httpx, "post", lambda *a, **k: Resp())
    with pytest.raises(RateLimited) as exc:
        check("203.0.113.9")
    assert exc.value.scope == "daily"


def test_byok_hour_is_separate_from_the_owner_cap(monkeypatch):
    monkeypatch.setenv("DEMO_RATE_PER_HOUR", "1")
    monkeypatch.setenv("BYOK_RATE_PER_HOUR", "3")
    check("1.2.3.4", tier="owner")
    with pytest.raises(RateLimited) as owner_limited:
        check("1.2.3.4", tier="owner")
    assert owner_limited.value.tier == "owner"
    for _ in range(3):
        check("1.2.3.4", tier="byok")
    with pytest.raises(RateLimited) as byok_limited:
        check("1.2.3.4", tier="byok")
    assert byok_limited.value.tier == "byok"
    assert byok_limited.value.scope == "hour"
    assert "3" in str(byok_limited.value)


def test_byok_does_not_spend_the_shared_daily_cap(monkeypatch):
    monkeypatch.setenv("DEMO_DAILY_CAP", "2")
    monkeypatch.setenv("DEMO_RATE_PER_HOUR", "10")
    monkeypatch.setenv("BYOK_RATE_PER_HOUR", "20")
    for _ in range(5):
        check("1.1.1.1", tier="byok")
    check("9.9.9.9", tier="owner")
    check("8.8.8.8", tier="owner")
    with pytest.raises(RateLimited) as exc:
        check("7.7.7.7", tier="owner")
    assert exc.value.scope == "daily"


def test_byok_upstash_skips_the_daily_counter(monkeypatch):
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://example.upstash.io")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "token")
    seen = {}

    class Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return [{"result": 0}, {"result": 1}, {"result": 1}, {"result": 1}]

    def fake_post(url, headers=None, json=None, timeout=None):
        seen["commands"] = json
        return Resp()

    monkeypatch.setattr(ratelimit.httpx, "post", fake_post)
    check("203.0.113.9", tier="byok")
    assert seen["commands"][1][1].startswith("call-intel:byok:hour:")
    assert all(command[0] != "INCR" for command in seen["commands"])


def test_upstash_failure_falls_back_to_memory(monkeypatch):
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://example.upstash.io")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "token")
    monkeypatch.setenv("DEMO_RATE_PER_HOUR", "1")

    def boom(*_args, **_kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(ratelimit.httpx, "post", boom)
    check("9.9.9.9")
    with pytest.raises(RateLimited) as exc:
        check("9.9.9.9")
    assert exc.value.scope == "hour"
