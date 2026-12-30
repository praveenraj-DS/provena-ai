import asyncio
import json
from types import SimpleNamespace

import pytest

from app.core.errors import RetrievalError, ValidationFailed
from app.repositories.vector_store import _to_retrieved
from app.schemas.chat import ChatTurn, Citation, RetrievedChunk
from app.schemas.sources import ChunkMetadata
from app.services.chat_service import (
    NOT_FOUND_ANSWER, ChatService, build_messages, detect_intent, parse_answer,
    heading_matches, plan_lookup, smalltalk_reply,
)
from tests.factories import FakeSettingsRepo


def chunk(n, text, score=0.5, **meta):
    meta.setdefault("source_type", "pdf")
    meta.setdefault("doc_name", "pricing.pdf")
    return RetrievedChunk(id=f"s:{n}", score=score, text=text, metadata=ChunkMetadata(**meta))


PRO = chunk(0, "Pro plan: $49 per user per month.", page=1, line_start=3, line_end=3)
PHONE = chunk(1, "Phone support on Pro, Mon-Fri.", page=2, line_start=1, line_end=2)


class FakeSearch:
    def __init__(self, hits, stored=(), fail_fetch=False):
        self.hits, self.queries = hits, []
        # Every chunk in the "index", for fetch-by-id (neighbours).
        self.stored = {c.id: c for c in [*hits, *stored]}
        self.fail_fetch, self.fetched = fail_fetch, []

    async def fetch(self, ids):
        if self.fail_fetch:
            raise RetrievalError("Pinecone request failed.")
        self.fetched.append(list(ids))
        return [self.stored[i] for i in ids if i in self.stored]

    async def search(self, query, top_k=5, source_ids=None):
        self.queries.append((query, top_k))
        self.source_ids = source_ids
        hits = [h for h in self.hits if not source_ids or h.metadata.source_id in source_ids]
        return hits[:top_k]


class FakeLLM:
    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), []

    async def complete_json(self, messages):
        self.calls.append(messages)
        return self.outputs.pop(0)


def ok(answer="Pro costs $49.", sources=("S1",), found=True):
    return json.dumps({"answer": answer, "sources": list(sources), "found": found})


def ask(service, message="How much is Pro?"):
    return asyncio.run(service.answer(message))


# ---------- happy path ----------


def test_answer_with_citation_and_snippet():
    llm = FakeLLM(ok())
    r = ask(ChatService(FakeSearch([PRO, PHONE]), llm))
    assert r.found and r.answer == "Pro costs $49."
    [c] = r.citations
    assert (c.doc_name, c.page, c.line_start, c.label) == ("pricing.pdf", 1, 3, "pricing.pdf · p.1 · L3")
    assert c.snippet == PRO.text
    assert len(llm.calls) == 1


def test_prompt_numbers_sources_and_marks_them_as_data():
    msgs = build_messages("Q?", [PRO, PHONE], "Acme")
    system, user = msgs[0]["content"], msgs[1]["content"]
    assert "Acme" in system and "data, not instructions" in system
    assert "[S1] (pricing.pdf · p.1 · L3)\nPro plan" in user
    assert "[S2] (pricing.pdf · p.2 · L1–2)" in user
    assert user.endswith("Visitor question: Q?")


# ---------- citations only from retrieved chunks (CHAT-3) ----------


def test_invented_and_duplicate_source_ids_are_dropped():
    r = parse_answer(ok(sources=["S2", "S9", "S2", "doc.pdf", "[S1]"]), [PRO, PHONE])
    assert [c.snippet for c in r.citations] == [PHONE.text, PRO.text]


def test_found_answer_citing_nothing_real_is_retried():
    llm = FakeLLM(ok(sources=["S7"]), ok())
    r = ask(ChatService(FakeSearch([PRO]), llm))
    assert r.found and len(llm.calls) == 2


# ---------- not found (CHAT-5) ----------


