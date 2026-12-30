"""Chat inside the console: answers come from the signed-in person's own documents.
Each chat is saved for that person only, until they delete it."""

import logging

from fastapi import APIRouter, status
from pymongo.errors import PyMongoError

from app.api.deps import AdminKey, Answering, AssistantStore, Chat, Chats, Owner, Usage
from app.core.config import get_settings
from app.core.errors import NotFound, ProvenaError
from app.core.meter import Meter, measure
from app.schemas.chat import (AnswerUsage, ChatRequest, ChatResponse, ChatSummary, SavedChat, SavedTurn,
                              StarterQuestions)

log = logging.getLogger(__name__)

router = APIRouter(tags=["chat"], dependencies=[AdminKey])


@router.post("/chat")
async def chat(body: ChatRequest, owner: Owner, service: Chat, chats: Chats,
               answers: Answering, usage: Usage) -> ChatResponse:
    with measure() as meter:
        try:
            reply = await service.answer_for(owner, body.message, body.source_ids, body.history)
        except ProvenaError:
            await _count(usage, owner, meter, answered=False)
            raise
    reply.ms = meter.ms
    if owner is None:  # what it costs is not for the others, also not in their saved chats
        reply.usage = AnswerUsage(ai_ms=meter.ai_ms, input_tokens=meter.input_tokens,
                                  output_tokens=meter.output_tokens, cost=meter.cost)
    if reply.intent != "smalltalk":
        await _count(usage, owner, meter, answered=True)
    try:
        reply.chat_id = await chats.save(owner, body.chat_id,
                                         SavedTurn(question=body.message, reply=reply))
    except PyMongoError as exc:
        # The answer used an AI request: show it even if it cannot be saved.
        log.warning("chat not saved: %s", exc.__class__.__name__)
    if body.source_ids is None:  # the documents left out may hold the answer
        try:
            await answers.record(owner, body.message, body.history, reply)
        except PyMongoError as exc:
            log.warning("missing answers not updated: %s", exc.__class__.__name__)
    return reply


async def _count(usage: Usage, owner: str | None, meter: Meter, answered: bool) -> None:
    if not answered and not meter.requests:
        return
    try:
        await usage.add_chat(owner, meter, answered)
    except PyMongoError as exc:
        log.warning("usage not counted: %s", exc.__class__.__name__)


@router.get("/chat/starters")
async def starters(owner: Owner, store: AssistantStore) -> StarterQuestions:
    """Example questions to show before the first one: their own, or the server's."""
    own = (await store.get(owner)).starter_questions
    return StarterQuestions(questions=own or get_settings().starter_questions)


@router.get("/chats")
async def list_chats(owner: Owner, chats: Chats) -> list[ChatSummary]:
    return await chats.list(owner)


@router.get("/chats/{chat_id}")
async def read_chat(chat_id: str, owner: Owner, chats: Chats) -> SavedChat:
    found = await chats.get(owner, chat_id)
    if found is None:
        raise NotFound("This chat was not found. It may have been deleted.")
    return found


@router.delete("/chats/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat(chat_id: str, owner: Owner, chats: Chats) -> None:
    if not await chats.delete(owner, chat_id):
        raise NotFound("This chat was not found. It may have been deleted.")
