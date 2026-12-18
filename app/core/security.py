"""Admin-key check for routes only the business owner may call.

Routes add it as a dependency (see app/api/deps.py):

    @router.get("/sources", dependencies=[AdminKey])
"""

import hmac

from fastapi import Depends, Header, Request

from app.core.config import Settings, get_settings
from app.core.errors import RateLimited, Unauthorized
from app.core.rate_limit import client_ip


def require_admin(
    request: Request,
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    settings: Settings = Depends(get_settings),
) -> None:
    """Raise Unauthorized unless the X-Admin-Key header matches ADMIN_API_KEY.

    After ADMIN_FAILS_PER_MINUTE wrong keys from one IP, that IP gets 429 on
    admin routes (even with the right key) until the minute has passed.
    """
    fails = request.app.state.admin_fail_limiter
    ip = client_ip(request, settings)
    wait = fails.retry_after(ip)
    if wait:
        raise RateLimited("Too many wrong admin keys. Please wait a minute.", retry_after=wait)
    expected = settings.admin_api_key.get_secret_value()
    # compare_digest takes the same time whatever the input, so the key
    # cannot be guessed character by character from response times.
    if not x_admin_key or not hmac.compare_digest(x_admin_key.encode(), expected.encode()):
        fails.record(ip)
        raise Unauthorized()
