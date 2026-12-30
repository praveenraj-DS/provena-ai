"""Assistant settings in MongoDB (collection: settings), one record per person.
`owner`: see source_repo.py."""

from pymongo.asynchronous.database import AsyncDatabase

from app.schemas.assistant import AssistantSettings

MAIN = "main"  # the main account's id; emails always contain "@"


class SettingsRepository:
    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db.settings

    async def get(self, owner: str | None) -> AssistantSettings:
        """What they saved, or the defaults."""
        return AssistantSettings(**(await self._col.find_one({"_id": owner or MAIN}) or {}))

    async def save(self, owner: str | None, settings: AssistantSettings) -> None:
        await self._col.replace_one({"_id": owner or MAIN}, settings.model_dump(), upsert=True)
