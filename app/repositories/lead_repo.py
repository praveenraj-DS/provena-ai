"""Leads in MongoDB (collection: leads, unique index on email)."""

import uuid
from datetime import datetime, timezone

from pymongo import DESCENDING
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.schemas.leads import Lead


def _from_doc(doc: dict) -> Lead:
    doc = dict(doc)
    doc["id"] = doc.pop("_id")
    return Lead(**doc)


class LeadRepository:
    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db.leads

    async def upsert(self, *, email: str, name: str, phone: str | None,
                     interest: str | None, score: int) -> None:
        """Create the lead, or update the one with this email.

        One atomic update: given fields overwrite, missing ones are kept,
        the score only goes up ($max), created_at is set only on insert.
        """
        now = datetime.now(timezone.utc)
        fields = {"name": name, "updated_at": now}
        if phone:
            fields["phone"] = phone
        if interest:
            fields["interest"] = interest
        update = {
            "$set": fields,
            "$max": {"score": score},
            "$setOnInsert": {"_id": uuid.uuid4().hex, "created_at": now},
        }
        try:
            await self._col.update_one({"email": email}, update, upsert=True)
        except DuplicateKeyError:
            # Two first submissions raced: the other one inserted. Update it.
            await self._col.update_one({"email": email}, update)

    async def get_by_email(self, email: str) -> Lead | None:
        doc = await self._col.find_one({"email": email})
        return _from_doc(doc) if doc else None

    async def list(self, min_score: int = 0) -> list[Lead]:
        cursor = self._col.find({"score": {"$gte": min_score}}).sort("created_at", DESCENDING)
        return [_from_doc(d) async for d in cursor]
