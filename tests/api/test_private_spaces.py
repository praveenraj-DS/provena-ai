"""Two people signed in to the same server must never reach each other's data."""

import pytest
from fastapi import Response
from fastapi.testclient import TestClient

from app.api.deps import (get_answer_service, get_chat_repository, get_chat_service, get_graph_service,
                          get_ingestion_service, get_lead_service, get_settings_repository, get_usage_repository)
from app.clients import neo4j
from app.core import session
from app.core.config import get_settings
from app.schemas.chat import RetrievedChunk
from app.schemas.graph import Graph
from app.services.answer_service import AnswerService
from app.services.chat_service import ChatService
from app.services.graph_service import GraphService
from app.services.ingestion.pipeline import IngestionService
from app.services.lead_service import LeadService
from tests.factories import (FakeChatRepo, FakeLeadRepo, FakeMissingRepo, FakeQuickRepo, FakeSettingsRepo,
                             FakeSourceRepo, FakeUsage, FakeVectorStore)
from tests.unit.test_chat_service import FakeLLM, ok

MAIN, ANA, BEN = "main@gmail.com", "ana@gmail.com", "ben@gmail.com"
SOURCES, CHAT, LEADS, GRAPH = (f"/api/v1/{p}" for p in ("sources", "chat", "leads", "graph"))


class Vectors(FakeVectorStore):
    """Search over what was uploaded, with the real filter's behaviour: None is everything."""

    async def search(self, query, top_k=5, source_ids=None):
        return [RetrievedChunk(score=0.9, **c.model_dump()) for c in self.chunks.values()
                if source_ids is None or c.metadata.source_id in source_ids][:top_k]

    async def fetch(self, ids):
        return [RetrievedChunk(score=0, **self.chunks[i].model_dump()) for i in ids if i in self.chunks]


class GraphRepo:
    def __init__(self):
        self.asked = []

    async def built(self):
        return {}

    async def read(self, source_ids, limit, passages=None):
        self.asked = source_ids
        return Graph(nodes=[], edges=[], total_nodes=0)

    async def passage_ids(self, source_ids, topic, other=None):
        self.asked = source_ids
        return {}


@pytest.fixture
def world(app, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "google_client_id", "id")
    monkeypatch.setattr(settings, "admin_emails", [MAIN, ANA, BEN])
    monkeypatch.setattr(neo4j, "is_configured", lambda: True)
    repo, vectors, graph, leads = FakeSourceRepo(), Vectors(), GraphRepo(), FakeLeadRepo()
    chats, quick, missing, styles = FakeChatRepo(), FakeQuickRepo(), FakeMissingRepo(), FakeSettingsRepo()
    usage = FakeUsage()
    llm = FakeLLM(*[ok("It is in the document.")] * 20)
    app.dependency_overrides.update({
        get_ingestion_service: lambda: IngestionService(repo, vectors),
        get_chat_service: lambda: ChatService(vectors, llm, repo, quick, styles),
        get_chat_repository: lambda: chats,
        get_usage_repository: lambda: usage,
        get_answer_service: lambda: AnswerService(missing, quick, vectors),
        get_settings_repository: lambda: styles,
        get_lead_service: lambda: LeadService(leads),
        get_graph_service: lambda: GraphService(repo, vectors, llm, graph)})

    def as_(email):
        response = Response()
        session.start_session(response, session.SessionUser(email=email, name="x"), settings)
        client = TestClient(app)
        client.cookies.set(session.COOKIE, response.headers["set-cookie"].split("=", 1)[1].split(";")[0])
        return client
    as_.repo, as_.graph, as_.llm = repo, graph, llm
    yield as_
    app.dependency_overrides.clear()


def upload(client, name="prices.csv", data=b"plan,price\nPro,49\n"):
    r = client.post(f"{SOURCES}/upload", files={"file": (name, data)})
    assert r.status_code == 202
    return r.json()["id"]


def names(client):
    return [s["doc_name"] for s in client.get(SOURCES).json()]


