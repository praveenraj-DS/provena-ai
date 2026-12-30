import asyncio
from datetime import timedelta

import pytest

from app.core.errors import IngestionError, NotFound
from app.services.ingestion import pipeline
from app.services.ingestion.loaders import Line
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


# ---------- many pages of a website ----------

@pytest.fixture
def no_waiting(monkeypatch):
    monkeypatch.setattr("app.services.ingestion.pipeline.SITE_PAUSE_SECONDS", 0)
    monkeypatch.setattr("app.services.ingestion.pipeline.RETRY_SECONDS", 0)


def fake_site(monkeypatch, answer):
    asked = []

    async def fetch(url):
        asked.append(url)
        return answer(url, asked.count(url))
    monkeypatch.setattr("app.services.ingestion.pipeline.fetch_url", fetch)
    return asked


def test_many_pages_one_bad_page_does_not_stop_the_rest(service, repo, monkeypatch, no_waiting):
    def answer(url, _):
        if url.endswith("3"):
            raise IngestionError("The page returned HTTP 404.", status=404)
        return "Title", [Line("Some text", 1)]
    asked = fake_site(monkeypatch, answer)
    urls = [f"https://acme.test/{n}" for n in range(8)]
    sources = run(service.create_url_sources("a@b.test", [*urls, urls[0]]))
    run(service.process_urls(sources))
    assert sorted(asked) == urls
    assert {s.owner for s in repo.items.values()} == {"a@b.test"}
    assert [s.status for s in repo.items.values()] == [
        "failed" if u.endswith("3") else "ready" for u in urls]


def test_a_busy_site_is_tried_once_more(service, repo, monkeypatch, no_waiting):
    def answer(url, attempt):
        if attempt == 1:
            raise IngestionError("The page returned HTTP 429.", status=429)
        return None, [Line("Some text", 1)]
    asked = fake_site(monkeypatch, answer)
    run(service.process_urls(run(service.create_url_sources(None, ["https://acme.test/"]))))
    assert len(asked) == 2 and [s.status for s in repo.items.values()] == ["ready"]


def test_pages_deleted_while_waiting_are_not_read(service, repo, monkeypatch, no_waiting):
    asked = fake_site(monkeypatch, lambda *_: (None, [Line("Some text", 1)]))
    sources = run(service.create_url_sources(None, ["https://acme.test/1", "https://acme.test/2"]))
    run(repo.delete(sources[0].id))
    run(service.process_urls(sources))
    assert asked == ["https://acme.test/2"]


def test_adding_again_replaces_only_my_failed_pages(service, repo):
    url = "https://acme.test/1"
    for owner in (None, "a@b.test"):
        source = run(service.create_url_source(owner, url))
        run(repo.set_status(source.id, "failed"))
    run(service.create_url_sources(None, [url]))
    assert sorted((s.owner or "", s.status) for s in repo.items.values()) == [
        ("", "processing"), ("a@b.test", "failed")]


def test_a_nearly_empty_web_page_gets_a_note(service, repo, monkeypatch, no_waiting):
    fake_site(monkeypatch, lambda *_: (None, [Line("Loading", 1)]))
    source = run(service.create_url_source(None, "https://acme.test/"))
    run(service.process_url(source))
    assert "JavaScript" in repo.items[source.id].notice


def test_graphs_are_built_after_reading_in_the_order_added(monkeypatch):
    built = []

    class Graphs:
        async def build_new(self, ids):
            built.append([(i, repo.items[i].status) for i in ids])

    async def page(url):
        return "Title", [Line(number=1, text="Some text about " + url)]

    monkeypatch.setattr(pipeline, "fetch_url", page)
    monkeypatch.setattr(pipeline, "SITE_PAUSE_SECONDS", 0)
    repo = FakeSourceRepo()
    service = IngestionService(repo, FakeVectorStore(), graphs=Graphs())

    async def go():
        file = await service.create_file_source(None, "a.txt", b"Hello there")
        await service.process_file(file, b"Hello there")
        pages = await service.create_url_sources(None, ["https://a.test/1", "https://a.test/2"])
        await service.process_urls(pages)
        return file, pages
    file, pages = run(go())
    assert built == [[(file.id, "ready")], [(p.id, "ready") for p in pages]]
