"""Saved chats in MongoDB (collection: chats). `owner`: see source_repo.py."""

import uuid
from datetime import datetime, timezone

from pymongo import DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.schemas.chat import ChatSummary, SavedChat, SavedTurn

MAX_LISTED = 200
MAX_TURNS = 100  # per chat; the oldest go first, so one chat cannot outgrow a document
MAX_TITLE = 80


def title_for(question: str) -> str:
    text = " ".join(question.split())
    return text if len(text) <= MAX_TITLE else text[:MAX_TITLE - 1].rstrip() + "…"


class ChatRepository:
    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db.chats

    async def save(self, owner: str | None, chat_id: str | None, turn: SavedTurn) -> str:
        """Add to this person's chat, or start a new one when they have no such chat."""
        now = datetime.now(timezone.utc)
        doc = turn.model_dump(mode="json")
        if chat_id:
            result = await self._col.update_one(
                {"_id": chat_id, "owner": owner},
                {"$push": {"turns": {"$each": [doc], "$slice": -MAX_TURNS}},
                 "$set": {"updated_at": now}})
            if result.matched_count:
                return chat_id
        new_id = uuid.uuid4().hex
        await self._col.insert_one({"_id": new_id, "owner": owner, "title": title_for(turn.question),
                                    "created_at": now, "updated_at": now, "turns": [doc]})
        return new_id

    async def list(self, owner: str | None) -> list[ChatSummary]:
        cursor = self._col.find({"owner": owner}, {"title": 1, "updated_at": 1}).sort(
            "updated_at", DESCENDING).limit(MAX_LISTED)
        return [ChatSummary(id=d["_id"], title=d["title"], updated_at=d["updated_at"])
                async for d in cursor]

    async def get(self, owner: str | None, chat_id: str) -> SavedChat | None:
        d = await self._col.find_one({"_id": chat_id, "owner": owner})
        return SavedChat(id=d["_id"], title=d["title"], updated_at=d["updated_at"],
                         turns=d["turns"]) if d else None

    async def delete(self, owner: str | None, chat_id: str) -> bool:
        return (await self._col.delete_one({"_id": chat_id, "owner": owner})).deleted_count > 0