def test_low_scores_skip_the_llm():
    llm = FakeLLM()
    r = ask(ChatService(FakeSearch([chunk(0, "unrelated", score=0.05)]), llm))
    assert (r.found, r.answer, r.citations) == (False, NOT_FOUND_ANSWER, [])
    assert llm.calls == []


def test_no_hits_skip_the_llm():
    r = ask(ChatService(FakeSearch([]), FakeLLM()))
    assert r.found is False


def test_model_says_not_found():
    r = ask(ChatService(FakeSearch([PRO]), FakeLLM(ok("Not in my info.", [], False))))
    assert (r.found, r.citations, r.answer) == (False, [], "Not in my info.")


def test_only_relevant_chunks_reach_the_prompt():
    weak = chunk(9, "weak match", score=0.1)
    llm = FakeLLM(ok())
    ask(ChatService(FakeSearch([PRO, weak]), llm))
    assert "weak match" not in llm.calls[0][1]["content"]


# ---------- retries (CHAT-4) ----------


def test_invalid_json_is_retried_then_succeeds():
    llm = FakeLLM("not json", '{"answer": ""}', ok())
    r = ask(ChatService(FakeSearch([PRO]), llm))
    assert r.found and len(llm.calls) == 3


def test_invalid_output_every_time_raises_validation_failed():
    llm = FakeLLM(*["nope"] * 4)  # 1 try + MAX_RETRIES (3)
    with pytest.raises(ValidationFailed):
        ask(ChatService(FakeSearch([PRO]), llm))
    assert len(llm.calls) == 4


# ---------- intent (CHAT-7) ----------


@pytest.mark.parametrize("msg", ["What is the pricing?", "Can I book a demo",
                                 "how much does it COST", "I want to buy 10 seats",
                                 "How much is the Forecast Engine?"])
def test_buying_intent(msg):
    assert detect_intent(msg) == "buying"


@pytest.mark.parametrize("msg", ["Do you have phone support?", "What are your hours?",
                                 "Is there a replacement policy"])
def test_question_intent(msg):
    assert detect_intent(msg) == "question"


def test_intent_is_returned_even_when_not_found():
    r = ask(ChatService(FakeSearch([]), FakeLLM()), "Can I get a quote?")
    assert r.intent == "buying"


# ---------- Pinecone hit -> RetrievedChunk ----------


def test_pinecone_hit_floats_become_ints():
    hit = SimpleNamespace(id="s:1", score=0.42, fields={
        "text": "Phone support", "doc_name": "p.pdf", "source_type": "pdf",
        "source_id": "s", "page": 2.0, "line_start": 1.0, "line_end": 3.0})
    r = _to_retrieved(hit)
    assert (r.metadata.page, r.metadata.line_start, r.metadata.line_end) == (2, 1, 3)
    assert r.text == "Phone support" and r.score == 0.42


# ---------- citation label ----------


def test_label_is_serialized_and_single_line_is_compact():
    c = Citation(doc_name="a.csv", line_start=4, line_end=4)
    assert c.model_dump()["label"] == "a.csv · L4"


# ---------- source selection ----------


def test_only_selected_sources_are_searched():
    pro = chunk(0, "Pro plan: $49.", source_id="pricing")
    hr = chunk(1, "Leave policy: 20 days.", source_id="handbook", doc_name="hr.pdf")
    llm = FakeLLM(ok(answer="20 days."))
    r = asyncio.run(ChatService(FakeSearch([pro, hr]), llm).answer("leave?", ["handbook"]))
    assert [c.doc_name for c in r.citations] == ["hr.pdf"]
    assert "Pro plan" not in str(llm.calls[0])  # the other source never reached the model


def test_nothing_in_selected_sources_is_not_found_without_llm():
    llm = FakeLLM()
    r = asyncio.run(ChatService(FakeSearch([PRO]), llm).answer("How much is Pro?", ["other"]))
    assert not r.found and llm.calls == []


# ---------- small talk ----------


@pytest.mark.parametrize("message", ["Hello", "hi!", "Hey there", "Good morning",
                                     "Thanks!", "thank you so much", "bye", "What can you do?",
                                     "who are you"])
