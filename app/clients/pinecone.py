"""Pinecone connection.

The index uses Pinecone's integrated embedding model: we send plain text in
the "text" field and Pinecone embeds it, so no separate embedding key is
needed. Create the index once with:  python -m scripts.init_pinecone
"""

from functools import lru_cache

from pinecone import Pinecone
from pinecone.exceptions import PineconeException

from app.core.config import Settings, get_settings
from app.core.errors import DependencyUnavailable

# Chunk text goes in this record field; Pinecone embeds it.
TEXT_FIELD = "text"


@lru_cache
def get_pinecone() -> Pinecone:
    settings = get_settings()
    return Pinecone(api_key=settings.pinecone_api_key.get_secret_value())


def ensure_index(settings: Settings) -> bool:
    """Create the index if it does not exist. Returns True if it was created."""
    pc = get_pinecone()
    if pc.has_index(settings.pinecone_index):
        return False
    pc.create_index_for_model(
        name=settings.pinecone_index,
        cloud=settings.pinecone_cloud,
        region=settings.pinecone_region,
        embed={"model": settings.pinecone_embed_model, "field_map": {"text": TEXT_FIELD}},
    )
    return True


@lru_cache
def get_index():
    """Handle to the app's index. Not cached when it fails, so a retry works."""
    settings = get_settings()
    try:
        pc = get_pinecone()
        if not pc.has_index(settings.pinecone_index):
            raise DependencyUnavailable(
                f"Pinecone index '{settings.pinecone_index}' does not exist. "
                "Run: python -m scripts.init_pinecone",
                service="pinecone",
            )
        return pc.Index(settings.pinecone_index)
    except PineconeException as exc:
        raise DependencyUnavailable("Pinecone is not reachable.", service="pinecone") from exc
