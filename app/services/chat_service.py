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


# ---------- exact numbers ("week 15", "section 4") ----------

# Meaning-based search barely tells "week 15" from "week 17", so headings that
# name the number asked about are looked up by text among more results.
_NUMBERED = re.compile(r"([^\W\d_]{3,})\s+(?:no\.?\s*|#)?(\d{1,4})\b")
WIDE_TOP_K = 40
MAX_HEADINGS = 2
SECTION_AFTER = 5  # chunks sent after a heading when it is the only match used


def _covers(numbers: str, wanted: int) -> bool:
    """Is `wanted` in a list or range like "14, 15, 16" or "16–17"?"""
    for low, high in re.findall(r"(\d+)(?:\s*(?:[-–—]|to)\s*(\d+))?", numbers):
        if int(low) <= wanted <= int(high or low):
            return True
    return False


def _asked_line(question: str, text: str, rows: bool = False) -> str | None:
    """The first line that opens with the numbered thing asked about: "Week 14,
    15, 16: Design", or with `rows` a table row such as "15 Flower Care"."""
    for word, number in _NUMBERED.findall(question.lower()):
        name = "" if rows else rf"{re.escape(word.removesuffix('s'))}s?\s+"
        pattern = re.compile(
            rf"{name}(\d+(?:\s*(?:,|&|and|to|[-–—])\s*\d+)*)" + (r"\s+[^\W\d]" if rows else ""),
            re.IGNORECASE)
        for line in text.splitlines():
            match = pattern.match(line)
            if match and _covers(match.group(1), int(number)):
                return line
    return None


def heading_matches(question: str, chunks: list[RetrievedChunk]) -> dict[str, str]:
    """Chunk id -> its line about the numbered thing asked about.

    Headings first, then one overview row. Rows are bare numbers, so they only
    count in a document that also has a matching heading.
    """
    found: dict[str, str] = {}
    documents = set()
    for chunk in chunks:
        line = _asked_line(question, chunk.text)
        if not line:
            continue
        # Chunks overlap, so two can hold the same heading: keep the one that
        # starts with it, as that one has the content under it.
        twin = next((i for i, known in found.items() if known == line), None)
        if twin and chunk.text.startswith(line):
            del found[twin]
        elif twin or len(found) >= MAX_HEADINGS:
            continue
        found[chunk.id] = line
        documents.add(chunk.metadata.source_id)
    for chunk in chunks:
        if chunk.id not in found and chunk.metadata.source_id in documents:
            line = _asked_line(question, chunk.text, rows=True)
            if line:
                found[chunk.id] = line
                break
    return found


class JsonLLM(Protocol):
    async def complete_json(self, messages: list[dict[str, str]]) -> str: ...


def detect_intent(message: str) -> Intent:
    return "buying" if _BUYING.search(message) else "question"


def _source_label(chunk: RetrievedChunk) -> str:
    m = chunk.metadata
    return Citation(doc_name=m.doc_name, page=m.page, line_start=m.line_start,
                    line_end=m.line_end, url=m.url).label


def _same_topic(a: str, b: str) -> bool:
    x, y = _words(a), _words(b)
    return len(x & y) >= 0.5 * min(len(x), len(y))


def _differs_note(others: list[tuple[RetrievedChunk, str]]) -> str:
    """Added by us, not the model: a small model given both versions blends them."""
    places = "; ".join(
        f"“{line[:200]}”" + (f" (page {c.metadata.page})" if c.metadata.page is not None else "")
        for c, line in others)
    return f"\n\n**Note:** the documents also list this differently: {places}."


def build_messages(question: str, chunks: list[RetrievedChunk],
                   business_name: str) -> list[dict[str, str]]:
    system = PROMPT_PATH.read_text(encoding="utf-8").format(business_name=business_name)
    lines = heading_matches(question, chunks)
    sources = "\n\n".join(
        f"[S{n}] ({_source_label(c)})\n{c.text}"
        for n, c in enumerate(chunks, start=1)
    )
    user = f"Sources:\n\n{sources}\n\nVisitor question: {question}"
    places = [f'[S{n}] "{lines[c.id][:200]}"' for n, c in enumerate(chunks, start=1) if c.id in lines]
    if places:
        asked = " ".join(_NUMBERED.search(question.lower()).groups())
        user += (f"\n\nThe section for {asked} starts at " + ", ".join(places)
                 + f" and goes on in the sources after it. All of it applies to {asked}, even when "
                   "the heading names several numbers, so the answer is found.")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _to_citation(chunk: RetrievedChunk) -> Citation:
    m = chunk.metadata
    return Citation(doc_name=m.doc_name, page=m.page, line_start=m.line_start,
                    line_end=m.line_end, url=m.url, snippet=chunk.text)


# The ids are for us; visitors see citations, not "[S1]" or "【S1, S2】".
_ID_MARKS = re.compile(r"\s*[\[【]\s*S\d+(?:\s*[,;–-]\s*S?\d+)*\s*[\]】]", re.IGNORECASE)


def _name_ids(answer: str, chunks: list[RetrievedChunk]) -> str:
    """Replace a bare "S2" with where it is ("page 9"), unless the documents
    themselves use that text, as in "Amazon S3"."""
    def name(match: re.Match) -> str:
        n = int(match.group(1))
        if not 1 <= n <= len(chunks) or any(re.search(rf"\b{match.group(0)}\b", c.text) for c in chunks):
            return match.group(0)
        m = chunks[n - 1].metadata
        return f"page {m.page}" if m.page is not None else m.doc_name
    return re.sub(r"\bS(\d+)\b", name, answer)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]{4,}", text.lower()))


