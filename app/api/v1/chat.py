"""Chat inside the console: answers come from the signed-in person's own documents."""

from fastapi import APIRouter

from app.api.deps import AdminKey, Chat, Owner
from app.core.config import get_settings
from app.schemas.chat import ChatRequest, ChatResponse, StarterQuestions

router = APIRouter(tags=["chat"], dependencies=[AdminKey])


@router.post("/chat")
async def chat(body: ChatRequest, owner: Owner, service: Chat) -> ChatResponse:
    return await service.answer_for(owner, body.message, body.source_ids, body.history)


@router.get("/chat/starters")
async def starters() -> StarterQuestions:
    """Example questions to show before the first one."""
    return StarterQuestions(questions=get_settings().starter_questions)
