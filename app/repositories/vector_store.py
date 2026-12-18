"""Chunks in Pinecone. The only code that writes to or deletes from the index.

The Pinecone SDK is synchronous, so each call runs in a worker thread to keep
the API responsive. The index uses integrated embeddings: we send the chunk
text in the "text" field and Pinecone embeds it.
"""

import asyncio
from collections.abc import Callable
from typing import Any

from pinecone.exceptions import PineconeException

from app.clients.pinecone import TEXT_FIELD
from app.core.errors import RetrievalError
from app.schemas.sources import Chunk

NAMESPACE = "default"
UPSERT_BATCH = 96    # Pinecone's limit per upsert_records call (integrated embedding)
DELETE_BATCH = 1000  # Pinecone's limit per delete call


def to_record(chunk: Chunk) -> dict[str, Any]:
    """Flatten a chunk into a Pinecone record. Pinecone rejects null metadata."""
    meta = {k: v for k, v in chunk.metadata.model_dump().items() if v is not None}
    return {"_id": chunk.id, TEXT_FIELD: chunk.text, **meta}


class VectorStore:
    def __init__(self, index_factory: Callable[[], Any]) -> None:
        # A factory, not an index, so routes that never touch Pinecone
        # (like listing sources) do not need it to be reachable.
        self._index_factory = index_factory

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
                index.upsert_records(namespace=NAMESPACE, records=records[i:i + UPSERT_BATCH])

        await self._run(work)

    async def delete_source(self, source_id: str) -> int:
        """Delete every chunk of a source (ids start with '<source_id>:')."""

        def work() -> int:
            index = self._index_factory()
            ids = [v.id for page in index.list(prefix=f"{source_id}:", namespace=NAMESPACE)
                   for v in page.vectors]
            for i in range(0, len(ids), DELETE_BATCH):
                index.delete(ids=ids[i:i + DELETE_BATCH], namespace=NAMESPACE)
            return len(ids)

        return await self._run(work)
