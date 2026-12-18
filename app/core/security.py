"""Admin-key check for routes only the business owner may call.

Routes add it as a dependency (see app/api/deps.py):

    @router.get("/sources", dependencies=[AdminKey])
"""

import hmac

from fastapi import Depends, Header

from app.core.config import Settings, get_settings
from app.core.errors import Unauthorized


def require_admin(
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    settings: Settings = Depends(get_settings),
) -> None:
    """Raise Unauthorized unless the X-Admin-Key header matches ADMIN_API_KEY."""
    expected = settings.admin_api_key.get_secret_value()
    # compare_digest takes the same time whatever the input, so the key
    # cannot be guessed character by character from response times.
    if not x_admin_key or not hmac.compare_digest(x_admin_key.encode(), expected.encode()):
        raise Unauthorized()
