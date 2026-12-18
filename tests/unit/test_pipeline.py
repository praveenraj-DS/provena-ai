import asyncio

import pytest

from app.core.errors import IngestionError, NotFound
from app.services.ingestion.pipeline import MAX_FILE_BYTES, IngestionService
from tests.factories import FakeSourceRepo, FakeVectorStore, make_pdf


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def repo():
    return FakeSourceRepo()


@pytest.fixture
def vectors():
    return FakeVectorStore()


@pytest.fixture
def service(repo, vectors):
    return IngestionService(repo, vectors)


PDF = make_pdf([["Annual billing is available."]])


def test_create_saves_processing_source(service, repo):
    s = run(service.create_file_source("pricing.pdf", PDF))
    assert (s.status, s.source_type, s.chunk_count) == ("processing", "pdf", 0)
    assert repo.items[s.id] == s


@pytest.mark.parametrize("name,data,msg", [
    ("a.pdf", b"", "empty"),
    ("a.pdf", b"x" * (MAX_FILE_BYTES + 1), "10 MB"),
    ("a.txt", b"hello", "Supported files"),
])
def test_create_rejects_bad_files(service, repo, name, data, msg):
    with pytest.raises(IngestionError, match=msg):
        run(service.create_file_source(name, data))
    assert repo.items == {}


def test_process_success_marks_ready_and_stores_chunks(service, repo, vectors):
    s = run(service.create_file_source("pricing.pdf", PDF))
    run(service.process_file(s, PDF))
    done = repo.items[s.id]
    assert (done.status, done.chunk_count, done.error) == ("ready", 1, None)
    [c] = [vectors.chunks[i] for i in vectors.ids_for(s.id)]
    assert c.metadata.page == 1 and "Annual billing" in c.text


def test_process_bad_content_marks_failed(service, repo, vectors):
    s = run(service.create_file_source("scan.pdf", b"garbage"))
    run(service.process_file(s, b"garbage"))
    failed = repo.items[s.id]
    assert failed.status == "failed"
    assert failed.error == "The PDF could not be read."
    assert vectors.ids_for(s.id) == []


def test_process_storage_error_marks_failed(repo):
    service = IngestionService(repo, FakeVectorStore(fail_upsert=True))
    s = run(service.create_file_source("pricing.pdf", PDF))
    run(service.process_file(s, PDF))
    assert repo.items[s.id].status == "failed"
    assert repo.items[s.id].error == "Pinecone request failed."


def test_unexpected_error_hides_details(service, repo, monkeypatch):
    s = run(service.create_file_source("pricing.pdf", PDF))
    import app.services.ingestion.pipeline as pipeline

    def explode(*a, **k):
        raise RuntimeError("internal detail")
    monkeypatch.setattr(pipeline, "chunk_lines", explode)
    run(service.process_file(s, PDF))
    assert repo.items[s.id].error == "Unexpected error while processing."


def test_same_name_replaces_old_source_and_chunks(service, repo, vectors):
    old = run(service.create_file_source("pricing.pdf", PDF))
    run(service.process_file(old, PDF))
    new = run(service.create_file_source("pricing.pdf", PDF))
    assert list(repo.items) == [new.id]
    assert vectors.ids_for(old.id) == []


def test_url_source_is_web_with_url(service):
    s = run(service.create_url_source("https://acme.test/faq"))
    assert (s.source_type, s.url, s.doc_name) == ("web", "https://acme.test/faq",
                                                  "https://acme.test/faq")


def test_delete_removes_record_and_chunks(service, repo, vectors):
    s = run(service.create_file_source("pricing.pdf", PDF))
    run(service.process_file(s, PDF))
    run(service.delete(s.id))
    assert repo.items == {} and vectors.chunks == {}


def test_get_and_delete_missing_raise_not_found(service):
    with pytest.raises(NotFound):
        run(service.get("nope"))
    with pytest.raises(NotFound):
        run(service.delete("nope"))
