"""Public chat: visitors ask, the bot answers from the business's sources."""

from fastapi import APIRouter

from app.api.deps import Chat
from app.schemas.chat import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat")
async def chat(body: ChatRequest, service: Chat) -> ChatResponse:
    return await service.answer(body.message, body.source_ids)
