"""Knowledge graph: topics in the documents and how they are linked.

Built on request, not on upload: each batch of passages is one request to the
language model, and those are shared with visitors' questions. A build runs in
the background, one at a time, and is saved only when complete. If it fails
half way (for example at the daily limit), "Build" continues where it stopped,
as long as the server has not restarted.
"""

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.clients import neo4j
from app.core.errors import IngestionError, NotFound, ProvenaError
from app.repositories.graph_repo import GraphRepository
from app.repositories.source_repo import SourceRepository
from app.repositories.vector_store import VectorStore
from app.schemas.chat import RetrievedChunk
from app.schemas.graph import (TOPIC_TYPES, Graph, GraphOverview, Link, Passage, SourceGraph,
                               Topic)
from app.schemas.sources import Source

log = logging.getLogger(__name__)

PROMPT = (Path(__file__).resolve().parent.parent / "prompts" / "graph_system.md").read_text(
    encoding="utf-8")

BATCH = 8               # passages per request to the model
MAX_REQUESTS = 30       # larger sources would use up a free day's requests
PAUSE_SECONDS = 20.0    # between requests, so visitors' questions still get through
MAX_NODES = 120         # more than this is unreadable on screen
MAX_PASSAGES = 20
MAX_ANSWER_NODES = 24    # beside a chat answer, where there is less room
MAX_NAME = 60
NEUTRAL_LABEL = "mentioned with"  # when the text does not say how two topics relate
_FILLER = {"a", "an", "the", "is", "are", "be", "by", "of", "for", "with", "to", "in", "on",
           "at", "as", "from", "and", "has", "have"}


# ---------- reading the model's reply ----------

class _RawTopic(BaseModel):
    name: str
    type: str = "topic"
    passages: list[int] = []


