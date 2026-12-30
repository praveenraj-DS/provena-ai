"""Console sign-in with Google. See app/core/session.py for how it works."""

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, Field

from app.clients import neo4j
from app.core.config import get_settings
from app.core.errors import NotFound, RateLimited, Unauthorized
from app.core.rate_limit import client_ip
from app.core.session import (SessionUser, end_session, session_user, start_session,
                              verify_google_token)

router = APIRouter(prefix="/auth", tags=["auth"])


class SessionInfo(BaseModel):
    google_client_id: str | None  # None: Google sign-in is not set up
    user: SessionUser | None
    graph: bool  # False: Neo4j is not set up, so the console hides the Graph screen


class GoogleSignIn(BaseModel):
    credential: str = Field(min_length=1, max_length=8000)


@router.get("/session")
async def get_session(request: Request) -> SessionInfo:
    """What the console needs to choose its first screen. Public."""
    settings = get_settings()
    return SessionInfo(google_client_id=settings.google_client_id or None,
                       user=session_user(request, settings), graph=neo4j.is_configured())


# Not async: checking the token may wait for Google, so it runs in a thread.
@router.post("/google")
def sign_in(body: GoogleSignIn, request: Request, response: Response) -> SessionUser:
    settings = get_settings()
    if not settings.google_client_id:
        raise NotFound("Google sign-in is not set up.")
    fails = request.app.state.admin_fail_limiter
    ip = client_ip(request, settings)
    wait = fails.retry_after(ip)
    if wait:
        raise RateLimited("Too many failed sign-ins. Please wait a minute.", retry_after=wait)
    try:
        user = verify_google_token(body.credential, settings)
    except Unauthorized:
        fails.record(ip)
        raise
    start_session(response, user, settings)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def sign_out(response: Response) -> None:
    end_session(response)