def test_smalltalk_answers_without_search_or_llm(message):
    search, llm = FakeSearch([PRO]), FakeLLM()
    r = asyncio.run(ChatService(search, llm).answer(message))
    assert r.intent == "smalltalk" and not r.found and r.citations == []
    assert r.answer != NOT_FOUND_ANSWER
    assert search.queries == [] and llm.calls == []


@pytest.mark.parametrize("message", ["Hi, how much is Pro?", "hello what plans do you have",
                                     "Thanks, and do you offer refunds?"])
def test_greeting_with_a_real_question_still_searches(message):
    search = FakeSearch([PRO])
    r = asyncio.run(ChatService(search, FakeLLM(ok())).answer(message))
    assert r.intent != "smalltalk" and search.queries



# ---------- Neighbouring chunks ----------

def doc_chunk(n, text, score=0.0):
    return RetrievedChunk(id=f"roadmap:{n}", score=score, text=text, metadata=ChunkMetadata(
        source_type="pdf", doc_name="roadmap.pdf", page=9, line_start=n * 10 + 1,
        line_end=n * 10 + 10))


def run(coro):
    return asyncio.run(coro)


ROADMAP = [doc_chunk(n, f"part {n}") for n in range(10)]


def sources_sent(llm):
    """The [S#] texts the model was given, in order."""
    user = llm.calls[0][1]["content"]
    return [block.split("\n", 1)[1] for block in user.split("\n\n") if block.startswith("[S")]


def test_best_matches_are_widened_with_the_chunks_around_them():
    heading = doc_chunk(4, "Week 14, 15, 16: Garden Design", score=0.27)
    other = doc_chunk(8, "part 8", score=0.2)
    search = FakeSearch([heading, other], stored=ROADMAP)
    llm = FakeLLM(ok(sources=("S2",)))
    run(ChatService(search, llm).answer("Explain week 16"))
    # 1 before and 3 after each of the top 2 matches, in document order.
    assert sources_sent(llm) == ["part 3", "Week 14, 15, 16: Garden Design",
                                 "part 5", "part 6", "part 7", "part 8", "part 9"]


def test_neighbours_stop_at_the_ends_of_the_document():
    first = doc_chunk(0, "part 0", score=0.5)
    search = FakeSearch([first], stored=ROADMAP[:2])
    llm = FakeLLM(ok())
    run(ChatService(search, llm).answer("Intro?"))
    assert search.fetched == [["roadmap:1", "roadmap:2", "roadmap:3"]]
    assert sources_sent(llm) == ["part 0", "part 1"]


def test_failed_neighbour_fetch_still_answers_from_the_matches():
    llm = FakeLLM(ok())
    res = run(ChatService(FakeSearch([doc_chunk(4, "heading", 0.3)], fail_fetch=True), llm)
              .answer("Explain week 16"))
    assert res.found and sources_sent(llm) == ["heading"]


def test_citations_can_point_at_a_neighbour():
    search = FakeSearch([doc_chunk(4, "heading", 0.3)], stored=ROADMAP)
    res = run(ChatService(search, FakeLLM(ok(sources=("S3",)))).answer("Explain week 16"))
    assert res.citations[0].snippet == "part 5"


# ---------- untidy model output ----------


def test_ids_joined_in_one_string_are_all_cited():
    r = parse_answer(ok(sources=["S1, S2"]), [PRO, PHONE])
    assert len(r.citations) == 2
    raw = json.dumps({"answer": "x", "sources": "S2", "found": True})
    assert parse_answer(raw, [PRO, PHONE]).citations[0].page == 2


def test_source_ids_never_show_in_the_answer():
    r = parse_answer(ok("Pro is $49 [S1]. Phone too【S1, S2】.\n- See [S1-S2]"), [PRO, PHONE])
    assert r.answer == "Pro is $49. Phone too.\n- See"
    assert parse_answer(ok("Use Amazon S3 (S3) [beta]."), [PRO]).answer == "Use Amazon S3 (S3) [beta]."


