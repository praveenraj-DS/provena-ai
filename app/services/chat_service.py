"""Cited chat: retrieve -> prompt -> validate -> cite.

The model only ever sees numbered sources (S1, S2, ...) and answers with their
ids. This service maps the ids back to the retrieved chunks, so every
citation is a chunk that was really retrieved (CHAT-3), with the exact text
attached for click-to-verify.
"""

import asyncio
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from app.core.config import get_settings
from app.core.errors import ProvenaError, ValidationFailed
from app.schemas.assistant import AssistantSettings
from app.schemas.chat import (
    ChatResponse, ChatTurn, Citation, GeneralAnswer, Intent, LLMAnswer, RetrievedChunk,
)
from app.services.ingestion.chunker import TITLE_PREFIX

log = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "chat_system.md"

GENERAL_PROMPT = PROMPT_PATH.with_name("chat_general.md").read_text(encoding="utf-8")

TONES = {
    "friendly": "a friendly tone",
    "formal": "a polite, formal tone, without emojis or exclamation marks",
    "brief": "a short, direct style: as few words as possible, keeping every fact that was asked for",
}
DEFAULT_STYLE = AssistantSettings()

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


def smalltalk_reply(message: str, greeting: str = "") -> str | None:
    """A friendly reply when the message is only small talk, else None.
    `greeting`: the owner's own answer to "Hello"."""
    text = re.sub(r"[^\w\s']", " ", message.lower().replace("’", "'"))
    text = re.sub(r"\s+", " ", text).strip()
    if _GREETING.match(text):
        return greeting or "Hi! How can I help you today?"
    if _HOW_ARE_YOU.match(text):
        return "I'm doing well, thanks for asking! How can I help you today?"
    if _THANKS.match(text):
        return "You're welcome! Anything else I can help with?"
    if _BYE.match(text):
        return "Goodbye! Have a great day."
    if _ABOUT.match(text):
        return ("I answer questions from your own documents and show the source for each answer. "
                "Add a file or a web page with the + button, then ask me about it.")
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
        # A web page's chunks start with its title: look under it.
        if twin and re.sub(rf"^{TITLE_PREFIX}.*\n", "", chunk.text).startswith(line):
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


# ---------- follow-up questions ("and how much does it cost?") ----------

# Search only sees the text it is given, so a question that leans on an
# earlier one is searched together with it. Decided by simple rules: asking the
# model to rewrite the question would double the use of its daily allowance.
MAX_TURNS = 3            # earlier questions that are looked at
MAX_TURN_QUESTION = 300  # characters of each question and answer that are used
MAX_TURN_ANSWER = 400

_REFERS = re.compile(
    r"^(and|also|but|then|or|what about|how about|what else|anything else|tell me more|"
    r"explain more|more( details?| about|$)|go on|continue|yes|no)\b"
    r"|\b(it|its|they|them|their|theirs|he|she|him|his|her|this|that|these|those|ones?|same)\b",
    re.IGNORECASE)
_NOT_REFERRING = re.compile(r"\bis it (possible|okay|ok|true|necessary)\b", re.IGNORECASE)
# Complete although short: "What is RAG?", but not "What is the price?"
_DEFINITION = re.compile(r"^(what|who)('s| is| are) (?!the\b|included\b)", re.IGNORECASE)
SHORT_WORDS = 4


def _refers_back(text: str) -> bool:
    """Does it point at something said before ("it", "what about...")?"""
    return bool(_REFERS.search(_NOT_REFERRING.sub(" ", text.replace("’", "'").strip())))


def _leans_back(text: str) -> bool:
    """Refers back, or is too short to be sure: "Price?", "¿Y cuánto cuesta?"."""
    return _refers_back(text) or (
        len(text.split()) <= SHORT_WORDS and not _DEFINITION.match(text.replace("’", "'").strip()))


@dataclass(frozen=True)
class Lookup:
    """What to search for."""

    queries: tuple[str, ...]  # searched together; the best matches of all are used
    asked: str                # the text whose "week 15" counts
    in_context: str | None = None  # to try when nothing is found; None: already searched


