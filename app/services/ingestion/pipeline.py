"""Ingestion: turn an upload or URL into searchable, citable chunks.

Two steps, so the API can answer quickly:
1. create_*_source  - validate, save status "processing".
2. process_*        - runs in the background: load -> chunk -> store,
                      then set status "ready" (with chunk count) or "failed".

An older copy with the same name stays searchable until the new one is stored,
so a broken re-upload never loses what the assistant already knew.
"""

import asyncio
import logging
import uuid

from app.core.errors import IngestionError, NotFound, ProvenaError
from app.repositories.source_repo import SourceRepository
from app.repositories.vector_store import VectorStore
from app.schemas.sources import Source
from app.services.ingestion.chunker import chunk_lines
from app.services.ingestion.loaders import FILE_LOADERS, Line, fetch_url, file_type

log = logging.getLogger(__name__)

MAX_FILE_BYTES = 10 * 1024 * 1024

# One file is parsed at a time: several big scans at once would run a small
# server out of memory. The others wait with status "processing".
_parse_slot = asyncio.Semaphore(1)

# Below this much text in a whole document, warn that content may be missing.
LOW_TEXT_CHARS = 200

# Pages of one website read at the same time, and the pause after each: quick
# enough for a few hundred, without straining a small shop's server.
SITE_PAGES_AT_ONCE = 3
SITE_PAUSE_SECONDS = 0.3
RETRY_SECONDS = 10  # when a site says it is too busy
_BUSY = {429, 502, 503, 504}

OCR_NOTICE = "Some text was read from images (OCR) and may contain mistakes."
LOW_TEXT_NOTICE = ("Very little text was found. If this file is mostly pictures or "
                   "scans, some of its content can't be searched.")
LOW_TEXT_WEB_NOTICE = ("Very little text was found. This page may load its content with "
                       "JavaScript, which can't be read here.")


def notice_for(lines: list[Line], source_type: str) -> str | None:
    """A note for the owner when the text may be incomplete or imperfect."""
    if any(line.ocr for line in lines):
        return OCR_NOTICE
    if source_type in ("pdf", "pptx") and sum(len(line.text) for line in lines) < LOW_TEXT_CHARS:
        return LOW_TEXT_NOTICE
    if source_type == "web" and sum(len(line.text) for line in lines) < LOW_TEXT_CHARS:
        return LOW_TEXT_WEB_NOTICE
    return None