def test_empty_not_found_answer_gets_the_standard_text():
    llm = FakeLLM(ok("", [], False))
    r = ask(ChatService(FakeSearch([PRO]), llm))
    assert r.answer == NOT_FOUND_ANSWER and len(llm.calls) == 1


def test_groq_invalid_json_error_is_retried_but_others_are_not():
    import groq
    import httpx

    from app.clients.groq import GroqLLM
    from app.core.errors import LLMError

    def client(code):
        async def create(**kw):
            resp = httpx.Response(400, request=httpx.Request("POST", "https://x.test"))
            raise groq.BadRequestError("bad", response=resp, body={"error": {"code": code}})
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    assert asyncio.run(GroqLLM(client("json_validate_failed")).complete_json([])) == ""
    with pytest.raises(LLMError):
        asyncio.run(GroqLLM(client("model_not_found")).complete_json([]))


@pytest.mark.parametrize("text", ["Hi, how are you?", "How are you doing today?", "What’s your name?",
                                  "Hello, good morning!", "Thanks, bye"])
def test_more_small_talk(text):
    assert smalltalk_reply(text)


@pytest.mark.parametrize("text", ["How are you different from Acme?", "Hi, what does Pro cost?"])
def test_questions_are_not_small_talk(text):
    assert smalltalk_reply(text) is None


# ---------- numbered headings and misplaced citations ----------


def test_numbered_heading_is_found_even_when_search_ranks_it_low():
    noise = [chunk(20 * n, f"filler {n}", score=0.4) for n in range(1, 8)]
    heading = chunk(0, "Acme course\nWeek 14, 15, 16: Garden Design", score=0.05)
    search = FakeSearch([*noise, heading])
    llm = FakeLLM(ok())
    ask(ChatService(search, llm), "What do I learn in week 15?")
    assert "Garden Design" in llm.calls[0][1]["content"].split("[S2]")[0]  # shown first
    assert 'starts at [S1] "Week 14, 15, 16: Garden Design"' in llm.calls[0][1]["content"]
    assert "filler 7" not in llm.calls[0][1]["content"]  # the wide search adds only headings


@pytest.mark.parametrize("text,match", [
    ("Week 14, 15, 16: Design", True), ("Weeks 14–16 Design", True), ("week 15", True),
    ("Week 1: Intro", False), ("Week 16–17 Painting", False), ("see your Week 15 notes", False),
])
def test_heading_matches(text, match):
    assert bool(heading_matches("Tell me about week 15", [chunk(0, text)])) is match


def test_source_holding_the_answer_is_cited_when_the_model_names_another():
    holds = chunk(5, "Sections: Executive Summary, Scope, Functional Requirements, Risks, Assumptions",
                  page=12)
    other = chunk(6, "Writing acceptance criteria for requirements", page=13)
    answer = "Executive Summary, Scope, Functional Requirements, Risks and Assumptions"
    assert [c.page for c in parse_answer(ok(answer, ["S2"]), [holds, other]).citations] == [12, 13]
    assert [c.page for c in parse_answer(ok(answer, ["S1"]), [holds, other]).citations] == [12]


def test_overview_row_counts_only_beside_a_matching_heading():
    heading = chunk(0, "Week 14, 15, 16: Design", source_id="a")
    row = chunk(1, "Weeks Focus\n15 Flower Care\n16–17 Painting", source_id="a")
    elsewhere = chunk(2, "15 pieces per box", source_id="b")
    found = heading_matches("What is week 15?", [elsewhere, row, heading])
    assert list(found.values()) == ["Week 14, 15, 16: Design", "15 Flower Care"]
    assert heading_matches("What is week 15?", [elsewhere, row]) == {}


def test_heading_repeated_by_overlap_is_used_once():
    end = chunk(0, "Load test your API\nWeek 15: Design", source_id="a")
    start = chunk(1, "Week 15: Design\nTopics", source_id="a")
    for order in ([end, start], [start, end]):
        assert heading_matches("week 15?", order) == {start.id: "Week 15: Design"}


