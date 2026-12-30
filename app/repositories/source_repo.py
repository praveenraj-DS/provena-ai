"""Source records in MongoDB (collection: sources). The only code that touches it.

`owner` is an email, or None for the main account. {"owner": None} also matches
records without the field, saved before each person had their own.
"""

from datetime import datetime, timezone

from pymongo import DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.schemas.sources import Source, SourceStatus


def _to_doc(source: Source) -> dict:
    doc = source.model_dump()
    doc["_id"] = doc.pop("id")
    return doc


def _from_doc(doc: dict) -> Source:
    doc = dict(doc)
    doc["id"] = doc.pop("_id")
    return Source(**doc)


class SourceRepository:
    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db.sources

    async def insert(self, source: Source) -> None:
        await self._col.insert_one(_to_doc(source))

    async def insert_many(self, sources: list[Source]) -> None:
        await self._col.insert_many([_to_doc(s) for s in sources])

    async def get(self, source_id: str) -> Source | None:
        doc = await self._col.find_one({"_id": source_id})
        return _from_doc(doc) if doc else None

    async def find_by_name(self, owner: str | None, doc_name: str) -> list[Source]:
        cursor = self._col.find({"owner": owner, "doc_name": doc_name})
        return [_from_doc(d) async for d in cursor]

    async def failed(self, owner: str | None, doc_names: list[str]) -> list[Source]:
        cursor = self._col.find({"owner": owner, "status": "failed", "doc_name": {"$in": doc_names}})
        return [_from_doc(d) async for d in cursor]

    async def ids(self, owner: str | None) -> list[str]:
        """This person's documents that can be searched."""
        cursor = self._col.find({"owner": owner, "status": "ready"}, {"_id": 1})
        return [d["_id"] async for d in cursor]

    async def everyones_ids(self) -> list[str]:
        """For clean-up only: never show these to anyone."""
        return [d["_id"] async for d in self._col.find({}, {"_id": 1})]

    async def list(self, owner: str | None) -> list[Source]:
        cursor = self._col.find({"owner": owner}).sort("created_at", DESCENDING)
        return [_from_doc(d) async for d in cursor]

    async def set_status(
        self,
        source_id: str,
        status: SourceStatus,
        *,
        chunk_count: int = 0,
        error: str | None = None,
        notice: str | None = None,
    ) -> bool:
        """False when the source no longer exists (deleted meanwhile)."""
        res = await self._col.update_one(
            {"_id": source_id},
            {"$set": {
                "status": status,
                "chunk_count": chunk_count,
                "error": error,
                "notice": notice,
                "updated_at": datetime.now(timezone.utc),
            }},
        )
        return res.matched_count > 0

    async def fail_interrupted(self) -> int:
        """Mark sources left in "processing" by a restart as failed."""
        res = await self._col.update_many(
            {"status": "processing"},
            {"$set": {
                "status": "failed",
                "error": "Processing was interrupted by a server restart. Please add it again.",
                "updated_at": datetime.now(timezone.utc),
            }},
        )
        return res.modified_count

    async def delete(self, source_id: str) -> None:
        await self._col.delete_one({"_id": source_id})
