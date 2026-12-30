"""Missing answers and quick answers.

A question the documents could not answer is kept, so the owner can type the
answer. That answer is stored as one searchable passage, like a document's, and
chat finds it by meaning.
"""

import logging
import re
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone

from app.core.errors import NotFound, ProvenaError
from app.repositories.answer_repo import MissingRepository, QuickAnswerRepository, missing_id
from app.repositories.vector_store import VectorStore
from app.schemas.assistant import Answers, QuickAnswer, QuickAnswerInput
from app.schemas.chat import ChatResponse, ChatTurn
from app.schemas.sources import Chunk, ChunkMetadata
from app.services.chat_service import earlier_question

log = logging.getLogger(__name__)

MAX_QUESTION = 300

# Left out when comparing questions, so "Do you deliver to Dubai?" and "can you
# deliver to Dubai" count as one. Words that change the meaning (when, where,
# how, not, from) stay.
_FILLER = frozenset(
    "a an the do does did is are am was were be to in on at of for can could will would i you "
    "your we my me us our please there any have has it this that what and hi hello".split())


def question_key(question: str) -> str:
    words = re.findall(r"\w+", question.lower())
    return " ".join(sorted({w for w in words if w not in _FILLER} or words))


def _same(question: str) -> str:
    return " ".join(re.findall(r"\w+", question.lower()))


def to_chunk(answer: QuickAnswer) -> Chunk:
    return Chunk(id=f"{answer.id}:0", text=f"Question: {answer.question}\nAnswer: {answer.answer}",
                 metadata=ChunkMetadata(source_type="quick", doc_name=answer.question,
                                        source_id=answer.id))


class AnswerService:
    def __init__(self, missing: MissingRepository, quick: QuickAnswerRepository,
                 vectors: VectorStore) -> None:
        self.missing = missing
        self.quick = quick
        self.vectors = vectors

    async def record(self, owner: str | None, message: str, history: Sequence[ChatTurn],
                     reply: ChatResponse) -> None:
        """Keep a question that was not answered; drop it once it is."""
        if reply.intent not in ("question", "buying"):
            return
        about = earlier_question(message, history)
        key = " | ".join(question_key(q) for q in (about, message) if q)
        if reply.found:
            await self.missing.delete(owner, missing_id(owner, key))
        else:
            await self.missing.add(owner, key, message[:MAX_QUESTION], about)

    async def list(self, owner: str | None) -> Answers:
        return Answers(missing=await self.missing.list(owner), quick=await self.quick.list(owner))

    async def dismiss(self, owner: str | None, question_id: str) -> None:
        if not await self.missing.delete(owner, question_id):
            raise NotFound("This question is no longer in the list.")

    async def create(self, owner: str | None, body: QuickAnswerInput) -> QuickAnswer:
        # The same question again replaces its answer: two would contradict each other.
        known = next((a.id for a in await self.quick.list(owner)
                      if _same(a.question) == _same(body.question)), None)
        answer = await self._save(owner, known or uuid.uuid4().hex, body)
        if body.missing_id:
            await self.missing.delete(owner, body.missing_id)
        return answer

    async def update(self, owner: str | None, answer_id: str, body: QuickAnswerInput) -> QuickAnswer:
        if answer_id not in await self.quick.ids(owner):
            raise NotFound("This answer was not found. It may have been deleted.")
        return await self._save(owner, answer_id, body)

    async def _save(self, owner: str | None, answer_id: str, body: QuickAnswerInput) -> QuickAnswer:
        answer = QuickAnswer(id=answer_id, question=body.question, answer=body.answer,
                             updated_at=datetime.now(timezone.utc))
        # The passage first: chat only searches answers that are also in the list.
        await self.vectors.upsert([to_chunk(answer)])
        await self.quick.save(owner, answer)
        return answer

    async def delete(self, owner: str | None, answer_id: str) -> None:
        if not await self.quick.delete(owner, answer_id):
            raise NotFound("This answer was not found. It may have been deleted.")
        try:
            await self.vectors.delete_source(answer_id)
        except ProvenaError:
            # Chat no longer searches it, so nobody will see it.
            log.warning("could not remove the passage of quick answer=%s", answer_id)
