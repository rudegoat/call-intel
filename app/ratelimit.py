"""Rate limits for live demo runs.

A shared demo key can otherwise burn Anthropic tokens (and, if writes are
on, HubSpot and Slack) from a loop. Two ceilings apply to every live run:

- DEMO_RATE_PER_HOUR (default 5) per client IP, sliding hour
- DEMO_DAILY_CAP (default 40) across all visitors, reset at UTC midnight

When UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN are set, counters
live in Upstash Redis so serverless instances share them. Otherwise this
process keeps its own counters. On Vercel that memory is per instance, so
without Upstash the real ceiling is (limit x live instances). That still
stops a stuck script. It is not a multi-tenant control plane.

If Upstash is configured but the request fails, the limiter falls back to
the in-memory counters and logs a warning.
"""
import logging
import os
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from threading import Lock

import httpx

log = logging.getLogger(__name__)

_hits: dict[str, deque] = defaultdict(deque)
_daily_total = [0]
_day_stamp = [""]
_lock = Lock()
WINDOW_SECONDS = 3600


def limits() -> tuple[int, int]:
    try:
        per_hour = int(os.getenv("DEMO_RATE_PER_HOUR", "5"))
    except ValueError:
        per_hour = 5
    try:
        daily = int(os.getenv("DEMO_DAILY_CAP", "40"))
    except ValueError:
        daily = 40
    return max(1, per_hour), max(1, daily)


class RateLimited(Exception):
    def __init__(self, retry_after: int, scope: str):
        self.retry_after = max(1, int(retry_after))
        self.scope = scope
        per_hour, daily_cap = limits()
        if scope == "daily":
            message = (f"This demo has used its {daily_cap} live runs for today. "
                       "Sample results stay available with no key.")
        else:
            message = (f"This demo allows {per_hour} live runs per hour from your network. "
                       "Sample results stay available with no key.")
        super().__init__(message)


def _seconds_until_utc_midnight(now: float) -> int:
    current = datetime.fromtimestamp(now, timezone.utc)
    tomorrow = (current + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((tomorrow - current).total_seconds()))


def _upstash() -> tuple[str, str] | None:
    url = os.getenv("UPSTASH_REDIS_REST_URL", "").strip().rstrip("/")
    token = os.getenv("UPSTASH_REDIS_REST_TOKEN", "").strip()
    if url and token:
        return url, token
    return None


def _remote_counts(client_id: str, now: float) -> tuple[int, int] | None:
    """Increment the shared counters. None means 'use memory instead'."""
    target = _upstash()
    if target is None:
        return None
    url, token = target
    day = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")
    hour_key = f"call-intel:hour:{client_id}"
    day_key = f"call-intel:day:{day}"
    member = f"{now:.6f}:{uuid.uuid4().hex}"
    commands = [
        ["ZREMRANGEBYSCORE", hour_key, "-inf", str(now - 3600)],
        ["ZADD", hour_key, str(now), member],
        ["ZCARD", hour_key],
        ["EXPIRE", hour_key, "7200"],
        ["INCR", day_key],
        ["EXPIRE", day_key, "172800", "NX"],
    ]
    try:
        resp = httpx.post(
            f"{url}/pipeline",
            headers={"Authorization": f"Bearer {token}"},
            json=commands,
            timeout=4.0,
        )
        resp.raise_for_status()
        body = resp.json()
        hour_count = int(body[2]["result"])
        day_count = int(body[4]["result"])
        return hour_count, day_count
    except Exception:
        log.warning("Upstash rate limit unavailable; using in-memory counters")
        return None


def _memory_counts(client_id: str, now: float) -> tuple[int, int, int]:
    """Record one hit. Returns (hour_count, day_count, oldest_hour_hit)."""
    today = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")
    with _lock:
        if today != _day_stamp[0]:
            _day_stamp[0] = today
            _daily_total[0] = 0
            _hits.clear()
        window = _hits[client_id]
        while window and now - window[0] >= WINDOW_SECONDS:
            window.popleft()
        window.append(now)
        _daily_total[0] += 1
        oldest = window[0]
        return len(window), _daily_total[0], oldest


def check(client_id: str) -> None:
    """Raise RateLimited if this live run is over either ceiling."""
    per_hour, daily_cap = limits()
    now = time.time()
    remote = _remote_counts(client_id, now)
    if remote is not None:
        hour_count, day_count = remote
        if hour_count > per_hour:
            raise RateLimited(3600, "hour")
        if day_count > daily_cap:
            raise RateLimited(_seconds_until_utc_midnight(now), "daily")
        return

    hour_count, day_count, oldest = _memory_counts(client_id, now)
    if hour_count > per_hour:
        raise RateLimited(int(WINDOW_SECONDS - (now - oldest)) + 1, "hour")
    if day_count > daily_cap:
        raise RateLimited(_seconds_until_utc_midnight(now), "daily")


def client_id_from(request) -> str:
    """Prefer the real client IP behind Vercel's proxy."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:80]
    host = getattr(getattr(request, "client", None), "host", "") or "unknown"
    return host[:80]
