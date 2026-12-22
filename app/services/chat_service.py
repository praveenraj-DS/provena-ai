"""Cited chat: retrieve -> prompt -> validate -> cite.

The model only ever sees numbered sources (S1, S2, ...) and answers with their
ids. This service maps the ids back to the retrieved chunks, so every
citation is a chunk that was really retrieved (CHAT-3), with the exact text
attached for click-to-verify.
"""

import json
import logging
import re
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from app.core.config import get_settings
from app.core.errors import ProvenaError, ValidationFailed
from app.schemas.chat import ChatResponse, Citation, Intent, LLMAnswer, RetrievedChunk

log = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "chat_system.md"

NOT_FOUND_ANSWER = (
    "I couldn't find that in the information I have. "
    "Please leave your contact details and our team will get back to you."
)

# Small talk: the whole message is a greeting, thanks, goodbye or a question
# about the assistant itself. Answered with a fixed friendly reply: no search,
# no LLM call, and no "couldn't find that" / lead form for a simple "Hello".
_HI = r"(hi+|hello+|hey+|hiya|yo|namaste|greetings|good (morning|afternoon|evening|day))"
_GREETING = re.compile(
    rf"^{_HI}( there| team| all| everyone)?( good (morning|afternoon|evening|day))?$")
_HOW_ARE_YOU = re.compile(
    rf"^({_HI}( there)? )?(how are you( doing)?( today)?|how's it going|how do you do)$")
_THANKS = re.compile(r"^(thanks?( you)?( so much| a lot| very much)?|thank u|thx|ty|cheers|great|ok(ay)?( thanks?)?|cool|nice|perfect|got it)$")
_BYE = re.compile(r"^((ok(ay)?|thanks?( you)?) )?(bye+|goodbye|see you|see ya|good night|take care)$")
_ABOUT = re.compile(
    r"^(who are you|what are you|what( i|')s your name|what can you do|what do you do|how can you help( me)?|"
    r"help|what can i ask( you)?|how does this work|are you (a )?(bot|human|ai))$")


def smalltalk_reply(message: str) -> str | None:
    """A friendly reply when the message is only small talk, else None."""
    text = re.sub(r"[^\w\s']", " ", message.lower().replace("’", "'"))
    text = re.sub(r"\s+", " ", text).strip()
    if _GREETING.match(text):
        return "Hi! How can I help you today?"
    if _HOW_ARE_YOU.match(text):
        return "I'm doing well, thanks for asking! How can I help you today?"
    if _THANKS.match(text):
        return "You're welcome! Anything else I can help with?"
    if _BYE.match(text):
        return "Goodbye! Have a great day."
    if _ABOUT.match(text):
        return ("I'm an assistant that answers your questions from the documents added here. "
                "Just ask, and I'll show the source for each answer.")
    return None


# Buying intent (CHAT-7): the UI offers the lead form when this matches.
_BUYING = re.compile(
    r"\b(price|prices|pricing|cost|costs|quote|demo|trial|buy|purchase|order|"
    r"subscribe|subscription|plan|plans|discount|contact|call me|sales|"
    r"book|meeting|invoice|billing|how much)\b",
    re.IGNORECASE,
)


class VectorSearch(Protocol):
    async def search(self, query: str, top_k: int = 5,
                     source_ids: list[str] | None = None) -> list[RetrievedChunk]: ...

    async def fetch(self, ids: list[str]) -> list[RetrievedChunk]: ...


def _position(chunk_id: str) -> tuple[str, int] | None:
    """'<source_id>:<n>' -> (source_id, n); None for any other id."""
    prefix, _, n = chunk_id.rpartition(":")
    return (prefix, int(n)) if prefix and n.isdigit() else None


class JsonLLM(Protocol):
    async def complete_json(self, messages: list[dict[str, str]]) -> str: ...


def detect_intent(message: str) -> Intent:
    return "buying" if _BUYING.search(message) else "question"


def _source_label(chunk: RetrievedChunk) -> str:
    m = chunk.metadata
    return Citation(doc_name=m.doc_name, page=m.page, line_start=m.line_start,
                    line_end=m.line_end, url=m.url).label


def build_messages(question: str, chunks: list[RetrievedChunk],
                   business_name: str) -> list[dict[str, str]]:
    system = PROMPT_PATH.read_text(encoding="utf-8").format(business_name=business_name)
    sources = "\n\n".join(
        f"[S{n}] ({_source_label(c)})\n{c.text}" for n, c in enumerate(chunks, start=1)
    )
    user = f"Sources:\n\n{sources}\n\nVisitor question: {question}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _to_citation(chunk: RetrievedChunk) -> Citation:
    m = chunk.metadata
    return Citation(doc_name=m.doc_name, page=m.page, line_start=m.line_start,
                    line_end=m.line_end, url=m.url, snippet=chunk.text)


