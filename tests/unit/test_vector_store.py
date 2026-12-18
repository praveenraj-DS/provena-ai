import asyncio
from types import SimpleNamespace

from app.repositories.vector_store import VectorStore


class FakeIndex:
    def search(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(result=SimpleNamespace(hits=[]))


def test_search_filters_by_source_ids():
    index = FakeIndex()
    asyncio.run(VectorStore(lambda: index).search("q", 3, source_ids=["a", "b"]))
    assert index.kwargs["query"]["filter"] == {"source_id": {"$in": ["a", "b"]}}
    assert index.kwargs["query"]["top_k"] == 3


def test_search_without_selection_has_no_filter():
    index = FakeIndex()
    asyncio.run(VectorStore(lambda: index).search("q"))
    assert "filter" not in index.kwargs["query"]
