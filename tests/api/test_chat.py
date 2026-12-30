import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_chat_service
from app.core.errors import LLMError, RetrievalError
from app.services.chat_service import ChatService
from tests.unit.test_chat_service import FakeLLM, FakeSearch, chunk, ok

URL = "/api/v1/chat"
PRO = chunk(0, "Pro plan: $49 per user per month.", page=1, line_start=3, line_end=3, source_id="abc")


class Owned:
    async def ids(self, owner):
        return ["abc", "def", "s"]


@pytest.fixture
def use_service(app):
    def install(service):
        service.sources = Owned()
        app.dependency_overrides[get_chat_service] = lambda: service
    yield install
    app.dependency_overrides.clear()


@pytest.fixture
def client(client, admin_headers):
    client.headers.update(admin_headers)
    return client


def test_chat_needs_a_sign_in(app):
    anyone = TestClient(app)
    assert anyone.post(URL, json={"message": "What is Pro?"}).status_code == 401
    assert anyone.get(f"{URL}/starters").status_code == 401


def test_chat_returns_citations(client, use_service):
    use_service(ChatService(FakeSearch([PRO]), FakeLLM(ok())))
    r = client.post(URL, json={"message": "What is the price of Pro?"})
    assert r.status_code == 200
    body = r.json()
    assert body["found"] is True and body["intent"] == "buying"
    [c] = body["citations"]
    assert c["label"] == "pricing.pdf · p.1 · L3" and c["snippet"].startswith("Pro plan")


@pytest.mark.parametrize("message", ["", "x" * 2001])
def test_chat_validates_message_length(client, use_service, message):
    use_service(ChatService(FakeSearch([]), FakeLLM()))
    assert client.post(URL, json={"message": message}).status_code == 422


class Failing:
    def __init__(self, exc):
        self.exc = exc

    async def search(self, query, top_k=5, source_ids=None):
        raise self.exc

    async def complete_json(self, messages):
        raise self.exc


def test_llm_failure_is_503(client, use_service):
    use_service(ChatService(FakeSearch([PRO]), Failing(LLMError(provider="groq"))))
    r = client.post(URL, json={"message": "What does Pro include?"})
    assert r.status_code == 503 and r.json()["error"] == "llm_unavailable"


def test_retrieval_failure_is_503(client, use_service):
    use_service(ChatService(Failing(RetrievalError()), FakeLLM()))
    r = client.post(URL, json={"message": "What does Pro include?"})
    assert r.status_code == 503 and r.json()["error"] == "retrieval_failed"


def test_invalid_model_output_is_502(client, use_service):
    use_service(ChatService(FakeSearch([PRO]), FakeLLM(*["bad"] * 4)))
    r = client.post(URL, json={"message": "What does Pro include?"})
    assert r.status_code == 502 and r.json()["error"] == "llm_output_invalid"


def test_chat_passes_selected_sources(client, use_service):
    search = FakeSearch([PRO])
    use_service(ChatService(search, FakeLLM(ok())))
    r = client.post(URL, json={"message": "Price of Pro?", "source_ids": ["abc", "def", "someone-elses"]})
    assert r.status_code == 200 and search.source_ids == ["abc", "def"]


def test_chat_rejects_empty_source_list(client, use_service):
    use_service(ChatService(FakeSearch([PRO]), FakeLLM()))
    assert client.post(URL, json={"message": "hi", "source_ids": []}).status_code == 422


# ---------- follow-ups and starter questions ----------


def test_chat_uses_the_history(client, use_service):
    search = FakeSearch([PRO])
    use_service(ChatService(search, FakeLLM(ok())))
    r = client.post(URL, json={"message": "how much is it?", "history": [
        {"question": "What is Pro?", "answer": "A plan."}]})
    assert r.status_code == 200
    assert search.queries[0][0] == "What is Pro? how much is it?"


@pytest.mark.parametrize("history", [
    [{"question": "q"}] * 11, [{"question": "x" * 2001}], [{"question": ""}],
    [{"question": "q", "answer": "x" * 4001}]])
def test_chat_limits_the_history(client, use_service, history):
    use_service(ChatService(FakeSearch([PRO]), FakeLLM()))
    assert client.post(URL, json={"message": "hi", "history": history}).status_code == 422


def test_starter_questions(client, monkeypatch):
    from app.core.config import Settings
    settings = Settings(starter_questions=" How much is Pro? | |Where are you?|c|d|e")
    monkeypatch.setattr("app.api.v1.chat.get_settings", lambda: settings)
    r = client.get(f"{URL}/starters")
    assert r.json() == {"questions": ["How much is Pro?", "Where are you?", "c", "d"]}


def test_no_starter_questions_by_default(client):
    assert client.get(f"{URL}/starters").json() == {"questions": []}