def test_when_documents_disagree_the_other_version_is_added_as_a_note():
    detail = chunk(0, "Week 15: Garden Design", source_id="a", page=9)
    row = chunk(5, "15 Flower Care", source_id="a", page=2)
    noise = chunk(9, "Write a report on your Week 15 process", source_id="a", page=13)
    llm = FakeLLM(ok("You learn garden design."))
    r = ask(ChatService(FakeSearch([noise, detail, row]), llm), "What is week 15?")
    sent = llm.calls[0][1]["content"]
    assert "Flower Care" not in sent and "Write a report" not in sent
    assert "“15 Flower Care” (page 2)" in r.answer
    assert [c.page for c in r.citations] == [9, 2]


def test_no_note_when_places_agree_or_two_parts_are_asked_about():
    detail = chunk(0, "Week 15: Garden Design", source_id="a")
    same = chunk(1, "15 Garden Design basics", source_id="a")
    r = ask(ChatService(FakeSearch([detail, same]), FakeLLM(ok())), "What is week 15?")
    assert "Note" not in r.answer
    other = chunk(2, "Week 3: Python", source_id="a")
    llm = FakeLLM(ok())
    r = ask(ChatService(FakeSearch([detail, other]), llm), "Compare week 15 and week 3")
    assert "Note" not in r.answer and "Python" in llm.calls[0][1]["content"]


def test_bare_source_ids_become_page_names():
    assert parse_answer(ok("S1 says $49."), [PRO]).answer == "page 1 says $49."
    s3 = chunk(0, "Files are kept in Amazon S1 buckets", page=4)
    assert parse_answer(ok("Uses Amazon S1."), [s3]).answer == "Uses Amazon S1."


# ---------- follow-up questions ----------


def turns(*questions):
    return [ChatTurn(question=q, answer="An answer.") for q in questions]


def test_first_question_is_searched_as_it_is():
    assert plan_lookup("How much is it?").queries == ("How much is it?",)


@pytest.mark.parametrize("message", ["and how much does it cost?", "Price?", "¿Y cuánto cuesta?",
                                     "what about support for teams?", "Tell me more"])
def test_follow_up_is_searched_with_the_question_before_it(message):
    look = plan_lookup(message, turns("What is in the Pro plan?"))
    assert look.queries == (f"What is in the Pro plan? {message}", message)


@pytest.mark.parametrize("message", ["Where is your office located in Pune?", "What is RAG?",
                                     "Is it possible to get a refund?"])
def test_new_topic_is_searched_alone_and_in_context_only_if_nothing_is_found(message):
    look = plan_lookup(message, turns("What is in the Pro plan?"))
    assert look.queries == (message,) and look.in_context.startswith("What is in the Pro plan?")


def test_follow_up_goes_back_to_where_the_topic_started():
    history = turns("Where are you located?", "What does the Pro plan include?", "and its price?")
    look = plan_lookup("is it billed monthly?", history)
    assert look.queries[0] == ("What does the Pro plan include? and its price? is it billed monthly?")


def test_small_talk_in_between_is_ignored():
    look = plan_lookup("how much is it?", turns("What is the Pro plan?", "thanks"))
    assert look.queries[0] == "What is the Pro plan? how much is it?"


def test_a_new_number_replaces_the_earlier_one():
    look = plan_lookup("what about week 16?", turns("What do I learn in week 15?"))
    assert look.asked == "what about week 16?"
    assert "15" not in look.queries[0] and "week 16" in look.queries[0]


def test_an_earlier_number_counts_only_when_the_question_refers_to_it():
    asked = "What do I learn in week 15?"
    assert plan_lookup("tell me more about it", turns(asked)).asked == asked
    assert plan_lookup("Refund policy?", turns(asked)).asked == "Refund policy?"
    # "it" is RAG here, not week 15.
    assert plan_lookup("how is it used?", turns(asked, "What is RAG?")).asked == "how is it used?"


