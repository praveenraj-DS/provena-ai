import asyncio
from datetime import timedelta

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
    s = run(service.create_file_source(None, "pricing.pdf", PDF))
    assert (s.status, s.source_type, s.chunk_count) == ("processing", "pdf", 0)
    assert repo.items[s.id] == s


@pytest.mark.parametrize("name,data,msg", [
    ("a.pdf", b"", "empty"),
    ("a.pdf", b"x" * (MAX_FILE_BYTES + 1), "10 MB"),
    ("a.zip", b"hello", "Supported files"),
])
def test_create_rejects_bad_files(service, repo, name, data, msg):
    with pytest.raises(IngestionError, match=msg):
        run(service.create_file_source(None, name, data))
    assert repo.items == {}


def test_process_success_marks_ready_and_stores_chunks(service, repo, vectors):
    s = run(service.create_file_source(None, "pricing.pdf", PDF))
    run(service.process_file(s, PDF))
    done = repo.items[s.id]
    assert (done.status, done.chunk_count, done.error) == ("ready", 1, None)
    [c] = [vectors.chunks[i] for i in vectors.ids_for(s.id)]
    assert c.metadata.page == 1 and "Annual billing" in c.text


def test_process_bad_content_marks_failed(service, repo, vectors):
    s = run(service.create_file_source(None, "scan.pdf", b"garbage"))
    run(service.process_file(s, b"garbage"))
    failed = repo.items[s.id]
    assert failed.status == "failed"
    assert failed.error == "The PDF could not be read."
    assert vectors.ids_for(s.id) == []


def test_process_storage_error_marks_failed(repo):
    service = IngestionService(repo, FakeVectorStore(fail_upsert=True))
    s = run(service.create_file_source(None, "pricing.pdf", PDF))
    run(service.process_file(s, PDF))
    assert repo.items[s.id].status == "failed"
    assert repo.items[s.id].error == "Pinecone request failed."


def test_unexpected_error_hides_details(service, repo, monkeypatch):
    s = run(service.create_file_source(None, "pricing.pdf", PDF))
    import app.services.ingestion.pipeline as pipeline

    def explode(*a, **k):
        raise RuntimeError("internal detail")
    monkeypatch.setattr(pipeline, "chunk_lines", explode)
    run(service.process_file(s, PDF))
    assert repo.items[s.id].error == "Unexpected error while processing."


def test_same_name_replaces_old_source_and_chunks(service, repo, vectors):
    old = run(service.create_file_source(None, "pricing.pdf", PDF))
    run(service.process_file(old, PDF))
    new = run(service.create_file_source(None, "pricing.pdf", PDF))
    assert vectors.ids_for(old.id)  # still answering until the new copy is in
    run(service.process_file(new, PDF))
    assert list(repo.items) == [new.id] and vectors.ids_for(new.id)
    assert vectors.ids_for(old.id) == []


def test_url_source_is_web_with_url(service):
    s = run(service.create_url_source(None, "https://acme.test/faq"))
    assert (s.source_type, s.url, s.doc_name) == ("web", "https://acme.test/faq",
                                                  "https://acme.test/faq")


def test_delete_removes_record_and_chunks(service, repo, vectors):
    s = run(service.create_file_source(None, "pricing.pdf", PDF))
    run(service.process_file(s, PDF))
    run(service.delete(None, s.id))
    assert repo.items == {} and vectors.chunks == {}


def test_get_and_delete_missing_raise_not_found(service):
    with pytest.raises(NotFound):
        run(service.get(None, "nope"))
    with pytest.raises(NotFound):
        run(service.delete(None, "nope"))


def test_failed_reupload_keeps_the_old_copy(service, repo, vectors):
    old = run(service.create_file_source(None, "pricing.pdf", PDF))
    run(service.process_file(old, PDF))
    for _ in range(2):  # a second bad try does not pile up failed entries
        bad = run(service.create_file_source(None, "pricing.pdf", b"garbage"))
        run(service.process_file(bad, b"garbage"))
    assert {s.status for s in repo.items.values()} == {"ready", "failed"}
    assert set(repo.items) == {old.id, bad.id} and vectors.ids_for(old.id)


def test_deleting_while_processing_leaves_no_chunks(service, repo, vectors):
    s = run(service.create_file_source(None, "pricing.pdf", PDF))
    run(service.delete(None, s.id))  # the background work is still to finish
    run(service.process_file(s, PDF))
    assert repo.items == {} and vectors.chunks == {}


def test_older_upload_finishing_last_does_not_remove_the_newer(service, repo, vectors):
    first = run(service.create_file_source(None, "pricing.pdf", PDF))
    second = run(service.create_file_source(None, "pricing.pdf", PDF))
    second = second.model_copy(update={"created_at": first.created_at + timedelta(seconds=1)})
    repo.items[second.id] = second
    run(service.process_file(second, PDF))
    run(service.process_file(first, PDF))
    assert list(repo.items) == [second.id]
    assert vectors.ids_for(first.id) == [] and vectors.ids_for(second.id)
