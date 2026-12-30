import pytest
from fastapi.testclient import TestClient

from app.api.deps import (get_answer_service, get_chat_repository, get_chat_service,
                          get_settings_repository, get_usage_repository)
from app.core.errors import LLMError, RetrievalError
from app.core.meter import record_ai
from app.repositories.chat_repo import title_for
from app.services.answer_service import AnswerService
from app.services.chat_service import ChatService
from tests.factories import (FakeChatRepo, FakeMissingRepo, FakeQuickRepo, FakeSettingsRepo,
                             FakeUsage, FakeVectorStore)
from tests.unit.test_chat_service import FakeLLM, FakeSearch, chunk, ok

URL = "/api/v1/chat"
PRO = chunk(0, "Pro plan: $49 per user per month.", page=1, line_start=3, line_end=3, source_id="abc")


class Owned:
    async def ids(self, owner):
        return ["abc", "def", "s"]


@pytest.fixture
def use_service(app):
    app.dependency_overrides[get_chat_repository] = lambda: install.chats
    app.dependency_overrides[get_usage_repository] = lambda: install.usage

    quick, settings = FakeQuickRepo(), FakeSettingsRepo()
    install_missing = FakeMissingRepo()
    app.dependency_overrides[get_settings_repository] = lambda: settings
    app.dependency_overrides[get_answer_service] = lambda: AnswerService(
        install.missing, quick, FakeVectorStore())

    def install(service):
        service.sources, service.quick, service.styles = Owned(), quick, settings
        app.dependency_overrides[get_chat_service] = lambda: service
    install.usage = FakeUsage()
    install.chats, install.missing, install.settings = FakeChatRepo(), install_missing, settings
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


def test_answers_and_failures_are_counted_but_greetings_are_not(client, use_service):
    use_service(ChatService(FakeSearch([PRO]), FakeLLM(ok())))
    r = client.post(URL, json={"message": "What does Pro include?"}).json()
    assert r["ms"] >= 0 and r["usage"]["cost"] == 0  # the stand-in model uses no tokens
    client.post(URL, json={"message": "Hello"})
    assert [(owner, answered) for owner, _, answered in use_service.usage.chats] == [(None, True)]


def test_failed_answer_counts_the_requests_it_used(client, use_service):
    class Reporting(FakeLLM):
        async def complete_json(self, messages):
            record_ai(0.1, 1000)
            return await super().complete_json(messages)
    use_service(ChatService(FakeSearch([PRO]), Reporting(*["bad"] * 4)))
    assert client.post(URL, json={"message": "What does Pro include?"}).status_code == 502
    [(_, meter, answered)] = use_service.usage.chats
    assert (meter.requests, meter.input_tokens, answered) == (4, 4000, False)


def test_chat_passes_selected_sources(client, use_service):
    search = FakeSearch([PRO])
    use_service(ChatService(search, FakeLLM(ok())))
    r = client.post(URL, json={"message": "Price of Pro?", "source_ids": ["abc", "def", "someone-elses"]})
    assert r.status_code == 200 and search.source_ids == ["abc", "def"]


def test_chat_rejects_empty_source_list(client, use_service):
    use_service(ChatService(FakeSearch([PRO]), FakeLLM()))
    assert client.post(URL, json={"message": "hi", "source_ids": []}).status_code == 422


# ---------- saved chats ----------


def test_chat_is_saved_and_can_be_opened_again(client, use_service):
    use_service(ChatService(FakeSearch([PRO]), FakeLLM(ok(), ok())))
    first = client.post(URL, json={"message": "What does Pro include?"}).json()
    second = client.post(URL, json={"message": "And support?", "chat_id": first["chat_id"]}).json()
    assert second["chat_id"] == first["chat_id"]
    [summary] = client.get("/api/v1/chats").json()
    assert summary["title"] == "What does Pro include?"
    turns = client.get(f"/api/v1/chats/{summary['id']}").json()["turns"]
    assert [t["question"] for t in turns] == ["What does Pro include?", "And support?"]
    assert turns[0]["reply"]["citations"] == first["citations"]

    assert client.delete(f"/api/v1/chats/{summary['id']}").status_code == 204
    assert client.get("/api/v1/chats").json() == []
    assert client.get(f"/api/v1/chats/{summary['id']}").status_code == 404


def test_answer_is_shown_even_when_it_cannot_be_saved(client, use_service):
    from pymongo.errors import ServerSelectionTimeoutError

    class Down:
        async def save(self, *args):
            raise ServerSelectionTimeoutError("down")

    use_service.chats = Down()
    use_service(ChatService(FakeSearch([PRO]), FakeLLM(ok())))
    r = client.post(URL, json={"message": "What does Pro include?"})
    assert r.status_code == 200 and r.json()["found"] and r.json()["chat_id"] is None


def test_long_question_makes_a_short_title():
    assert len(title_for("word " * 100)) <= 80
    assert title_for(" a\nb ") == "a b"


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


def test_starter_questions(client, use_service, monkeypatch):
    from app.core.config import Settings
    settings = Settings(starter_questions=" How much is Pro? | |Where are you?|c|d|e")
    monkeypatch.setattr("app.api.v1.chat.get_settings", lambda: settings)
    r = client.get(f"{URL}/starters")
    assert r.json() == {"questions": ["How much is Pro?", "Where are you?", "c", "d"]}


def test_no_starter_questions_by_default(client, use_service):
    assert client.get(f"{URL}/starters").json() == {"questions": []}


# ---------- questions without an answer ----------


def test_answer_is_shown_even_when_the_missing_list_is_down(client, use_service):
    from pymongo.errors import ServerSelectionTimeoutError

    class Down:
        async def add(self, *args):
            raise ServerSelectionTimeoutError("down")

    use_service.missing = Down()
    use_service(ChatService(FakeSearch([]), FakeLLM()))
    r = client.post(URL, json={"message": "Do you open on Sundays?"})
    assert r.status_code == 200 and r.json()["found"] is False


def test_nothing_is_missing_when_only_some_documents_were_asked(client, use_service):
    use_service(ChatService(FakeSearch([]), FakeLLM()))
    client.post(URL, json={"message": "Do you open on Sundays?", "source_ids": ["abc"]})
    assert use_service.missing.items == {}
    client.post(URL, json={"message": "Do you open on Sundays?"})
    assert len(use_service.missing.items) == 1