def test_each_person_lists_only_their_own_documents(world):
    ana, ben = world(ANA), world(BEN)
    upload(ana, "ana.csv")
    upload(ben, "ben.csv")
    assert (names(ana), names(ben), names(world(MAIN))) == (["ana.csv"], ["ben.csv"], [])


def test_someone_elses_document_cannot_be_read_deleted_or_graphed(world):
    ana, ben = world(ANA), world(BEN)
    sid = upload(ana)
    for r in (ben.get(f"{SOURCES}/{sid}"), ben.delete(f"{SOURCES}/{sid}"),
              ben.post(f"{GRAPH}/sources/{sid}/build"), ben.get(GRAPH, params={"source_id": sid}),
              ben.get(f"{GRAPH}/passages", params={"topic": "pro", "source_id": sid})):
        assert r.status_code == 404
    assert names(ana) == ["prices.csv"]


def test_uploading_the_same_name_does_not_replace_someone_elses(world):
    ana, ben = world(ANA), world(BEN)
    first = upload(ana)
    upload(ben)
    upload(ben)  # replaces only Ben's own copy
    assert [s["id"] for s in ana.get(SOURCES).json()] == [first]
    assert len(names(ben)) == 1


def test_chat_answers_only_from_your_own_documents(world):
    ana, ben = world(ANA), world(BEN)
    sid = upload(ana, data=b"plan,price\nSecret,777\n")
    question = {"message": "What does the Secret plan cost?"}
    assert "777" in ana.post(CHAT, json=question).json()["citations"][0]["snippet"]

    calls = len(world.llm.calls)
    for body in (question, {**question, "source_ids": [sid]}):  # nothing uploaded; asking by id
        r = ben.post(CHAT, json=body)
        assert r.status_code == 200 and r.json()["found"] is False and "777" not in r.text
    upload(ben, "ben.csv")
    r = ben.post(CHAT, json=question)
    assert [c["doc_name"] for c in r.json()["citations"]] == ["ben.csv"]
    assert "777" not in str(world.llm.calls[calls:])


def test_only_the_main_account_sees_what_chats_cost(world):
    main, ana = world(MAIN), world(ANA)
    question = {"message": "What does the Secret plan cost?"}
    for client, sees in ((main, True), (ana, False)):
        upload(client)
        reply = client.post(CHAT, json=question).json()
        [turn] = client.get(f"/api/v1/chats/{reply['chat_id']}").json()["turns"]
        for r in (reply, turn["reply"]):
            assert r["ms"] is not None and (r["usage"] is not None) is sees
    assert main.get("/api/v1/usage").json()["questions"] == 2
    assert ana.get("/api/v1/usage").json() is None


def test_saved_chats_are_private(world):
    ana, ben = world(ANA), world(BEN)
    question = {"message": "What does the Secret plan cost?"}
    chat = ana.post(CHAT, json=question).json()["chat_id"]
    assert ben.get("/api/v1/chats").json() == [] == world(MAIN).get("/api/v1/chats").json()
    assert ben.get(f"/api/v1/chats/{chat}").status_code == 404
    assert ben.delete(f"/api/v1/chats/{chat}").status_code == 404
    # Naming someone else's chat starts your own instead of adding to theirs.
    assert ben.post(CHAT, json={**question, "chat_id": chat}).json()["chat_id"] != chat
    assert len(ana.get(f"/api/v1/chats/{chat}").json()["turns"]) == 1


