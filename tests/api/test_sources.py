import pytest

from app.api.deps import get_ingestion_service
from app.services.ingestion.pipeline import IngestionService
from tests.factories import FakeSourceRepo, FakeVectorStore, make_pdf

BASE = "/api/v1/sources"


@pytest.fixture
def fakes(app):
    repo, vectors = FakeSourceRepo(), FakeVectorStore()
    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(repo, vectors)
    yield repo, vectors
    app.dependency_overrides.clear()


def upload(client, headers, name, data):
    return client.post(f"{BASE}/upload", headers=headers, files={"file": (name, data)})


def test_sources_require_admin_key(client, fakes):
    assert client.get(BASE).status_code == 401
    assert upload(client, {}, "a.csv", b"a\n1\n").status_code == 401
    assert client.delete(f"{BASE}/x").status_code == 401


def test_upload_returns_202_then_becomes_ready(client, admin_headers, fakes):
    r = upload(client, admin_headers, "products.csv", b"name,price\nPro,20\nTeam,50\n")
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "processing" and body["source_type"] == "csv"

    # TestClient runs background tasks before returning, so it is done now.
    done = client.get(f"{BASE}/{body['id']}", headers=admin_headers).json()
    assert (done["status"], done["chunk_count"]) == ("ready", 2)


def test_upload_pdf_chunks_cite_page(client, admin_headers, fakes):
    _, vectors = fakes
    r = upload(client, admin_headers, "pricing.pdf", make_pdf([["Hi"], ["Annual billing"]]))
    sid = r.json()["id"]
    pages = sorted(vectors.chunks[i].metadata.page for i in vectors.ids_for(sid))
    assert pages == [1, 2]


def test_upload_unsupported_type_is_422(client, admin_headers, fakes):
    r = upload(client, admin_headers, "notes.zip", b"hello")
    assert r.status_code == 422
    assert r.json()["error"] == "ingestion_failed"


def test_upload_unreadable_file_ends_failed(client, admin_headers, fakes):
    sid = upload(client, admin_headers, "bad.pdf", b"garbage").json()["id"]
    done = client.get(f"{BASE}/{sid}", headers=admin_headers).json()
    assert done["status"] == "failed" and done["error"] == "The PDF could not be read."


def test_list_newest_first(client, admin_headers, fakes):
    a = upload(client, admin_headers, "a.csv", b"x\n1\n").json()["id"]
    b = upload(client, admin_headers, "b.csv", b"x\n1\n").json()["id"]
    ids = [s["id"] for s in client.get(BASE, headers=admin_headers).json()]
    assert ids == [b, a]


def test_url_source_validates_url(client, admin_headers, fakes):
    r = client.post(f"{BASE}/url", headers=admin_headers, json={"url": "not a url"})
    assert r.status_code == 422


def test_url_source_accepted(client, admin_headers, fakes, monkeypatch):
    from app.services.ingestion import pipeline
    from app.services.ingestion.loaders import Line

    async def fake_fetch(url):
        return "FAQ", [Line("Refunds within 30 days", 1)]
    monkeypatch.setattr(pipeline, "fetch_url", fake_fetch)

    r = client.post(f"{BASE}/url", headers=admin_headers, json={"url": "https://acme.test/faq"})
    assert r.status_code == 202 and r.json()["source_type"] == "web"
    done = client.get(f"{BASE}/{r.json()['id']}", headers=admin_headers).json()
    assert (done["status"], done["chunk_count"]) == ("ready", 1)


def test_delete_then_404(client, admin_headers, fakes):
    _, vectors = fakes
    sid = upload(client, admin_headers, "a.csv", b"x\n1\n").json()["id"]
    assert client.delete(f"{BASE}/{sid}", headers=admin_headers).status_code == 204
    assert vectors.ids_for(sid) == []
    r = client.get(f"{BASE}/{sid}", headers=admin_headers)
    assert r.status_code == 404 and r.json()["error"] == "not_found"


def test_site_routes_need_a_sign_in(client, fakes):
    assert client.post(f"{BASE}/site", json={"url": "https://acme.test"}).status_code == 401
    assert client.post(f"{BASE}/urls", json={"urls": ["https://acme.test"]}).status_code == 401


def test_list_a_site_then_add_its_pages(client, admin_headers, fakes, monkeypatch):
    from app.api.v1 import sources
    from app.schemas.sources import SitePages
    from app.services.ingestion import pipeline
    from app.services.ingestion.loaders import Line

    async def fake_find(url):
        return SitePages(host="acme.test", pages=[url, url + "faq"], total=2)

    async def fake_fetch(url):
        return "FAQ", [Line("Refunds within 30 days", 1)]
    monkeypatch.setattr(sources, "find_pages", fake_find)
    monkeypatch.setattr(pipeline, "fetch_url", fake_fetch)
    monkeypatch.setattr(pipeline, "SITE_PAUSE_SECONDS", 0)

    found = client.post(f"{BASE}/site", headers=admin_headers, json={"url": "https://acme.test"})
    assert found.json() == {"host": "acme.test", "total": 2,
                            "pages": ["https://acme.test/", "https://acme.test/faq"]}
    assert client.get(BASE, headers=admin_headers).json() == []  # only listed so far

    r = client.post(f"{BASE}/urls", headers=admin_headers, json={"urls": found.json()["pages"]})
    assert r.status_code == 202 and len(r.json()) == 2
    done = client.get(BASE, headers=admin_headers).json()
    assert [s["status"] for s in done] == ["ready", "ready"]


def test_adding_pages_checks_the_list(client, admin_headers, fakes):
    for urls in ([], ["not a url"], [f"https://acme.test/{n}" for n in range(251)]):
        r = client.post(f"{BASE}/urls", headers=admin_headers, json={"urls": urls})
        assert r.status_code == 422


def test_long_addresses_of_a_big_site_fit(client, admin_headers, fakes):
    urls = [f"https://acme.test/{n}/{'%e0%b0%aa' * 40}" for n in range(250)]
    r = client.post(f"{BASE}/urls", json={"urls": urls})  # refused for the sign-in, not the size
    assert r.status_code == 401
