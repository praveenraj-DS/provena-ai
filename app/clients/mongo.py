"""MongoDB connection shared by the whole app.

pymongo's async client connects lazily: creating it does no network I/O, so
the app starts even when MongoDB is down. Code that needs the database then
gets DependencyUnavailable (HTTP 503) instead of a crash.
"""

import asyncio
import logging

from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.config import Settings, get_settings
from app.core.errors import DependencyUnavailable
from app.repositories.answer_repo import KEEP_DAYS

log = logging.getLogger(__name__)

_client: AsyncMongoClient | None = None
_db_name: str | None = None


def connect(settings: Settings) -> None:
    """Create the client. Called once at app startup."""
    global _client, _db_name
    _client = AsyncMongoClient(
        settings.mongo_uri,
        serverSelectionTimeoutMS=3000,  # fail fast when MongoDB is down
        tz_aware=True,                  # datetimes come back timezone-aware
    )
    _db_name = settings.mongo_db


async def close() -> None:
    """Close the client. Called once at app shutdown."""
    global _client
    if _client is not None:
        await _client.close()
        _client = None


def get_db() -> AsyncDatabase:
    """The app's database. Raises DependencyUnavailable before connect()."""
    if _client is None or _db_name is None:
        raise DependencyUnavailable("Database is not connected.", service="mongodb")
    return _client[_db_name]


async def ping() -> bool:
    """True when MongoDB answers; used by /health."""
    if _client is None:
        return False
    try:
        # Cap the wait so /health answers within Render's 5 s limit when MongoDB
        # is down. Opening a new connection to a far-away database takes over
        # 1 s, so a shorter cap reports "down" when it is not.
        await asyncio.wait_for(_client.admin.command("ping"), timeout=3.0)
        return True
    except (PyMongoError, TimeoutError):
        return False


async def ensure_indexes() -> None:
    """Create the indexes the app relies on. Safe to run on every startup."""
    db = get_db()
    # One lead per email (LEAD-3), for each person signed in.
    await db.leads.create_index([("owner", ASCENDING), ("email", ASCENDING)], unique=True,
                                name="owner_email_unique")
    # The index from before that would stop two people having the same lead.
    # Only the deployed app drops it: a local run may share its database, and
    # must not change it before the new version is live.
    if get_settings().app_env == "production" and "email_unique" in await db.leads.index_information():
        await db.leads.drop_index("email_unique")
    await db.leads.create_index([("created_at", DESCENDING)], name="created_at_desc")
    await db.chats.create_index([("owner", ASCENDING), ("updated_at", DESCENDING)],
                                name="owner_updated_at")
    await db.missing_questions.create_index([("owner", ASCENDING), ("times", DESCENDING)],
                                            name="owner_times")
    await db.missing_questions.create_index([("last_asked", ASCENDING)], name="expire",
                                            expireAfterSeconds=KEEP_DAYS * 24 * 3600)
    await db.quick_answers.create_index([("owner", ASCENDING), ("updated_at", DESCENDING)],
                                        name="owner_updated_at")
    await db.sources.create_index([("created_at", DESCENDING)], name="created_at_desc")