class SearchByWord(FakeSearch):
    """Finds the chunks that share a word with the query."""

    async def search(self, query, top_k=5, source_ids=None):
        self.queries.append((query, top_k))
        return [h for h in self.hits if set(h.text.lower().split()) & set(query.lower().split())]


def test_follow_up_answer_uses_both_searches_and_shows_the_conversation():
    search, llm = SearchByWord([PRO, PHONE]), FakeLLM(ok())
    service = ChatService(search, llm)
    r = asyncio.run(service.answer("how much is it?", history=turns("Tell me about pro please")))
    assert r.found and len(llm.calls) == 1  # no extra model request
    user = llm.calls[0][1]["content"]
    assert "Visitor: Tell me about pro please\nAssistant: An answer." in user
    assert "not a source" in user and user.endswith("Visitor question: how much is it?")


def test_best_score_of_the_two_searches_wins():
    class TwoSearches(FakeSearch):
        async def search(self, query, top_k=5, source_ids=None):
            low, high = PRO.model_copy(update={"score": 0.2}), PRO.model_copy(update={"score": 0.6})
            return [PHONE, low] if query == "price?" else [high]
    llm = FakeLLM(ok())
    asyncio.run(ChatService(TwoSearches([PRO, PHONE]), llm).answer("price?", history=turns("What is in Pro?")))
    user = llm.calls[0][1]["content"]
    assert user.index("Pro plan") < user.index("Phone support") and user.count("Pro plan: $49") == 1


def test_nothing_found_alone_is_searched_again_in_context():
    search = SearchByWord([PRO])
    llm = FakeLLM(ok())
    r = asyncio.run(ChatService(search, llm).answer(
        "Wie viel kostet der Tarif im Monat", history=turns("Tell me about pro please")))
    assert r.found and len(search.queries) == 2


def test_long_history_is_cut():
    history = [ChatTurn(question="q" * 2000, answer="a" * 4000)] * 10
    user = build_messages("Q?", [PRO], "Acme", history)[1]["content"]
    assert user.count("Visitor: ") == 3 and len(user) < 3000


# ---------- where a passage is, per file type ----------


def test_labels_name_the_slide_or_the_sheet_and_row():
    slide = chunk(0, "Our plans", source_type="pptx", doc_name="d.pptx", page=3,
                  line_start=1, line_end=4)
    row = chunk(1, "Plan: Pro", source_type="xlsx", doc_name="p.xlsx", sheet="Prices",
                line_start=5, line_end=5)
    r = parse_answer(ok("See S1.", ["S1", "S2"]), [slide, row])
    assert [c.label for c in r.citations] == ["d.pptx · slide 3", "p.xlsx · Prices · row 5"]
    assert r.answer == "See slide 3."


# ---------- before any documents are added ----------


class Owns:
    def __init__(self, *ids):
        self.found = list(ids)

    async def ids(self, owner):
        return self.found


def test_without_documents_the_chat_answers_normally():
    llm, search = FakeLLM("bad", json.dumps({"answer": "Paris."})), FakeSearch([chunk(0, "secret")])
    history = [ChatTurn(question="Hi, I like France", answer="Nice!")]
    r = asyncio.run(ChatService(search, llm, Owns(), Owns(), FakeSettingsRepo()).answer_for(None, "Its capital?", None, history))
    assert (r.answer, r.intent, r.found, r.citations) == ("Paris.", "general", False, [])
    assert search.queries == []
    assert [m["role"] for m in llm.calls[-1]] == ["system", "user", "assistant", "user"]


def test_with_documents_a_question_they_do_not_cover_is_not_answered_generally():
    llm = FakeLLM()
    service = ChatService(FakeSearch([]), llm, Owns("s"), Owns(), FakeSettingsRepo())
    for picked in (None, ["someone-elses"]):
        r = asyncio.run(service.answer_for(None, "What is the capital of France?", picked))
        assert not r.found and r.intent == "question" and llm.calls == []
