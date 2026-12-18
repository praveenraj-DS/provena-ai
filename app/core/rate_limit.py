"""In-memory rate limits (one process, one machine: fine for the MVP).

- Public routes (POST /chat, POST /leads): RATE_LIMIT_PER_MINUTE requests a
  minute per client IP, shared across both routes. Requests carrying the
  valid admin key (the owner testing from the console) are not counted.
- Wrong admin keys: ADMIN_FAILS_PER_MINUTE per IP, then every admin request
  from that IP gets 429 for the rest of the minute, so the key cannot be
  guessed by brute force.

Limiters live on app.state, so each app (and each test) starts fresh. Running
several server processes would need a shared store such as Redis.
"""

import hmac
import math
import time
from collections import deque

from fastapi import Request

from app.core.config import Settings, get_settings
from app.core.errors import RateLimited

WINDOW_SECONDS = 60.0


class SlidingWindow:
    """At most `limit` events per key in any rolling `window` seconds."""

    def __init__(self, limit: int, window: float = WINDOW_SECONDS, clock=time.monotonic) -> None:
        self.limit = limit
        self.window = window
        self.clock = clock
        self._events: dict[str, deque[float]] = {}

    def _recent(self, key: str) -> deque[float]:
        now = self.clock()
        q = self._events.get(key)
        if q is None:
            return deque()
        while q and now - q[0] >= self.window:
            q.popleft()
        if not q:
            del self._events[key]
        return q

    def retry_after(self, key: str) -> int:
        """Seconds until `key` may act again (0 means it may act now)."""
        q = self._recent(key)
        if len(q) < self.limit:
            return 0
        return max(1, math.ceil(self.window - (self.clock() - q[0])))

    def record(self, key: str) -> None:
        self._recent(key)
        self._events.setdefault(key, deque()).append(self.clock())

    def hit(self, key: str) -> int:
        """Count one event; return 0 if allowed, else seconds to wait."""
        wait = self.retry_after(key)
        if not wait:
            self.record(key)
        return wait


def client_ip(request: Request, settings: Settings) -> str:
    if settings.trust_proxy:
        # Only a header the proxy itself overwrites; see Settings.client_ip_header.
        real = request.headers.get(settings.client_ip_header, "").strip()
        if real:
            return real
    return request.client.host if request.client else "unknown"


def install(app, settings: Settings) -> None:
    app.state.public_limiter = SlidingWindow(settings.rate_limit_per_minute)
    app.state.admin_fail_limiter = SlidingWindow(settings.admin_fails_per_minute)


def has_admin_key(request: Request, settings: Settings) -> bool:
    given = request.headers.get("x-admin-key")
    expected = settings.admin_api_key.get_secret_value()
    return bool(given) and hmac.compare_digest(given.encode(), expected.encode())


def limit_public(request: Request) -> None:
    """Dependency for public routes."""
    settings = get_settings()
    if has_admin_key(request, settings):
        return
    wait = request.app.state.public_limiter.hit(client_ip(request, settings))
    if wait:
        raise RateLimited(retry_after=wait)
