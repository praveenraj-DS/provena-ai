"""Leads in MongoDB (collection: leads, unique per owner and email).

`owner`: see source_repo.py.
"""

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

    async def upsert(self, owner: str | None, *, email: str, name: str, phone: str | None,
                     interest: str | None, score: int) -> None:
        """Create the lead, or update this owner's one with this email.

        One atomic update: given fields overwrite, missing ones are kept,
        the score only goes up ($max), created_at is set only on insert.
        """
        now = datetime.now(timezone.utc)
        which = {"owner": owner, "email": email}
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
            await self._col.update_one(which, update, upsert=True)
        except DuplicateKeyError:
            # Two first submissions raced: the other one inserted. Update it.
            await self._col.update_one(which, update)

    async def get_by_email(self, owner: str | None, email: str) -> Lead | None:
        doc = await self._col.find_one({"owner": owner, "email": email})
        return _from_doc(doc) if doc else None

    async def list(self, owner: str | None, min_score: int = 0) -> list[Lead]:
        cursor = self._col.find({"owner": owner, "score": {"$gte": min_score}}).sort(
            "created_at", DESCENDING)
        return [_from_doc(d) async for d in cursor]
