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

from app.core.config import Settings
from app.core.errors import DependencyUnavailable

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
        # Cap the wait so /health stays fast when MongoDB is down.
        await asyncio.wait_for(_client.admin.command("ping"), timeout=1.0)
        return True
    except (PyMongoError, TimeoutError):
        return False


async def ensure_indexes() -> None:
    """Create the indexes the app relies on. Safe to run on every startup."""
    db = get_db()
    # One lead per email (LEAD-3).
    await db.leads.create_index([("email", ASCENDING)], unique=True, name="email_unique")
    await db.leads.create_index([("created_at", DESCENDING)], name="created_at_desc")
    await db.sources.create_index([("created_at", DESCENDING)], name="created_at_desc")
