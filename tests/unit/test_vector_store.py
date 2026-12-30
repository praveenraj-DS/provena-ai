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


def test_fetch_returns_chunks_in_order_and_skips_missing():
    meta = {"text": "Week 16 topics", "doc_name": "r.pdf", "source_type": "pdf",
            "source_id": "r", "page": 9.0, "line_start": 18.0, "line_end": 27.0}

    class Index:
        def fetch(self, ids, namespace):
            self.ids = ids
            return SimpleNamespace(vectors={"r:26": SimpleNamespace(metadata=meta)})

    index = Index()
    got = asyncio.run(VectorStore(lambda: index).fetch(["r:25", "r:26"]))
    assert index.ids == ["r:25", "r:26"]
    assert [(c.id, c.text, c.metadata.page) for c in got] == [("r:26", "Week 16 topics", 9)]


def test_fetch_with_no_ids_skips_the_call():
    assert asyncio.run(VectorStore(lambda: None).fetch([])) == []


def test_an_empty_selection_finds_nothing_instead_of_everything():
    assert asyncio.run(VectorStore(lambda: None).search("q", source_ids=[])) == []
