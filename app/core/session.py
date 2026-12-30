"""Console sign-in with Google.

1. The console shows Google's button; after sign-in Google gives the browser a
   short-lived ID token, which it posts to /api/v1/auth/google.
2. `verify_google_token` checks that Google signed it, for this app.
3. If the email is in ADMIN_EMAILS, the browser gets our own session cookie:
   a signed note saying who it is, readable only by the server.
4. `session_user` checks that cookie on every admin request, and the email
   against ADMIN_EMAILS again, so removing an email ends its access.

Off (GOOGLE_CLIENT_ID empty) unless configured; the admin key always works.
"""

import secrets
import time
from functools import lru_cache

import jwt
from fastapi import Request, Response
from pydantic import BaseModel

from app.core.config import Settings
from app.core.errors import DependencyUnavailable, NoAccess, Unauthorized

GOOGLE_KEYS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ["accounts.google.com", "https://accounts.google.com"]
COOKIE = "provena_session"
COOKIE_PATH = "/api"
SESSION_SECONDS = 12 * 3600
SESSION_AUDIENCE = "provena-console"

# Used when SESSION_SECRET is not set: everyone is signed out on a restart.
_TEMPORARY_SECRET = secrets.token_urlsafe(32)


class SessionUser(BaseModel):
    email: str
    name: str


@lru_cache
def google_keys() -> jwt.PyJWKClient:
    """Google's public keys, fetched when first needed and then cached."""
    return jwt.PyJWKClient(GOOGLE_KEYS_URL, timeout=10)


def verify_google_token(token: str, settings: Settings) -> SessionUser:
    """The approved person a Google ID token belongs to.

    Unauthorized: not a valid token for this app. NoAccess: a real Google
    account that is not approved. Blocking (may fetch keys): call from a
    normal `def` route.
    """
    try:
        key = google_keys().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token, key.key, algorithms=["RS256"], audience=settings.google_client_id,
            issuer=GOOGLE_ISSUERS, leeway=60,
            options={"require": ["exp", "iat", "aud", "iss", "sub"]})
    except jwt.PyJWKClientConnectionError as exc:
        raise DependencyUnavailable("Could not reach Google to check the sign-in. Please retry.",
                                    service="google") from exc
    except jwt.PyJWTError as exc:
        raise Unauthorized("Google sign-in could not be verified. Please try again.") from exc

    email = str(claims.get("email") or "").lower()
    # Google vouches for who owns an address only for Gmail and Workspace
    # ("hd") accounts; any other address may have changed hands since.
    vouched = claims.get("email_verified") is True and (
        email.endswith("@gmail.com") or bool(claims.get("hd")))
    if not vouched or email not in settings.admin_emails:
        raise NoAccess(email=email)
    return SessionUser(email=email, name=str(claims.get("name") or email))


def _secret(settings: Settings) -> str:
    value = settings.session_secret.get_secret_value()
    return value or _TEMPORARY_SECRET


def start_session(response: Response, user: SessionUser, settings: Settings) -> None:
    now = int(time.time())
    token = jwt.encode(
        {"aud": SESSION_AUDIENCE, "sub": user.email, "name": user.name,
         "iat": now, "exp": now + SESSION_SECONDS},
        _secret(settings), algorithm="HS256")
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, path=COOKIE_PATH,
        httponly=True,        # page scripts cannot read it
        samesite="strict",    # other websites cannot make requests with it
        secure=settings.app_env == "production")


def end_session(response: Response) -> None:
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict")


def session_user(request: Request, settings: Settings) -> SessionUser | None:
    """Who is signed in with Google on this request, if anyone."""
    token = request.cookies.get(COOKIE)
    if not token or not settings.google_client_id:
        return None
    try:
        claims = jwt.decode(token, _secret(settings), algorithms=["HS256"],
                            audience=SESSION_AUDIENCE, options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        return None
    if claims["sub"] not in settings.admin_emails:
        return None
    return SessionUser(email=claims["sub"], name=str(claims.get("name") or claims["sub"]))
