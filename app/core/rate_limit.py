"""In-memory rate limits (one process, one machine: fine for the MVP).

- Public routes (none for now: chat and leads need a sign-in; the website
  chat will bring them back): RATE_LIMIT_PER_MINUTE requests a
  minute per client IP, shared across those routes. Requests from the console
  (a Google session or the valid admin key) are not counted.
- Wrong admin keys: ADMIN_FAILS_PER_MINUTE per IP, then every admin request
  from that IP gets 429 for the rest of the minute, so the key cannot be
  guessed by brute force.

Limiters live on app.state, so each app (and each test) starts fresh. Running
several server processes would need a shared store such as Redis.
"""

import hmac
import ipaddress
import math
import time
from collections import deque

from fastapi import Request

from app.core.config import Settings, get_settings
from app.core.errors import RateLimited
from app.core.session import session_user

WINDOW_SECONDS = 60.0
MAX_KEYS = 10_000  # above this, forget clients whose window has passed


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
        if len(self._events) >= MAX_KEYS:
            for known in list(self._events):
                self._recent(known)  # drops the key when nothing recent is left
        self._events.setdefault(key, deque()).append(self.clock())

    def hit(self, key: str) -> int:
        """Count one event; return 0 if allowed, else seconds to wait."""
        wait = self.retry_after(key)
        if not wait:
            self.record(key)
        return wait


def _bucket(ip: str) -> str:
    """The key to count an address under. One IPv6 customer gets a whole /64
    network, so counting single IPv6 addresses would let them dodge limits."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if addr.version == 4:
        return ip
    if addr.ipv4_mapped:
        return str(addr.ipv4_mapped)
    return str(ipaddress.ip_network((int(addr), 64), strict=False))


def client_ip(request: Request, settings: Settings) -> str:
    if settings.trust_proxy:
        # Only a header the proxy itself overwrites; see Settings.client_ip_header.
        real = request.headers.get(settings.client_ip_header, "").strip()
        if real:
            return _bucket(real)
    return _bucket(request.client.host) if request.client else "unknown"


def install(app, settings: Settings) -> None:
    app.state.public_limiter = SlidingWindow(settings.rate_limit_per_minute)
    app.state.admin_fail_limiter = SlidingWindow(settings.admin_fails_per_minute)


def has_admin_key(request: Request, settings: Settings) -> bool:
    given = request.headers.get("x-admin-key")
    expected = settings.admin_api_key.get_secret_value()
    # compare_digest takes the same time whatever the input, so the key
    # cannot be guessed character by character from response times.
    return bool(given) and hmac.compare_digest(given.encode(), expected.encode())


def limit_public(request: Request) -> None:
    """Dependency for public routes."""
    settings = get_settings()
    if session_user(request, settings):
        return
    ip = client_ip(request, settings)
    if request.headers.get("x-admin-key"):
        # Wrong keys count here too, and a locked-out client is treated as any
        # visitor even with the right key. Otherwise this route would tell a
        # guesser which key is right, past the admin lockout.
        fails = request.app.state.admin_fail_limiter
        if not fails.retry_after(ip):
            if has_admin_key(request, settings):
                return
            fails.record(ip)
    wait = request.app.state.public_limiter.hit(ip)
    if wait:
        raise RateLimited(retry_after=wait)