class _RawLink(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    source: str = Field(alias="from")
    target: str = Field(alias="to")
    label: str
    passage: int
    quote: str


def _word(w: str) -> str:
    w = w.casefold()
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _words(text: str) -> list[str]:
    return [_word(w) for w in re.findall(r"\w+", text)]


def find_quote(quote: str, text: str) -> str | None:
    """The part of `text` with the same words in the same order, as written
    there (case, punctuation and line breaks may differ); None if not in it."""
    wanted = _words(quote)
    spans = list(re.finditer(r"\w+", text))
    words = [_word(m.group()) for m in spans]
    size = len(wanted)
    for i in range(len(words) - size + 1) if size else ():
        if words[i:i + size] == wanted:
            return text[spans[i].start():spans[i + size - 1].end()]
    return None


def topic_key(name: str) -> str:
    """"The LLMs" and "llm" are the same topic."""
    words = _words(name)
    if len(words) > 1 and words[0] in {"the", "a", "an"}:
        words = words[1:]
    return " ".join(words)


def _in_order(part: list[str], words: list[str]) -> int:
    """Where `part` starts in `words`, or -1."""
    return next((i for i in range(len(words) - len(part) + 1)
                 if words[i:i + len(part)] == part), -1)


def relation(a: str, b: str, quote: str, label: str = "") -> tuple[str, str, str] | None:
    """The link (from, to, label) that `quote` supports between two topics.

    The label is used only if the quote states it. Without one, "Pro plan:
    support, reports" means "includes", and names that merely stand side by
    side in a list are not linked at all.
    """
    words, spans = _words(quote), list(re.finditer(r"\w+", quote))
    ends = sorted((_in_order(k.split(), words), k) for k in (a, b))
    (first, start), (second, end) = ends
    if first < 0:
        return None
    between = quote[spans[first + len(start.split()) - 1].end():spans[second].start()]
    if re.fullmatch(r"\W*[,/&+|]\W*|\W*(and|or)\W*", between, re.IGNORECASE):
        return None
    label = " ".join(label.split())
    size = len(b.split())
    if topic_key(" ".join(label.split()[-size:])) == b:  # "requires RAG" -> RAG
        label = " ".join(label.split()[:-size])
    if label and len(label) <= MAX_NAME and label_stated(label, quote):
        return a, b, label
    between = re.sub(r"\([^()]*\)", "", between)  # "BRD (a document): scope"
    heading = re.match(r"([^,.;:(]*?)(:|\(| [—–] )", between)
    if heading and len(heading[1].split()) <= 4:  # else it is a sentence, not a heading
        return start, end, "includes"
    if re.search(r"[,/&+|]", between):
        return None
    return start, end, NEUTRAL_LABEL


def label_stated(label: str, quote: str) -> bool:
    """Whether a telling word of the label is in the quote, in any form
    ("builds" for "building")."""
    telling = [w for w in _words(label) if w not in _FILLER]
    said = _words(quote)
    return any(s.startswith(w[:max(4, len(w) - 3)]) for w in telling for s in said)


def _overlap(a: str, b: str) -> bool:
    """"ERP" and "custom ERP": any text naming one names the other."""
    return set(a.split()) <= set(b.split()) or set(b.split()) <= set(a.split())


def _items(raw, model) -> list:
    """The well-formed entries; one bad entry should not lose the rest."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and list(item) == [""]:
            item = item[""]  # the model sometimes wraps entries as {"": {...}}
        try:
            out.append(model.model_validate(item))
        except ValidationError:
            continue
    return out


def parse_graph(raw: str, chunks: list[RetrievedChunk]) -> tuple[list[Topic], list[Link]] | None:
    """Topics and links that the passages really mention; None if unreadable.

    The model can invent things, so a topic is kept only where all its words
    are in the passage, and a link only with a quote that is really in a
    passage and supports it (see `relation`).
    """
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None

    in_chunk = [set(_words(c.text)) for c in chunks]
    topics: dict[str, Topic] = {}

    def add(t: _RawTopic) -> None:
        name, key = " ".join(t.name.split()), topic_key(t.name)
        if not key or len(name) > MAX_NAME or key in topics:
            return
        found = [i for i, words in enumerate(in_chunk) if set(key.split()) <= words]
        # Common words can match by chance; trust the model's pick when valid.
        found = [i for i in found if i + 1 in t.passages] or found
        if not found:
            return
        kind = t.type.lower().strip()
        topics[key] = Topic(key=key, name=name, type=kind if kind in TOPIC_TYPES else "topic",
                            passages=[chunks[i].id for i in found])

    for t in _items(data.get("topics"), _RawTopic):
        add(t)
    raw_links = _items(data.get("links"), _RawLink)
    for item in raw_links:  # models often link to something they did not list
        for name in (item.source, item.target):
            add(_RawTopic(name=name, passages=[item.passage]))

    links: dict[tuple[str, str, str], Link] = {}

    def link(a: str, b: str, quote: str, n: int, label: str = "") -> None:
        found = relation(a, b, quote, label)
        if found:
            a, b, label = found
            links.setdefault((a, b, label.casefold()),
                             Link(source=a, target=b, label=label, passage=chunks[n].id, quote=quote))

    for item in raw_links:
        a, b = topic_key(item.source), topic_key(item.target)
        if a not in topics or b not in topics or _overlap(a, b):
            continue
        # The quote decides the passage: the model's number can be off.
        order = sorted(range(len(chunks)), key=lambda i: i != item.passage - 1)
        for n in order:
            if quote := find_quote(item.quote, chunks[n].text):
                link(a, b, quote, n, item.label)
                break

    # The model misses many, so topics on the same line are linked here too.
    linked = {frozenset(k[:2]) for k in links}
    for n, chunk in enumerate(chunks):
        for line in chunk.text.splitlines():
            words = _words(line)
            here = [k for k in topics if _in_order(k.split(), words) >= 0]
            for a, b in combinations(here, 2):
                if frozenset((a, b)) not in linked and not _overlap(a, b):
                    link(a, b, line.strip(), n)
    return list(topics.values()), list(links.values())


def merge(parts: list[tuple[list[Topic], list[Link]]]) -> tuple[list[Topic], list[Link]]:
    """One graph from the batches: the same topic in two batches is one node."""
    topics: dict[str, Topic] = {}
    links: dict[tuple[str, str, str], Link] = {}
    for part_topics, part_links in parts:
        for t in part_topics:
            old = topics.get(t.key)
            if old is None:
                topics[t.key] = t.model_copy()
            else:
                old.passages = list(dict.fromkeys([*old.passages, *t.passages]))
        for link in part_links:
            links.setdefault((link.source, link.target, link.label.casefold()), link)
    return list(topics.values()), list(links.values())


# ---------- building ----------

@dataclass
class Build:
    total: int
    running: bool = True
    error: str | None = None
    parts: list = field(default_factory=list)  # one entry per finished batch


# Builds in progress or stopped half way, by source id. In memory: like the
# rate limits, this needs a single server process.
_builds: dict[str, Build] = {}
_build_slot = asyncio.Semaphore(1)


def requests_for(source: Source) -> int:
    return -(-source.chunk_count // BATCH)


class GraphService:
    def __init__(self, sources: SourceRepository, vectors: VectorStore, llm,
                 graph: GraphRepository, pause: float = PAUSE_SECONDS) -> None:
        self.sources = sources
        self.vectors = vectors
        self.llm = llm
        self.graph = graph
        self.pause = pause

    async def _ready(self, owner: str | None) -> list[Source]:
        return [s for s in await self.sources.list(owner) if s.status == "ready"]

    async def overview(self, owner: str | None) -> GraphOverview:
        if not neo4j.is_configured():
            return GraphOverview(configured=False, sources=[])
        built = await self.graph.built()
        out = []
        for s in await self._ready(owner):
            item = SourceGraph(source_id=s.id, doc_name=s.doc_name, requests=requests_for(s))
            if s.id in built:
                item.status, item.built_at, item.done = "ready", built[s.id], item.requests
            if build := _builds.get(s.id):
                item.status = "building" if build.running else "failed"
                item.done, item.error = len(build.parts), build.error
            out.append(item)
        return GraphOverview(configured=True, sources=out)

    async def _source_ids(self, owner: str | None, source_id: str | None) -> list[str]:
        # Only their own sources that exist: a graph left behind by a failed delete stays hidden.
        ids = [s.id for s in await self._ready(owner)]
        if source_id is None:
            return ids
        if source_id not in ids:
            raise NotFound("Source not found.", source_id=source_id)
        return [source_id]

    async def read(self, owner: str | None, source_id: str | None = None) -> Graph:
        return await self.graph.read(await self._source_ids(owner, source_id), MAX_NODES)

    async def behind_answer(self, owner: str | None, passages: list[str], answer: str) -> Graph:
        """The topics in the passages a chat answer cites: those the answer
        names first, then the ones linked to them."""
        own = set(await self._source_ids(owner, None))
        passages = [p for p in passages if p.rpartition(":")[0] in own]
        if not passages:
            return Graph(nodes=[], edges=[], total_nodes=0)
        sources = sorted({p.rpartition(":")[0] for p in passages})
        graph = await self.graph.read(sources, MAX_NODES, passages)
        words = _words(answer)
        for n in graph.nodes:
            n.named = _in_order(n.key.split(), words) >= 0
        named = {n.key for n in graph.nodes if n.named}
        near = {k for e in graph.edges if {e.source, e.target} & named for k in (e.source, e.target)}
        graph.nodes.sort(key=lambda n: (not n.named, n.key not in near))  # else best connected first
        graph.nodes = graph.nodes[:MAX_ANSWER_NODES]
        shown = {n.key for n in graph.nodes}
        graph.edges = [e for e in graph.edges if e.source in shown and e.target in shown]
        return graph

    async def passages(self, owner: str | None, topic: str, other: str | None = None,
                       source_id: str | None = None) -> list[Passage]:
        found = await self.graph.passage_ids(await self._source_ids(owner, source_id), topic, other)
        ids = sorted(found, key=lambda i: (i.rpartition(":")[0], int(i.rpartition(":")[2])))
        return [Passage(id=c.id, label=_label(c), text=c.text, quotes=found[c.id])
                for c in await self.vectors.fetch(ids[:MAX_PASSAGES])]

    async def start(self, owner: str | None, source_id: str) -> Source | None:
        """Check a build may run and mark it as running; None if it already is."""
        source = await self.sources.get(source_id)
        if source is None or source.owner != owner or source.status != "ready":
            raise NotFound("Source not found.", source_id=source_id)
        total = requests_for(source)
        if total > MAX_REQUESTS:
            raise IngestionError(f"This source is too large for a graph: it needs {total} AI "
                                 f"requests, and the limit is {MAX_REQUESTS}.")
        build = _builds.get(source_id)
        if build and build.running:
            return None
        if build and build.total == total:
            build.running, build.error = True, None  # continue where it stopped
        else:
            _builds[source_id] = Build(total=total)
        return source

    async def build(self, source: Source) -> None:
        """Runs in the background after `start`."""
        build = _builds[source.id]
        try:
            async with _build_slot:
                await self._extract(source, build)
                # Everyone's: graphs of sources not in this list are cleared.
                current = await self.sources.everyones_ids()
                if source.id in current:
                    topics, links = merge(build.parts)
                    await self.graph.replace(source.id, topics, links, keep=current)
                    log.info("graph built source=%s topics=%d links=%d", source.id, len(topics),
                             len(links))
            _builds.pop(source.id, None)
        except Exception as exc:
            if not isinstance(exc, ProvenaError):
                log.exception("graph build failed source=%s", source.id)
            build.error = (exc.message if isinstance(exc, ProvenaError)
                           else "Unexpected error while building the graph.")
            build.running = False

    async def _extract(self, source: Source, build: Build) -> None:
        for n in range(len(build.parts), build.total):
            ids = [f"{source.id}:{i}" for i in
                   range(n * BATCH, min((n + 1) * BATCH, source.chunk_count))]
            chunks = await self.vectors.fetch(ids)
            if not chunks:
                raise NotFound("The source's text was not found.", source_id=source.id)
            passages = "\n\n".join(f"[{i}]\n{c.text}" for i, c in enumerate(chunks, start=1))
            raw = await self.llm.complete_json([
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": f"Passages:\n\n{passages}"},
            ], max_tokens=4000)
            part = parse_graph(raw, chunks)
            if part is None:
                # Not worth another request: the other batches still make a graph.
                log.warning("graph batch unreadable source=%s batch=%d", source.id, n)
            build.parts.append(part or ([], []))
            if n + 1 < build.total:
                await asyncio.sleep(self.pause)


def _label(chunk: RetrievedChunk) -> str:
    m = chunk.metadata
    return f"{m.doc_name}, {m.page_name}" if m.page_name else m.doc_name
