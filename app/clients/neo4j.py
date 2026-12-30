"""Neo4j connection for the knowledge graph. Optional: off while NEO4J_URI is empty.

The driver connects when first used, so the app starts, and chat works, even
when Neo4j is down, paused or deleted.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from neo4j import AsyncDriver, AsyncGraphDatabase, AsyncManagedTransaction
from neo4j.exceptions import DriverError, Neo4jError

from app.core.config import get_settings
from app.core.errors import DependencyUnavailable

_driver: AsyncDriver | None = None


def is_configured() -> bool:
    return bool(get_settings().neo4j_uri)


def _get_driver() -> AsyncDriver:
    global _driver
    if _driver is None:
        s = get_settings()
        if not s.neo4j_uri:
            raise DependencyUnavailable("The knowledge graph is not set up.", service="neo4j")
        _driver = AsyncGraphDatabase.driver(
            s.neo4j_uri,
            auth=(s.neo4j_username, s.neo4j_password.get_secret_value()),
            connection_timeout=10,
            connection_acquisition_timeout=15,
            max_transaction_retry_time=10,
            notifications_min_severity="OFF",  # hints such as "no data yet", not errors
        )
    return _driver


async def run(work: Callable[[AsyncManagedTransaction], Awaitable[Any]], *,
              write: bool = False) -> Any:
    """Run `work` in one transaction: all of its changes are saved, or none."""
    try:
        async with _get_driver().session(database=get_settings().neo4j_database or None) as session:
            return await (session.execute_write if write else session.execute_read)(work)
    except (Neo4jError, DriverError, OSError) as exc:
        raise DependencyUnavailable("The graph database is not reachable. Please retry.",
                                    service="neo4j", reason=exc.__class__.__name__) from exc


async def close() -> None:
    global _driver
    if _driver is not None:
        await _driver.close()
        _driver = None