class IngestionService:
    def __init__(self, sources: SourceRepository, vectors: VectorStore, graph=None,
                 graphs=None) -> None:
        self.sources = sources
        self.vectors = vectors
        self.graph = graph  # GraphRepository, or None when Neo4j is not set up
        self.graphs = graphs  # GraphService, to build the graph of what was added; or None

    # ---------- step 1: create ----------

    async def create_file_source(self, owner: str | None, filename: str, data: bytes) -> Source:
        source_type = file_type(filename)
        if not data:
            raise IngestionError("The file is empty.", doc_name=filename)
        if len(data) > MAX_FILE_BYTES:
            raise IngestionError("The file is larger than 10 MB.", doc_name=filename)
        await self._remove_failed(owner, filename)
        source = Source(id=uuid.uuid4().hex, owner=owner, doc_name=filename, source_type=source_type)
        await self.sources.insert(source)
        return source

    async def create_url_source(self, owner: str | None, url: str) -> Source:
        await self._remove_failed(owner, url)
        source = Source(id=uuid.uuid4().hex, owner=owner, doc_name=url, source_type="web",
                        url=url)
        await self.sources.insert(source)
        return source

    async def create_url_sources(self, owner: str | None, urls: list[str]) -> list[Source]:
        """Many pages at once, in few database calls: they may be hundreds."""
        urls = list(dict.fromkeys(urls))
        for old in await self.sources.failed(owner, urls):
            await self.sources.delete(old.id)  # failed ones have no chunks
        sources = [Source(id=uuid.uuid4().hex, owner=owner, doc_name=url, source_type="web",
                          url=url) for url in urls]
        await self.sources.insert_many(sources)
        return sources

    async def _remove_failed(self, owner: str | None, doc_name: str) -> None:
        """Trying again clears earlier failed attempts from the list."""
        for old in await self.sources.find_by_name(owner, doc_name):
            if old.status == "failed":
                await self.delete(owner, old.id)

    async def _remove_older(self, source: Source) -> None:
        """The new copy is stored: remove the older ones with the same name."""
        for old in await self.sources.find_by_name(source.owner, source.doc_name):
            if old.id != source.id and old.created_at <= source.created_at:
                try:
                    await self.delete(source.owner, old.id)
                except Exception:  # the new copy is fine; the old can be deleted by hand
                    log.warning("could not remove older copy source=%s", old.id)

    # ---------- step 2: process (background) ----------

    async def process_file(self, source: Source, data: bytes) -> None:
        loader = FILE_LOADERS[source.source_type]

        async def load() -> tuple[None, list[Line]]:
            # Parsing is CPU work; keep it off the event loop.
            async with _parse_slot:
                return None, await asyncio.to_thread(loader, data, source.doc_name)

        await self._process(source, load)
        await self._build_graphs([source])

    async def process_url(self, source: Source) -> None:
        await self._read_url(source)
        await self._build_graphs([source])

    async def _build_graphs(self, sources: list[Source]) -> None:
        """Last, so nobody waits for it: the sources can be searched already."""
        if self.graphs is not None:
            await self.graphs.build_new([s.id for s in sources])

    async def _read_url(self, source: Source) -> None:
        async def load() -> tuple[str | None, list[Line]]:
            try:
                return await fetch_url(source.url)
            except IngestionError as exc:
                if exc.details.get("status") not in _BUSY:
                    raise
            await asyncio.sleep(RETRY_SECONDS)
            return await fetch_url(source.url)

        await self._process(source, load)

    async def process_urls(self, sources: list[Source]) -> None:
        """Read many pages of a website, a few at a time."""
        waiting = iter(sources)

        async def worker() -> None:
            for source in waiting:  # shared: each page goes to one worker
                try:
                    if await self.sources.get(source.id) is None:
                        continue  # deleted while it waited
                    await self._read_url(source)
                except Exception:  # e.g. the database: the other pages may still work
                    log.exception("could not process source=%s", source.id)
                await asyncio.sleep(SITE_PAUSE_SECONDS)

        await asyncio.gather(*(worker() for _ in range(SITE_PAGES_AT_ONCE)))
        await self._build_graphs(sources)

    async def _process(self, source: Source, load) -> None:
        try:
            title, lines = await load()
            chunks = chunk_lines(
                lines,
                source_id=source.id,
                doc_name=source.doc_name,
                source_type=source.source_type,
                url=source.url,
                title=title,
            )
            await self.vectors.upsert(chunks)
            if await self.sources.get(source.id) is None:
                return await self._discard(source.id)
            await self._remove_older(source)
            notice = notice_for(lines, source.source_type)
            if not await self.sources.set_status(source.id, "ready", chunk_count=len(chunks),
                                                 notice=notice):
                return await self._discard(source.id)
            log.info("ingested source=%s chunks=%d ocr_lines=%d", source.id, len(chunks),
                     sum(1 for line in lines if line.ocr))
        except Exception as exc:
            message = exc.message if isinstance(exc, ProvenaError) else "Unexpected error while processing."
            if not isinstance(exc, ProvenaError):
                log.exception("ingestion failed source=%s", source.id)
            else:
                log.warning("ingestion failed source=%s: %s", source.id, message)
            await self._cleanup_chunks(source.id)
            await self.sources.set_status(source.id, "failed", error=message)

    async def _discard(self, source_id: str) -> None:
        """The source was deleted while it was processing: leave nothing behind,
        or chat would keep answering from a document nobody can see or delete."""
        log.info("source=%s was deleted while processing", source_id)
        await self._cleanup_chunks(source_id)

    async def _cleanup_chunks(self, source_id: str) -> None:
        try:
            await self.vectors.delete_source(source_id)
        except Exception:  # best effort; the failure itself is already recorded
            log.warning("could not remove partial chunks for source=%s", source_id)

    # ---------- read / delete ----------

    async def get(self, owner: str | None, source_id: str) -> Source:
        source = await self.sources.get(source_id)
        # Someone else's source looks exactly like one that does not exist.
        if source is None or source.owner != owner:
            raise NotFound("Source not found.", source_id=source_id)
        return source

    async def list(self, owner: str | None) -> list[Source]:
        return await self.sources.list(owner)

    async def delete(self, owner: str | None, source_id: str) -> None:
        await self.get(owner, source_id)  # 404 if missing or not theirs
        await self.vectors.delete_source(source_id)
        await self.sources.delete(source_id)
        if self.graph is not None:
            try:
                await self.graph.delete_source(source_id)
            except ProvenaError:
                # Hidden from the console already, and cleared by the next build.
                log.warning("could not remove the graph of source=%s", source_id)
