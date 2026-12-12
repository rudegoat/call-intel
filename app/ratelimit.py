"""Rate limits for live demo runs.

A shared demo key can otherwise burn Anthropic tokens (and, if writes are
on, HubSpot and Slack) from a loop. The owner's key, used only with the
demo access key, has two ceilings:

- DEMO_RATE_PER_HOUR (default 5) per client IP, sliding hour
- DEMO_DAILY_CAP (default 40) across all visitors, reset at UTC midnight

A visitor's own Anthropic key uses BYOK_RATE_PER_HOUR (default 20) per IP
and does not spend the daily cap, because the owner is not paying for it.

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


def byok_per_hour() -> int:
    """Ceiling when the visitor pays with their own key. The owner daily cap does not apply."""
    try:
        per_hour = int(os.getenv("BYOK_RATE_PER_HOUR", "20"))
    except ValueError:
        per_hour = 20
    return max(1, min(per_hour, 100))


class RateLimited(Exception):
    def __init__(self, retry_after: int, scope: str, *, per_hour: int | None = None,
                 daily_cap: int | None = None, tier: str = "owner"):
        self.retry_after = max(1, int(retry_after))
        self.scope = scope
        self.tier = tier
        hour, daily = limits()
        if per_hour is None:
            per_hour = byok_per_hour() if tier == "byok" else hour
        if daily_cap is None:
            daily_cap = daily
        if tier == "byok":
            message = (f"Your own key can run {per_hour} live runs an hour from this network. "
                       "Sample results stay available.")
        elif scope == "daily":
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


def _remote_counts(client_id: str, now: float, tier: str = "owner",
                   track_daily: bool = True) -> tuple[int, int] | None:
    """Increment the shared counters. None means 'use memory instead'."""
    target = _upstash()
    if target is None:
        return None
    url, token = target
    day = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")
    # Owner keys stay on the original names so an existing Upstash counter is not reset.
    prefix = "call-intel:byok" if tier == "byok" else "call-intel"
    hour_key = f"{prefix}:hour:{client_id}"
    day_key = f"{prefix}:day:{day}"
    member = f"{now:.6f}:{uuid.uuid4().hex}"
    commands = [
        ["ZREMRANGEBYSCORE", hour_key, "-inf", str(now - 3600)],
        ["ZADD", hour_key, str(now), member],
        ["ZCARD", hour_key],
        ["EXPIRE", hour_key, "7200"],
    ]
    if track_daily:
        commands.extend([
            ["INCR", day_key],
            ["EXPIRE", day_key, "172800", "NX"],
        ])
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
        day_count = int(body[4]["result"]) if track_daily else 0
        return hour_count, day_count
    except Exception:
        log.warning("Upstash rate limit unavailable; using in-memory counters")
        return None


def _memory_counts(client_id: str, now: float, tier: str = "owner",
                   track_daily: bool = True) -> tuple[int, int, int]:
    """Record one hit. Returns (hour_count, day_count, oldest_hour_hit)."""
    today = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")
    bucket = f"{tier}:{client_id}"
    with _lock:
        if today != _day_stamp[0]:
            _day_stamp[0] = today
            _daily_total[0] = 0
            _hits.clear()
        window = _hits[bucket]
        while window and now - window[0] >= WINDOW_SECONDS:
            window.popleft()
        window.append(now)
        if track_daily:
            _daily_total[0] += 1
        oldest = window[0]
        return len(window), _daily_total[0], oldest


def check(client_id: str, tier: str = "owner") -> None:
    """Raise RateLimited if this live run is over the ceiling for this tier.

    tier="owner" is the demo access key: per-IP hour cap and the shared daily cap.
    tier="byok" is a visitor key: a looser per-IP hour cap, and it does not spend
    the owner's daily budget.
    """
    if tier not in {"owner", "byok"}:
        tier = "owner"
    per_hour, daily_cap = limits()
    track_daily = True
    if tier == "byok":
        per_hour = byok_per_hour()
        track_daily = False
    now = time.time()
    remote = _remote_counts(client_id, now, tier=tier, track_daily=track_daily)
    if remote is not None:
        hour_count, day_count = remote
        if hour_count > per_hour:
            raise RateLimited(3600, "hour", per_hour=per_hour, daily_cap=daily_cap, tier=tier)
        if track_daily and day_count > daily_cap:
            raise RateLimited(_seconds_until_utc_midnight(now), "daily",
                              per_hour=per_hour, daily_cap=daily_cap, tier=tier)
        return

    hour_count, day_count, oldest = _memory_counts(client_id, now, tier, track_daily)
    if hour_count > per_hour:
        raise RateLimited(int(WINDOW_SECONDS - (now - oldest)) + 1, "hour",
                          per_hour=per_hour, daily_cap=daily_cap, tier=tier)
    if track_daily and day_count > daily_cap:
        raise RateLimited(_seconds_until_utc_midnight(now), "daily",
                          per_hour=per_hour, daily_cap=daily_cap, tier=tier)


def client_id_from(request) -> str:
    """Prefer the real client IP behind Vercel's proxy."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:80]
    host = getattr(getattr(request, "client", None), "host", "") or "unknown"
    return host[:80]