def _best_support(answer: str, chunks: list[RetrievedChunk], cited: set[int]) -> int | None:
    """The number of an uncited source that clearly holds the answer, if any.

    The model now and then names the wrong id for a right answer. When most of
    the answer's words are in a source it did not cite, and far fewer are in
    those it did, that source is the one to show.
    """
    words = _words(answer)
    if len(words) < 6:  # too short to tell
        return None

    def share(n: int) -> float:
        return len(words & _words(chunks[n - 1].text)) / len(words)

    best = max(range(1, len(chunks) + 1), key=share)
    if best in cited or share(best) < 0.6:
        return None
    return best if share(best) - max(map(share, cited)) >= 0.25 else None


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
    answer = _name_ids(_ID_MARKS.sub("", parsed.answer).strip(), chunks)
    if not parsed.found:
        return ChatResponse(answer=answer or NOT_FOUND_ANSWER, citations=[], found=False)
    if not answer:
        raise ValueError("answer marked found is empty")
    if not citations:
        raise ValueError("answer marked found but cites no retrieved source")
    better = _best_support(answer, chunks, seen)
    if better:
        citations.insert(0, _to_citation(chunks[better - 1]))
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
        hits, relevant, others = await self._search(message, source_ids)
        top = max((h.score for h in hits), default=0.0)
        if not relevant:
            # Nothing related in the sources: no LLM call (CHAT-5).
            log.info("chat intent=%s found=false llm=no top_score=%.2f filtered=%s",
                     intent, top, source_ids is not None)
            return ChatResponse(answer=NOT_FOUND_ANSWER, found=False, intent=intent)

        relevant = await self._with_neighbours(relevant, whole_section=bool(others))
        contradicting = {c.id for c, _ in others}
        relevant = [c for c in relevant if c.id not in contradicting]
        messages = build_messages(message, relevant, self.business_name)
        for attempt in range(1, self.max_attempts + 1):
            raw = await self.llm.complete_json(messages)
            try:
                response = parse_answer(raw, relevant)
            except (ValueError, ValidationError) as exc:  # JSONDecodeError is a ValueError
                log.warning("invalid model output (attempt %d/%d): %s",
                            attempt, self.max_attempts, exc.__class__.__name__)
                continue
            if response.found and others:
                response.answer += _differs_note(others)
                response.citations += [_to_citation(c) for c, _ in others]
            response.intent = intent
            # Never the message text: visitors may type personal details.
            log.info("chat intent=%s found=%s citations=%d chunks=%d top_score=%.2f attempts=%d",
                     intent, str(response.found).lower(), len(response.citations),
                     len(relevant), top, attempt)
            return response
        raise ValidationFailed(attempts=self.max_attempts)

    async def retrieve(self, message: str) -> list[RetrievedChunk]:
        """The passages the model would see (used by scripts/check_answers.py)."""
        _, relevant, others = await self._search(message)
        found = await self._with_neighbours(relevant, whole_section=bool(others))
        return found + [c for c, _ in others]

    async def _search(
        self, message: str, source_ids: list[str] | None = None,
    ) -> tuple[list[RetrievedChunk], list[RetrievedChunk], list[tuple[RetrievedChunk, str]]]:
        """(everything found, the relevant part, places that contradict it)

        Relevant is any matching headings, then the best matches. When the
        documents disagree about a numbered part (a heading says "Week 16:
        Design", an overview "16 Requirements"), only the first place counts
        as relevant and the others are returned with their line.
        """
        numbered = _NUMBERED.search(message.lower())
        top_k = max(self.top_k, WIDE_TOP_K) if numbered else self.top_k
        hits = await self.vectors.search(message, top_k=top_k, source_ids=source_ids)
        lines = heading_matches(message, hits) if numbered else {}
        by_id = {h.id: h for h in hits}
        named = [by_id[i] for i in lines]
        # Two numbers in one question ("weeks 3 and 9") are two topics, not a conflict.
        if named and len(set(_NUMBERED.findall(message.lower()))) == 1:
            first = lines[named[0].id]
            others = [(h, lines[h.id]) for h in named
                      if h.metadata.source_id == named[0].metadata.source_id
                      and not _same_topic(first, lines[h.id])]
            if others:
                return hits, [named[0]], others
        best = [h for h in hits[:self.top_k] if h.score >= self.min_score and h.id not in lines]
        return hits, named + best, []

    async def _with_neighbours(self, hits: list[RetrievedChunk],
                               whole_section: bool = False) -> list[RetrievedChunk]:
        """Widen the best matches with the chunks around them, in document order.

        A heading like "Week 14, 15, 16: Design" matches a question, but
        the content under it sits in the next chunks. Best effort: if fetching
        fails, the matches alone are used. `whole_section` starts at
        the match and reaches further on.
        """
        before = 0 if whole_section else self.expand_before
        after = SECTION_AFTER if whole_section else self.expand_after
        windows: dict[str, list[str]] = {}
        for hit in hits[:self.expand_top]:
            pos = _position(hit.id)
            if pos is None:
                continue
            source, n = pos
            first = max(0, n - before)
            windows[hit.id] = [f"{source}:{i}" for i in range(first, n + after + 1)]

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
