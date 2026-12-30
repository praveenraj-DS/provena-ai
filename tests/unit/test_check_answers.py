from app.schemas.chat import ChatResponse, Citation
from scripts.check_answers import answer_problems

Q = {"id": "x", "question": "?", "must": [["05/03/2027", "5 March"], "4:15"],
     "must_not": ["maybe"], "doc": "ticket", "pages": [1]}


def reply(answer, page=1, doc="my-Ticket.pdf"):
    return ChatResponse(answer=answer, citations=[Citation(doc_name=doc, page=page)])


def test_right_answer_passes_despite_formatting():
    assert answer_problems(Q, reply("On **5\u00a0March** at **4:15** pm")) == []


def test_wrong_answers_say_what_is_wrong():
    assert answer_problems(Q, reply("On 5 March")) == ["missing 4:15"]
    assert answer_problems(Q, reply("5 March 4:15 maybe")) == ["should not say maybe"]
    assert answer_problems(Q, reply("5 March 4:15", page=2)) == ["no passage from page 1"]
    assert answer_problems(Q, reply("5 March 4:15", doc="a.pdf")) == ["no passage from ticket"]


def test_found_must_match():
    missing = ChatResponse(answer="no", found=False)
    assert answer_problems(Q, missing) == ["said not found"]
    assert answer_problems({"id": "y", "question": "?", "found": False}, missing) == []
    assert answer_problems({"id": "y", "question": "?", "found": False}, reply("x")) == [
        "answered, but should say not found"]
