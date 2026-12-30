"""Chunks in Pinecone. The only code that writes to or deletes from the index.

The Pinecone SDK is synchronous, so each call runs in a worker thread to keep
the API responsive. The index uses integrated embeddings: we send the chunk
text in the "text" field and Pinecone embeds it.
"""

import asyncio
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from pinecone.exceptions import PineconeException

from app.clients.pinecone import TEXT_FIELD
from app.core.config import get_settings
from app.core.errors import RetrievalError
from app.schemas.chat import RetrievedChunk
from app.schemas.sources import Chunk, ChunkMetadata

UPSERT_BATCH = 96    # Pinecone's limit per upsert_records call (integrated embedding)
DELETE_BATCH = 1000  # Pinecone's limit per delete call


_META_FIELDS = list(ChunkMetadata.model_fields)
_INT_FIELDS = {"page", "line_start", "line_end", "row_id"}


def to_record(chunk: Chunk) -> dict[str, Any]:
    """Flatten a chunk into a Pinecone record. Pinecone rejects null metadata."""
    meta = {k: v for k, v in chunk.metadata.model_dump().items() if v is not None}
    return {"_id": chunk.id, TEXT_FIELD: chunk.text, **meta}


def _to_retrieved(hit: Any) -> RetrievedChunk:
    fields = dict(hit.fields or {})
    text = fields.pop(TEXT_FIELD, "")
    # Pinecone returns every number as a float (page 2 -> 2.0).
    for key in _INT_FIELDS & fields.keys():
        fields[key] = int(fields[key])
    return RetrievedChunk(id=hit.id, score=hit.score, text=text,
                          metadata=ChunkMetadata(**fields))


class VectorStore:
    def __init__(self, index_factory: Callable[[], Any]) -> None:
        # A factory, not an index, so routes that never touch Pinecone
        # (like listing sources) do not need it to be reachable.
        self._index_factory = index_factory
        self._namespace = get_settings().pinecone_namespace

    async def _run(self, fn: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(fn)
        except PineconeException as exc:
            raise RetrievalError("Pinecone request failed.", service="pinecone") from exc

    async def upsert(self, chunks: list[Chunk]) -> None:
        records = [to_record(c) for c in chunks]

        def work() -> None:
            index = self._index_factory()
            for i in range(0, len(records), UPSERT_BATCH):
                index.upsert_records(namespace=self._namespace, records=records[i:i + UPSERT_BATCH])

        await self._run(work)

    async def search(self, query: str, top_k: int = 5,
                     source_ids: list[str] | None = None) -> list[RetrievedChunk]:
        """The chunks most similar to the query, best first; optionally only
        from the given sources."""
        q: dict[str, Any] = {"top_k": top_k, "inputs": {TEXT_FIELD: query}}
        if source_ids is not None and not source_ids:
            return []  # nothing to search in; without a filter it would be everything
        if source_ids:
            q["filter"] = {"source_id": {"$in": list(source_ids)}}

        def work():
            return self._index_factory().search(
                namespace=self._namespace, query=q, fields=[TEXT_FIELD, *_META_FIELDS],
            )

        res = await self._run(work)
        return [_to_retrieved(hit) for hit in res.result.hits]

    async def fetch(self, ids: list[str]) -> list[RetrievedChunk]:
        """Chunks by id, in the order asked; ids that don't exist are skipped."""
        if not ids:
            return []

        def work():
            return self._index_factory().fetch(ids=list(ids), namespace=self._namespace)

        res = await self._run(work)
        found = []
        for chunk_id in ids:
            vec = res.vectors.get(chunk_id)
            if vec is not None:
                hit = SimpleNamespace(id=chunk_id, score=0.0, fields=vec.metadata or {})
                found.append(_to_retrieved(hit))
        return found

    async def delete_source(self, source_id: str) -> int:
        """Delete every chunk of a source (ids start with '<source_id>:')."""

        def work() -> int:
            index = self._index_factory()
            ids = [v.id for page in index.list(prefix=f"{source_id}:", namespace=self._namespace)
                   for v in page.vectors]
            for i in range(0, len(ids), DELETE_BATCH):
                index.delete(ids=ids[i:i + DELETE_BATCH], namespace=self._namespace)
            return len(ids)

        return await self._run(work)
