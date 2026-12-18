import pytest

from app.api.deps import get_chat_service
from app.core.errors import LLMError, RetrievalError
from app.services.chat_service import ChatService
from tests.unit.test_chat_service import PRO, FakeLLM, FakeSearch, ok

URL = "/api/v1/chat"


@pytest.fixture
def use_service(app):
    def install(service):
        app.dependency_overrides[get_chat_service] = lambda: service
    yield install
    app.dependency_overrides.clear()


def test_chat_is_public_and_returns_citations(client, use_service):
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

    async def search(self, query, top_k=5):
        raise self.exc

    async def complete_json(self, messages):
        raise self.exc


def test_llm_failure_is_503(client, use_service):
    use_service(ChatService(FakeSearch([PRO]), Failing(LLMError(provider="groq"))))
    r = client.post(URL, json={"message": "hi"})
    assert r.status_code == 503 and r.json()["error"] == "llm_unavailable"


def test_retrieval_failure_is_503(client, use_service):
    use_service(ChatService(Failing(RetrievalError()), FakeLLM()))
    r = client.post(URL, json={"message": "hi"})
    assert r.status_code == 503 and r.json()["error"] == "retrieval_failed"


def test_invalid_model_output_is_502(client, use_service):
    use_service(ChatService(FakeSearch([PRO]), FakeLLM(*["bad"] * 4)))
    r = client.post(URL, json={"message": "hi"})
    assert r.status_code == 502 and r.json()["error"] == "llm_output_invalid"
