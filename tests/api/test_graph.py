import asyncio

from app.api.deps import get_graph_service
from app.core.errors import DependencyUnavailable
from app.services.graph_service import GraphService
from app.services.ingestion.pipeline import IngestionService
from tests.factories import FakeSourceRepo, FakeVectorStore, make_pdf

BASE = "/api/v1/graph"


def test_graph_needs_sign_in(client):
    for path in ("", "/sources", "/passages?topic=x"):
        assert client.get(BASE + path).status_code == 401
    assert client.post(f"{BASE}/sources/x/build").status_code == 401
    assert client.post(f"{BASE}/answer", json={"passages": ["x:0"]}).status_code == 401


def test_says_so_when_not_set_up(app, client, admin_headers):
    app.dependency_overrides[get_graph_service] = lambda: GraphService(
        FakeSourceRepo(), FakeVectorStore(), None, None)
    assert client.get(f"{BASE}/sources", headers=admin_headers).json() == {
        "configured": False, "sources": [], "auto_limit": 0, "auto_left": 0}


def test_deleting_a_source_works_when_the_graph_database_is_down():
    class Down:
        asked = []

        async def delete_source(self, source_id):
            self.asked.append(source_id)
            raise DependencyUnavailable()

    async def go():
        repo, vectors = FakeSourceRepo(), FakeVectorStore()
        service = IngestionService(repo, vectors, Down())
        pdf = make_pdf([["Annual billing"]])
        s = await service.create_file_source(None, "a.pdf", pdf)
        await service.process_file(s, pdf)
        await service.delete(None, s.id)
        assert repo.items == {} and vectors.chunks == {} and Down.asked == [s.id]
    asyncio.run(go())
