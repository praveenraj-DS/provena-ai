"""Ingestion: turn an upload or URL into searchable, citable chunks.

Two steps, so the API can answer quickly:
1. create_*_source  - validate, replace an older copy, save status "processing".
2. process_*        - runs in the background: load -> chunk -> store,
                      then set status "ready" (with chunk count) or "failed".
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

# Below this much text in a whole document, warn that content may be missing.
LOW_TEXT_CHARS = 200

OCR_NOTICE = "Some text was read from images (OCR) and may contain mistakes."
LOW_TEXT_NOTICE = ("Very little text was found. If this file is mostly pictures or "
                   "scans, some of its content can't be searched.")


def notice_for(lines: list[Line], source_type: str) -> str | None:
    """A note for the owner when the text may be incomplete or imperfect."""
    if any(line.ocr for line in lines):
        return OCR_NOTICE
    if source_type == "pdf" and sum(len(line.text) for line in lines) < LOW_TEXT_CHARS:
        return LOW_TEXT_NOTICE
    return None


class IngestionService:
    def __init__(self, sources: SourceRepository, vectors: VectorStore) -> None:
        self.sources = sources
        self.vectors = vectors

    # ---------- step 1: create ----------

    async def create_file_source(self, filename: str, data: bytes) -> Source:
        source_type = file_type(filename)
        if not data:
            raise IngestionError("The file is empty.", doc_name=filename)
        if len(data) > MAX_FILE_BYTES:
            raise IngestionError("The file is larger than 10 MB.", doc_name=filename)
        await self._replace_existing(filename)
        source = Source(id=uuid.uuid4().hex, doc_name=filename, source_type=source_type)
        await self.sources.insert(source)
        return source

    async def create_url_source(self, url: str) -> Source:
        await self._replace_existing(url)
        source = Source(id=uuid.uuid4().hex, doc_name=url, source_type="web", url=url)
        await self.sources.insert(source)
        return source

    async def _replace_existing(self, doc_name: str) -> None:
        """A new upload with the same name replaces the old one entirely."""
        for old in await self.sources.find_by_name(doc_name):
            await self.delete(old.id)

    # ---------- step 2: process (background) ----------

    async def process_file(self, source: Source, data: bytes) -> None:
        loader = FILE_LOADERS[source.source_type]

        async def load() -> list[Line]:
            # Parsing is CPU work; keep it off the event loop.
            return await asyncio.to_thread(loader, data, source.doc_name)

        await self._process(source, load)

    async def process_url(self, source: Source) -> None:
        async def load() -> list[Line]:
            _title, lines = await fetch_url(source.url)
            return lines

        await self._process(source, load)

    async def _process(self, source: Source, load) -> None:
        try:
            lines = await load()
            chunks = chunk_lines(
                lines,
                source_id=source.id,
                doc_name=source.doc_name,
                source_type=source.source_type,
                url=source.url,
            )
            await self.vectors.upsert(chunks)
            notice = notice_for(lines, source.source_type)
            await self.sources.set_status(source.id, "ready", chunk_count=len(chunks),
                                          notice=notice)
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

    async def _cleanup_chunks(self, source_id: str) -> None:
        try:
            await self.vectors.delete_source(source_id)
        except Exception:  # best effort; the failure itself is already recorded
            log.warning("could not remove partial chunks for source=%s", source_id)

    # ---------- read / delete ----------

    async def get(self, source_id: str) -> Source:
        source = await self.sources.get(source_id)
        if source is None:
            raise NotFound("Source not found.", source_id=source_id)
        return source

    async def list(self) -> list[Source]:
        return await self.sources.list()

    async def delete(self, source_id: str) -> None:
        await self.get(source_id)  # 404 if missing
        await self.vectors.delete_source(source_id)
        await self.sources.delete(source_id)