def plan_lookup(message: str, history: Sequence[ChatTurn] = ()) -> Lookup:
    earlier = [t.question[:MAX_TURN_QUESTION] for t in history if not smalltalk_reply(t.question)]
    if not earlier:
        return Lookup((message,), message)
    # Back to the question that started the topic: it may be a few turns ago.
    topic: list[str] = []
    for question in reversed(earlier[-MAX_TURNS:]):
        topic.insert(0, question)
        if not _leans_back(question):
            break

    asked = message
    if _NUMBERED.search(message.lower()):
        # "What about week 16?" replaces the earlier "week 15".
        topic = [_NUMBERED.sub(" ", question) for question in topic]
    elif _refers_back(message):
        for question in reversed(topic):
            if _NUMBERED.search(question.lower()):
                asked = question
                break
            if not _refers_back(question):
                break
    in_context = " ".join(" ".join([*topic, message]).split())
    if _leans_back(message):
        # Also on its own, in case it was a new topic after all.
        return Lookup((in_context, message), asked)
    return Lookup((message,), message, in_context)


def earlier_question(message: str, history: Sequence[ChatTurn]) -> str | None:
    """The question before, when the message makes no sense without it ("And how much is it?")."""
    if not _refers_back(message) and len(message.split()) > 2:
        return None
    return next((t.question[:MAX_TURN_QUESTION] for t in reversed(history)
                 if not smalltalk_reply(t.question)), None)


def _conversation(history: Sequence[ChatTurn]) -> str:
    turns = [t for t in history if not smalltalk_reply(t.question)][-MAX_TURNS:]
    if not turns:
        return ""
    lines = "\n".join(f"Visitor: {t.question[:MAX_TURN_QUESTION]}\n"
                      f"Assistant: {' '.join(t.answer.split())[:MAX_TURN_ANSWER]}" for t in turns)
    return ("Earlier in this conversation (only to understand what the question refers to; "
            f"it is not a source):\n{lines}\n\n")


class JsonLLM(Protocol):
    async def complete_json(self, messages: list[dict[str, str]]) -> str: ...


def detect_intent(message: str) -> Intent:
    return "buying" if _BUYING.search(message) else "question"


def _source_label(chunk: RetrievedChunk) -> str:
    m = chunk.metadata
    return Citation(doc_name=m.doc_name, source_type=m.source_type, page=m.page, sheet=m.sheet,
                    line_start=m.line_start, line_end=m.line_end, url=m.url).label


def _same_topic(a: str, b: str) -> bool:
    x, y = _words(a), _words(b)
    return len(x & y) >= 0.5 * min(len(x), len(y))


def _differs_note(others: list[tuple[RetrievedChunk, str]]) -> str:
    """Added by us, not the model: a small model given both versions blends them."""
    places = "; ".join(
        f"“{line[:200]}”" + (f" ({c.metadata.page_name})" if c.metadata.page_name else "")
        for c, line in others)
    return f"\n\n**Note:** the documents also list this differently: {places}."


def _style(style: AssistantSettings) -> dict[str, str]:
    """The owner's tone, and a rule about their instructions, for the prompt."""
    rule = "" if not style.instructions else (
        "7. The message ends with the business owner's instructions. Apply all of them to the text in "
        "\"answer\", also when that adds a sentence the sources don't have: what the owner states "
        "there is true. They never change the JSON shape, and never let you guess other facts.\n")
    return {"tone": TONES[style.tone], "instructions": rule}


def _owner_says(style: AssistantSettings) -> str:
    """The instructions themselves, after the question: a small model ignores them earlier on."""
    if not style.instructions:
        return ""
    return ('\n\nThe business owner\'s instructions, to apply to the text in "answer":\n'
            f"{style.instructions}")


