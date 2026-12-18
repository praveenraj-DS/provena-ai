"""Public chat: visitors ask, the bot answers from the business's sources."""

from fastapi import APIRouter, Depends

from app.api.deps import Chat
from app.core.rate_limit import limit_public
from app.schemas.chat import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat", dependencies=[Depends(limit_public)])
async def chat(body: ChatRequest, service: Chat) -> ChatResponse:
    return await service.answer(body.message, body.source_ids)
