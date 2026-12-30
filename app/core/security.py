"""Access check for routes only the business may call: a Google session
(app/core/session.py) or the admin key.

Routes add it as a dependency (see app/api/deps.py):

    @router.get("/sources", dependencies=[AdminKey])
"""

from fastapi import Depends, Header, Request

from app.core.config import Settings, get_settings
from app.core.errors import RateLimited, Unauthorized
from app.core.rate_limit import client_ip, has_admin_key
from app.core.session import session_user


def require_admin(
    request: Request,
    _key: str | None = Header(default=None, alias="X-Admin-Key"),  # for the API docs
    settings: Settings = Depends(get_settings),
) -> None:
    """Raise Unauthorized unless signed in with Google or the X-Admin-Key
    header matches ADMIN_API_KEY.

    After ADMIN_FAILS_PER_MINUTE wrong keys from one IP, that IP gets 429 on
    admin routes (even with the right key) until the minute has passed.
    """
    if session_user(request, settings):
        return
    fails = request.app.state.admin_fail_limiter
    ip = client_ip(request, settings)
    wait = fails.retry_after(ip)
    if wait:
        raise RateLimited("Too many wrong admin keys. Please wait a minute.", retry_after=wait)
    if not has_admin_key(request, settings):
        # No key at all (an expired session) is not a guess.
        if request.headers.get("x-admin-key"):
            fails.record(ip)
        raise Unauthorized()
