"""Questions without an answer (collection: missing_questions) and the answers people
typed themselves (collection: quick_answers). `owner`: see source_repo.py.

Quick answers are not in `sources`: they are not documents, and are listed apart.
"""

import hashlib
from datetime import datetime, timezone

from pymongo import DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.schemas.assistant import MissingQuestion, QuickAnswer

MAX_MISSING = 100  # listed
KEEP_DAYS = 90     # after a question was last asked (an index in clients/mongo.py)


def missing_id(owner: str | None, key: str) -> str:
    """The same question gets the same id, so asking it again counts it up."""
    return hashlib.sha256(f"{owner or ''}\n{key}".encode()).hexdigest()[:32]


class MissingRepository:
    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db.missing_questions

    async def add(self, owner: str | None, key: str, question: str, about: str | None) -> None:
        await self._col.update_one(
            {"_id": missing_id(owner, key)},
            {"$set": {"question": question, "about": about,
                      "last_asked": datetime.now(timezone.utc)},
             "$inc": {"times": 1}, "$setOnInsert": {"owner": owner}},
            upsert=True)

    async def list(self, owner: str | None) -> list[MissingQuestion]:
        cursor = self._col.find({"owner": owner}).sort(
            [("times", DESCENDING), ("last_asked", DESCENDING)]).limit(MAX_MISSING)
        return [MissingQuestion(id=d["_id"], **{k: d[k] for k in
                                ("question", "about", "times", "last_asked")})
                async for d in cursor]

    async def delete(self, owner: str | None, question_id: str) -> bool:
        return (await self._col.delete_one({"_id": question_id, "owner": owner})).deleted_count > 0


class QuickAnswerRepository:
    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db.quick_answers

    async def save(self, owner: str | None, answer: QuickAnswer) -> None:
        doc = answer.model_dump(exclude={"id"})
        await self._col.replace_one({"_id": answer.id, "owner": owner}, {**doc, "owner": owner},
                                    upsert=True)

    async def list(self, owner: str | None) -> list[QuickAnswer]:
        cursor = self._col.find({"owner": owner}).sort("updated_at", DESCENDING)
        return [QuickAnswer(id=d["_id"], question=d["question"], answer=d["answer"],
                            updated_at=d["updated_at"]) async for d in cursor]

    async def ids(self, owner: str | None) -> list[str]:
        return [d["_id"] async for d in self._col.find({"owner": owner}, {"_id": 1})]

    async def delete(self, owner: str | None, answer_id: str) -> bool:
        return (await self._col.delete_one({"_id": answer_id, "owner": owner})).deleted_count > 0
