"""How the signed-in person's assistant talks."""

from fastapi import APIRouter

from app.api.deps import AdminKey, AssistantStore, Owner
from app.schemas.assistant import AssistantSettings

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[AdminKey])


@router.get("")
async def read_settings(owner: Owner, store: AssistantStore) -> AssistantSettings:
    return await store.get(owner)


@router.put("")
async def save_settings(body: AssistantSettings, owner: Owner,
                        store: AssistantStore) -> AssistantSettings:
    await store.save(owner, body)
    return body