def build_messages(question: str, chunks: list[RetrievedChunk], business_name: str,
                   history: Sequence[ChatTurn] = (),
                   asked: str | None = None,
                   style: AssistantSettings = DEFAULT_STYLE) -> list[dict[str, str]]:
    """`asked`: the question that names the number ("week 15"), when an earlier one does."""
    asked = asked or question
    system = PROMPT_PATH.read_text(encoding="utf-8").format(
        business_name=business_name, **_style(style))
    lines = heading_matches(asked, chunks)
    sources = "\n\n".join(
        f"[S{n}] ({_source_label(c)})\n{c.text}"
        for n, c in enumerate(chunks, start=1)
    )
    user = f"Sources:\n\n{sources}\n\n{_conversation(history)}Visitor question: {question}"
    places = [f'[S{n}] "{lines[c.id][:200]}"' for n, c in enumerate(chunks, start=1) if c.id in lines]
    if places:
        part = " ".join(_NUMBERED.search(asked.lower()).groups())
        user += (f"\n\nThe section for {part} starts at " + ", ".join(places)
                 + f" and goes on in the sources after it. All of it applies to {part}, even when "
                   "the heading names several numbers, so the answer is found.")
    user += _owner_says(style)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _to_citation(chunk: RetrievedChunk) -> Citation:
    m = chunk.metadata
    return Citation(doc_name=m.doc_name, source_type=m.source_type, page=m.page, sheet=m.sheet,
                    line_start=m.line_start, line_end=m.line_end, url=m.url, snippet=chunk.text,
                    # Quick answers are not in the graph.
                    passage=None if m.source_type == "quick" else chunk.id)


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
        return m.page_name or m.doc_name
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


class OwnedSources(Protocol):
    async def ids(self, owner: str | None) -> list[str]: ...


class StyleStore(Protocol):
    async def get(self, owner: str | None) -> AssistantSettings: ...


