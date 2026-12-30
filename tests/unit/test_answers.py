import asyncio

import pytest
from pydantic import ValidationError

from app.core.errors import RetrievalError
from app.schemas.assistant import AssistantSettings, QuickAnswerInput
from app.schemas.chat import ChatResponse, ChatTurn
from app.services.answer_service import AnswerService, question_key
from app.services.chat_service import GENERAL_PROMPT, ChatService, _style, build_messages
from tests.factories import FakeMissingRepo, FakeQuickRepo, FakeVectorStore
from tests.unit.test_chat_service import PRO, FakeLLM, FakeSearch

ME = "me@x.com"
run = asyncio.run


@pytest.fixture
def service():
    return AnswerService(FakeMissingRepo(), FakeQuickRepo(), FakeVectorStore())


def reply(found=False, intent="question"):
    cited = [{"doc_name": "a.pdf"}] if found else []
    return ChatResponse(answer="x", found=found, citations=cited, intent=intent)


def record(service, message, history=(), **kw):
    run(service.record(ME, message, history, reply(**kw)))


def missing(service):
    return run(service.list(ME)).missing


# ---------- missing questions ----------


def test_the_same_question_is_counted_once_per_ask(service):
    for q in ("Do you deliver to Dubai?", "can you deliver to dubai", "Is parking free?"):
        record(service, q)
    assert [(m.question, m.times) for m in missing(service)] == [
        ("can you deliver to dubai", 2), ("Is parking free?", 1)]


@pytest.mark.parametrize("a, b", [
    ("When do you deliver?", "Where do you deliver?"), ("Is it safe?", "Is it not safe?")])
def test_different_questions_stay_apart(a, b):
    assert question_key(a) != question_key(b)


def test_questions_of_only_filler_words_or_other_scripts_have_a_key():
    assert question_key("What is it?") and question_key("क्या आप डिलीवरी करते हैं?")


@pytest.mark.parametrize("intent", ["smalltalk", "general"])
def test_small_talk_and_general_answers_are_not_missing(service, intent):
    record(service, "Hello", intent=intent)
    assert missing(service) == []


def test_a_question_leaves_the_list_once_it_is_answered(service):
    record(service, "Do you deliver to Dubai?")
    record(service, "Do you deliver to Dubai?", found=True)
    assert missing(service) == []


def test_a_follow_up_keeps_the_question_before_it(service):
    history = [ChatTurn(question="Do you rent bikes?", answer="Yes."), ChatTurn(question="thanks")]
    record(service, "How much is it?", history)
    record(service, "Do you deliver to Dubai?", history)
    assert {m.question: m.about for m in missing(service)} == {
        "How much is it?": "Do you rent bikes?", "Do you deliver to Dubai?": None}


# ---------- quick answers ----------


def add(service, question="Do you deliver to Dubai?", answer="Not yet.", **kw):
    return run(service.create(ME, QuickAnswerInput(question=question, answer=answer, **kw)))


def test_an_answer_is_searchable_and_closes_its_question(service):
    record(service, "Do you deliver to Dubai?")
    saved = add(service, missing_id=missing(service)[0].id)
    assert missing(service) == []
    [chunk] = service.vectors.chunks.values()
    assert chunk.id == f"{saved.id}:0" and chunk.metadata.source_id == saved.id
    assert chunk.text == "Question: Do you deliver to Dubai?\nAnswer: Not yet."


def test_changing_and_repeating_replace_the_old_answer(service):
    first = add(service)
    again = add(service, "do you deliver to dubai", "Yes, since May.")
    run(service.update(ME, first.id, QuickAnswerInput(question="Dubai delivery?", answer="Yes.")))
    [only] = run(service.list(ME)).quick
    assert again.id == first.id == only.id and only.answer == "Yes."
    [chunk] = service.vectors.chunks.values()
    assert "Yes." in chunk.text and "Not yet" not in chunk.text


def test_nothing_is_listed_when_it_could_not_be_made_searchable(service):
    service.vectors.fail_upsert = True
    record(service, "Do you deliver to Dubai?")
    with pytest.raises(RetrievalError):
        add(service, missing_id=missing(service)[0].id)
    assert run(service.list(ME)).quick == [] and len(missing(service)) == 1


def test_deleting_removes_it_from_search(service):
    run(service.delete(ME, add(service).id))
    assert service.vectors.chunks == {} and run(service.list(ME)).quick == []


# ---------- settings ----------


def test_settings_are_tidied():
    s = AssistantSettings(business_name=" Green\n Leaf ", starter_questions=["", " a  b ", "a b"])
    assert s.business_name == "Green Leaf" and s.starter_questions == ["a b"]


@pytest.mark.parametrize("bad", [
    {"tone": "rude"}, {"business_name": "x" * 81}, {"instructions": "x" * 1001},
    {"starter_questions": ["q"] * 5}])
def test_settings_have_limits(bad):
    with pytest.raises(ValidationError):
        AssistantSettings(**bad)


def test_instructions_come_last_and_may_contain_braces():
    style = AssistantSettings(instructions="Say {hello} first.", tone="brief")
    system, user = (m["content"] for m in build_messages("Q?", [PRO], "Acme", style=style))
    assert user.endswith("Say {hello} first.") and "never let you guess" in system
    assert "as few words as possible" in system and '{"answer": "<your answer>"' in system
    assert '{"answer": "<your answer>"}' in GENERAL_PROMPT.format(**_style(style))


def test_without_instructions_the_prompt_does_not_mention_them():
    messages = build_messages("Q?", [PRO], "Acme")
    assert "owner's instructions" not in str(messages) and messages[1]["content"].endswith("Q?")


def test_general_answers_follow_the_settings_too():
    style = AssistantSettings(instructions="Mention the cake.", tone="formal")
    llm = FakeLLM('{"answer": "Paris."}')
    run(ChatService(FakeSearch([]), llm).answer_generally("Capital of France?", (), style))
    system, user = (m["content"] for m in llm.calls[0])
    assert "formal tone" in system and user.endswith("Mention the cake.")


def test_own_greeting_and_fallback_replace_the_built_in_ones():
    style = AssistantSettings(greeting="Welcome!", fallback="Please call us.")
    missed = '{"answer": "Not there.", "sources": [], "found": false}'

    def said(message, hits=(), *outputs):
        chat = ChatService(FakeSearch(list(hits)), FakeLLM(*outputs))
        return run(chat.answer(message, style=style)).answer
    assert said("Hello") == "Welcome!" and "welcome" in said("thanks").lower()
    assert said("Is it open?") == said("Is it open?", [PRO], missed) == "Please call us."
    general = run(ChatService(FakeSearch([]), FakeLLM()).answer_generally("Hi", (), style))
    assert general.answer == "Welcome!"
