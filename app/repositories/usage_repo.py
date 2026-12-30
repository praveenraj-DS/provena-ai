"""AI requests spent on automatic graphs, one record a day (collection: usage).

In the database, not in memory: the free server restarts often, and local and
live runs share the same AI allowance.
"""

from datetime import datetime, timezone

from pymongo.asynchronous.database import AsyncDatabase


def _today() -> str:
    return f"graph:{datetime.now(timezone.utc):%Y-%m-%d}"


class UsageRepository:
    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db.usage

    async def used(self) -> int:
        return (await self._col.find_one({"_id": _today()}) or {}).get("used", 0)

    async def take(self, amount: int, limit: int) -> bool:
        """Reserve `amount` of today's `limit`; False when it does not fit."""
        day = _today()
        await self._col.update_one({"_id": day}, {"$setOnInsert": {"used": 0}}, upsert=True)
        res = await self._col.update_one({"_id": day, "used": {"$lte": limit - amount}},
                                         {"$inc": {"used": amount}})
        return res.matched_count > 0