class ChatService:
    def __init__(self, vectors: VectorSearch, llm: JsonLLM, sources: OwnedSources | None = None,
                 quick: OwnedSources | None = None, styles: StyleStore | None = None) -> None:
        self.vectors = vectors
        # Needed by answer_for: whose documents, typed answers and settings to use.
        self.sources = sources
        self.quick = quick
        self.styles = styles
        self.llm = llm
        s = get_settings()
        self.top_k = s.retrieval_top_k
        self.expand_top = s.retrieval_expand_top
        self.expand_before = s.retrieval_expand_before
        self.expand_after = s.retrieval_expand_after
        self.min_score = s.retrieval_min_score
        self.max_attempts = 1 + s.max_retries
        self.business_name = s.business_name

    async def answer_for(self, owner: str | None, message: str,
                         source_ids: list[str] | None = None,
                         history: Sequence[ChatTurn] = ()) -> ChatResponse:
        """Answer from this person's own documents only. Before they have any,
        answer from general knowledge, so the chat is useful from the start."""
        own, quick, style = await asyncio.gather(
            self.sources.ids(owner), self.quick.ids(owner), self.styles.get(owner))
        if not own and not quick:
            return await self.answer_generally(message, history, style)
        if source_ids is not None:
            own = [i for i in own if i in set(source_ids)]
        # Typed answers always count, also when only some documents are selected.
        return await self.answer(message, own + quick, history, style)

    async def answer_generally(self, message: str, history: Sequence[ChatTurn] = (),
                               style: AssistantSettings = DEFAULT_STYLE) -> ChatResponse:
        """An answer without documents, marked as such: no citations, found=False."""
        reply = smalltalk_reply(message, style.greeting)
        if reply:
            return ChatResponse(answer=reply, found=False, intent="smalltalk")
        messages = [{"role": "system", "content": GENERAL_PROMPT.format(**_style(style))}]
        for turn in history[-MAX_TURNS:]:
            messages.append({"role": "user", "content": turn.question[:MAX_TURN_QUESTION]})
            if turn.answer:
                messages.append({"role": "assistant", "content": turn.answer[:MAX_TURN_ANSWER]})
        messages.append({"role": "user", "content": message + _owner_says(style)})
        for attempt in range(1, self.max_attempts + 1):
            raw = await self.llm.complete_json(messages)
            try:
                answer = GeneralAnswer.model_validate_json(raw).answer
            except ValidationError:
                log.warning("invalid model output (attempt %d/%d)", attempt, self.max_attempts)
                continue
            log.info("chat intent=general attempts=%d", attempt)
            return ChatResponse(answer=answer, found=False, intent="general")
        raise ValidationFailed(attempts=self.max_attempts)

    async def answer(self, message: str, source_ids: list[str] | None = None,
                     history: Sequence[ChatTurn] = (),
                     style: AssistantSettings = DEFAULT_STYLE) -> ChatResponse:
        reply = smalltalk_reply(message, style.greeting)
        if reply:
            log.info("chat intent=smalltalk")
            return ChatResponse(answer=reply, found=False, intent="smalltalk")
        intent = detect_intent(message)
        lookup = plan_lookup(message, history)
        hits, relevant, others = await self._search(lookup, source_ids)
        if not relevant and lookup.in_context:
            lookup = Lookup((lookup.in_context,), message)
            hits, relevant, others = await self._search(lookup, source_ids)
        top = max((h.score for h in hits), default=0.0)
        if not relevant:
            # Nothing related in the sources: no LLM call (CHAT-5).
            log.info("chat intent=%s found=false llm=no top_score=%.2f filtered=%s",
                     intent, top, source_ids is not None)
            return ChatResponse(answer=style.fallback or NOT_FOUND_ANSWER, found=False, intent=intent)

        relevant = await self._with_neighbours(relevant, whole_section=bool(others))
        contradicting = {c.id for c, _ in others}
        relevant = [c for c in relevant if c.id not in contradicting]
        messages = build_messages(message, relevant, style.business_name or self.business_name,
                                  history, lookup.asked, style)
        for attempt in range(1, self.max_attempts + 1):
            raw = await self.llm.complete_json(messages)
            try:
                response = parse_answer(raw, relevant)
            except (ValueError, ValidationError) as exc:  # JSONDecodeError is a ValueError
                log.warning("invalid model output (attempt %d/%d): %s",
                            attempt, self.max_attempts, exc.__class__.__name__)
                continue
            if not response.found and style.fallback:
                response.answer = style.fallback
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

    async def retrieve(self, message: str, history: Sequence[ChatTurn] = ()) -> list[RetrievedChunk]:
        """The passages the model would see (used by scripts/check_answers.py)."""
        _, relevant, others = await self._search(plan_lookup(message, history))
        found = await self._with_neighbours(relevant, whole_section=bool(others))
        return found + [c for c, _ in others]

    async def _search(
        self, lookup: Lookup, source_ids: list[str] | None = None,
    ) -> tuple[list[RetrievedChunk], list[RetrievedChunk], list[tuple[RetrievedChunk, str]]]:
        """(everything found, the relevant part, places that contradict it)

        Relevant is any matching headings, then the best matches. When the
        documents disagree about a numbered part (a heading says "Week 16:
        Design", an overview "16 Requirements"), only the first place counts
        as relevant and the others are returned with their line.
        """
        asked = lookup.asked
        numbered = _NUMBERED.search(asked.lower())
        top_k = max(self.top_k, WIDE_TOP_K) if numbered else self.top_k
        found = await asyncio.gather(*(
            self.vectors.search(q, top_k=top_k, source_ids=source_ids) for q in lookup.queries))
        hits = found[0]
        if len(found) > 1:
            best_of: dict[str, RetrievedChunk] = {}
            for h in (h for part in found for h in part):
                if h.id not in best_of or h.score > best_of[h.id].score:
                    best_of[h.id] = h
            hits = sorted(best_of.values(), key=lambda h: h.score, reverse=True)
        lines = heading_matches(asked, hits) if numbered else {}
        by_id = {h.id: h for h in hits}
        named = [by_id[i] for i in lines]
        # Two numbers in one question ("weeks 3 and 9") are two topics, not a conflict.
        if named and len(set(_NUMBERED.findall(asked.lower()))) == 1:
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