def test_quick_answers_and_missing_questions_are_private(world):
    ana, ben, answers = world(ANA), world(BEN), "/api/v1/answers"
    upload(ben)
    r = ana.post(answers, json={"question": "Do you ship to Oslo?", "answer": "Code 777."})
    assert r.status_code == 201
    mine = f"{answers}/{r.json()['id']}"
    assert ben.get(answers).json() == {"missing": [], "quick": []}
    assert ben.put(mine, json={"question": "Mine now", "answer": "x"}).status_code == 404
    assert ben.delete(mine).status_code == 404
    assert "777" not in ben.post(CHAT, json={"message": "Do you ship to Oslo?"}).text
    [c] = ana.post(CHAT, json={"message": "Do you ship to Oslo?"}).json()["citations"]
    assert c["label"] == "Quick answer · Do you ship to Oslo?" and c["passage"] is None

    world.llm.outputs.insert(0, ok("Not there.", [], False))
    ana.post(CHAT, json={"message": "Do you open on Sundays?"})
    [q] = ana.get(answers).json()["missing"]
    assert ben.get(answers).json()["missing"] == []
    assert ben.delete(f"{answers}/missing/{q['id']}").status_code == 404
    assert ana.delete(f"{answers}/missing/{q['id']}").status_code == 204


def test_each_person_has_their_own_settings(world):
    ana, ben = world(ANA), world(BEN)
    body = {"business_name": "Ana's Bakery", "tone": "formal", "greeting": "Hi there!", "fallback": "", "starter_questions": ["Open today?"],
            "instructions": "Mention the cake of the week."}
    assert ana.put("/api/v1/settings", json=body).json() == body
    assert ana.get("/api/v1/settings").json() == body
    assert ben.get("/api/v1/settings").json()["business_name"] == ""
    assert ana.get(f"{CHAT}/starters").json() == {"questions": ["Open today?"]}
    for client in (ana, ben):
        upload(client)
        client.post(CHAT, json={"message": "What does the Pro plan cost?"})
    anas, bens = (call[0]["content"] + call[1]["content"] for call in world.llm.calls)
    assert "Ana's Bakery" in anas and "cake of the week" in anas and "formal tone" in anas
    assert "Ana" not in bens and "cake" not in bens and "a friendly tone" in bens


def test_answer_graph_uses_only_your_own_passages(world):
    ana, ben = world(ANA), world(BEN)
    theirs, own = upload(ana), upload(ben)
    world.graph.asked = None
    r = ben.post(f"{GRAPH}/answer", json={"passages": [f"{theirs}:0"]})
    assert r.json()["nodes"] == [] and world.graph.asked is None
    ben.post(f"{GRAPH}/answer", json={"passages": [f"{theirs}:0", f"{own}:0"]})
    assert world.graph.asked == [own]


def test_graph_is_read_from_your_own_documents(world):
    ana, ben = world(ANA), world(BEN)
    upload(ana)
    own = upload(ben)
    assert [s["source_id"] for s in ben.get(f"{GRAPH}/sources").json()["sources"]] == [own]
    ben.get(GRAPH)
    assert world.graph.asked == [own]
    ben.get(f"{GRAPH}/passages", params={"topic": "pro"})
    assert world.graph.asked == [own]


def test_each_person_has_their_own_leads(world):
    ana, ben = world(ANA), world(BEN)
    for client, name in ((ana, "From Ana"), (ben, "From Ben")):
        assert client.post(LEADS, json={"name": name, "email": "same@x.com"}).status_code == 202
    assert [x["name"] for x in ana.get(LEADS).json()] == ["From Ana"]
    assert [x["name"] for x in ben.get(LEADS).json()] == ["From Ben"]
    assert world(MAIN).get(LEADS).json() == []


def test_admin_key_and_first_address_share_the_main_account(world, client, admin_headers):
    upload(world(MAIN), "main.csv")
    upload(world(ANA), "ana.csv")
    assert [s["doc_name"] for s in client.get(SOURCES, headers=admin_headers).json()] == ["main.csv"]


def test_owner_cannot_be_chosen_by_the_browser(world):
    ben = world(BEN)
    r = ben.post(f"{SOURCES}/upload", params={"owner": ANA}, files={"file": ("x.csv", b"a,b\n1,2\n")},
                 data={"owner": ANA}, headers={"X-Owner": ANA})
    assert world.repo.items[r.json()["id"]].owner == BEN
    assert names(world(ANA)) == []