# The ids are for us; visitors see citations, not "[S1]" or "【S1, S2】".
_ID_MARKS = re.compile(r"\s*[\[【]\s*S\d+(?:\s*[,;–-]\s*S?\d+)*\s*[\]】]", re.IGNORECASE)


def parse_answer(raw: str, chunks: list[RetrievedChunk]) -> ChatResponse:
    """Validate the model's JSON and turn source ids into citations.

    Raises ValueError (or ValidationError) when the output is unusable, so
    the caller can retry.
    """
    parsed = LLMAnswer.model_validate(json.loads(raw))
    citations: list[Citation] = []
    seen: set[int] = set()
    for sid in parsed.sources:
        # Usually "S1", sometimes "[S1]" or "S1, S2" in one string.
        for found_id in re.findall(r"\bS(\d+)\b", sid, re.IGNORECASE):
            n = int(found_id)
            if 1 <= n <= len(chunks) and n not in seen:  # drop invented ids
                seen.add(n)
                citations.append(_to_citation(chunks[n - 1]))
    answer = _ID_MARKS.sub("", parsed.answer).strip()
    if not parsed.found:
        return ChatResponse(answer=answer or NOT_FOUND_ANSWER, citations=[], found=False)
    if not answer:
        raise ValueError("answer marked found is empty")
    if not citations:
        raise ValueError("answer marked found but cites no retrieved source")
    return ChatResponse(answer=answer, citations=citations, found=True)


class ChatService:
    def __init__(self, vectors: VectorSearch, llm: JsonLLM) -> None:
        self.vectors = vectors
        self.llm = llm
        s = get_settings()
        self.top_k = s.retrieval_top_k
        self.expand_top = s.retrieval_expand_top
        self.expand_before = s.retrieval_expand_before
        self.expand_after = s.retrieval_expand_after
        self.min_score = s.retrieval_min_score
        self.max_attempts = 1 + s.max_retries
        self.business_name = s.business_name

    async def answer(self, message: str, source_ids: list[str] | None = None) -> ChatResponse:
        reply = smalltalk_reply(message)
        if reply:
            log.info("chat intent=smalltalk")
            return ChatResponse(answer=reply, found=False, intent="smalltalk")
        intent = detect_intent(message)
        hits = await self.vectors.search(message, top_k=self.top_k, source_ids=source_ids)
        relevant = [h for h in hits if h.score >= self.min_score]
        top = max((h.score for h in hits), default=0.0)
        if not relevant:
            # Nothing related in the sources: no LLM call (CHAT-5).
            log.info("chat intent=%s found=false llm=no top_score=%.2f filtered=%s",
                     intent, top, source_ids is not None)
            return ChatResponse(answer=NOT_FOUND_ANSWER, found=False, intent=intent)

        relevant = await self._with_neighbours(relevant)
        messages = build_messages(message, relevant, self.business_name)
        for attempt in range(1, self.max_attempts + 1):
            raw = await self.llm.complete_json(messages)
            try:
                response = parse_answer(raw, relevant)
            except (ValueError, ValidationError) as exc:  # JSONDecodeError is a ValueError
                log.warning("invalid model output (attempt %d/%d): %s",
                            attempt, self.max_attempts, exc.__class__.__name__)
                continue
            response.intent = intent
            # Never the message text: visitors may type personal details.
            log.info("chat intent=%s found=%s citations=%d chunks=%d top_score=%.2f attempts=%d",
                     intent, str(response.found).lower(), len(response.citations),
                     len(relevant), top, attempt)
            return response
        raise ValidationFailed(attempts=self.max_attempts)

    async def _with_neighbours(self, hits: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """Widen the best matches with the chunks around them, in document order.

        A heading like "Week 14, 15, 16: System Design" matches a question, but
        the content under it sits in the next chunks. Best effort: if fetching
        fails, the matches alone are used.
        """
        windows: dict[str, list[str]] = {}
        for hit in hits[:self.expand_top]:
            pos = _position(hit.id)
            if pos is None:
                continue
            source, n = pos
            first = max(0, n - self.expand_before)
            windows[hit.id] = [f"{source}:{i}" for i in range(first, n + self.expand_after + 1)]

        have = {h.id: h for h in hits}
        missing = list(dict.fromkeys(
            i for ids in windows.values() for i in ids if i not in have))
        if missing:
            try:
                have.update({c.id: c for c in await self.vectors.fetch(missing)})
            except ProvenaError:
                log.warning("could not fetch neighbouring chunks; using matches only")

        out: list[RetrievedChunk] = []
        seen: set[str] = set()
        for hit in hits:
            for chunk_id in windows.get(hit.id, [hit.id]):
                c = have.get(chunk_id)
                # Neighbours must come from the same document as their match,
                # so a source the visitor did not select can never slip in.
                if c is None or c.metadata.source_id != hit.metadata.source_id:
                    continue
                if chunk_id not in seen:
                    seen.add(chunk_id)
                    out.append(have[chunk_id])
        return out
