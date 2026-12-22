import pytest
from pydantic import ValidationError

from app.schemas.chat import ChatAnswer, ChatRequest, Citation
from app.schemas.leads import Lead
from app.schemas.sources import Chunk, ChunkMetadata


# ---------- Lead ----------

def make_lead(**overrides):
    data = {"name": "Asha", "email": "asha@example.com"}
    data.update(overrides)
    return Lead(**data)


def test_lead_phone_is_optional():
    assert make_lead().phone is None


def test_lead_phone_strips_spaces_and_dashes():
    assert make_lead(phone="+91 98765-43210").phone == "+919876543210"


def test_lead_phone_without_plus_is_allowed():
    assert make_lead(phone="98765 43210").phone == "9876543210"


@pytest.mark.parametrize("bad", ["abc", "98765x43210", "++91987", "91+987", "", " - "])
def test_lead_phone_rejects_non_digits(bad):
    with pytest.raises(ValidationError):
        make_lead(phone=bad)


@pytest.mark.parametrize("bad", ["1", "+123456", "1234567890123456", "+1234567890123456"])
def test_lead_phone_rejects_bad_length(bad):
    with pytest.raises(ValidationError):
        make_lead(phone=bad)


@pytest.mark.parametrize("ok", ["1234567", "+1234567", "123456789012345", "+123456789012345"])
def test_lead_phone_accepts_length_bounds(ok):
    assert make_lead(phone=ok).phone == ok


def test_lead_rejects_invalid_email():
    with pytest.raises(ValidationError):
        make_lead(email="not-an-email")


@pytest.mark.parametrize("score", [-1, 101])
def test_lead_score_must_be_0_to_100(score):
    with pytest.raises(ValidationError):
        make_lead(score=score)


def test_lead_created_at_is_timezone_aware():
    assert make_lead().created_at.tzinfo is not None


# ---------- Citation.label ----------

def test_label_web_returns_url():
    c = Citation(doc_name="Home", url="https://example.com/faq")
    assert c.label == "https://example.com/faq"


def test_label_pdf_full():
    c = Citation(doc_name="Policy.pdf", page=4, line_start=12, line_end=18)
    assert c.label == "Policy.pdf · p.4 · L12–18"


def test_label_pdf_page_only():
    assert Citation(doc_name="Policy.pdf", page=4).label == "Policy.pdf · p.4"


def test_label_lines_without_page():
    c = Citation(doc_name="Notes.docx", line_start=3, line_end=5)
    assert c.label == "Notes.docx · L3–5"


def test_label_single_line():
    assert Citation(doc_name="a.pdf", page=1, line_start=7).label == "a.pdf · p.1 · L7"


def test_label_name_only():
    assert Citation(doc_name="data.csv").label == "data.csv"


# ---------- ChatRequest ----------

@pytest.mark.parametrize("message", ["", "x" * 2001])
def test_chat_request_message_length(message):
    with pytest.raises(ValidationError):
        ChatRequest(message=message)


# ---------- ChatAnswer.must_cite ----------

def test_found_answer_with_citation_is_valid():
    a = ChatAnswer(answer="Yes.", citations=[Citation(doc_name="a.pdf", page=1)])
    assert a.found is True


def test_found_answer_without_citation_is_rejected():
    with pytest.raises(ValidationError, match="citation"):
        ChatAnswer(answer="Yes.")


def test_not_found_answer_needs_no_citation():
    a = ChatAnswer(answer="I couldn't find that.", found=False)
    assert a.citations == []


# ---------- ChunkMetadata.check_lines ----------

def make_meta(**overrides):
    data = {"source_type": "pdf", "doc_name": "Policy.pdf"}
    data.update(overrides)
    return ChunkMetadata(**data)


def test_meta_valid_line_range():
    m = make_meta(page=2, line_start=5, line_end=9)
    assert (m.line_start, m.line_end) == (5, 9)


def test_meta_single_line_range_is_valid():
    assert make_meta(line_start=5, line_end=5).line_end == 5


def test_meta_rejects_reversed_line_range():
    with pytest.raises(ValidationError, match="line_end"):
        make_meta(line_start=9, line_end=2)


def test_meta_web_requires_url():
    with pytest.raises(ValidationError, match="url"):
        make_meta(source_type="web")


def test_meta_web_with_url_is_valid():
    assert make_meta(source_type="web", url="https://example.com").url == "https://example.com"


def test_meta_rejects_unknown_source_type():
    with pytest.raises(ValidationError):
        make_meta(source_type="xlsx")


@pytest.mark.parametrize("field", ["page", "line_start", "line_end"])
def test_meta_rejects_zero_positions(field):
    with pytest.raises(ValidationError):
        make_meta(**{field: 0})


# ---------- Chunk ----------

def test_chunk_rejects_empty_text():
    with pytest.raises(ValidationError):
        Chunk(id="c1", text="", metadata=make_meta())


@pytest.mark.parametrize("phone", ["(555) 123-4567", "555.123.4567", "555/123/4567"])
def test_common_phone_formats_are_accepted(phone):
    from app.schemas.leads import LeadCreate
    assert LeadCreate(name="A", email="a@x.com", phone=phone).phone == "5551234567"


def test_blank_chat_message_is_rejected():
    from app.schemas.chat import ChatRequest
    with pytest.raises(ValidationError):
        ChatRequest(message="  \n ")
    assert ChatRequest(message=" hi ").message == "hi"


@pytest.mark.parametrize("value,expected", [
    ("[]", []), ("", []),
    ('["https://a.com/"]', ["https://a.com"]),
    ("https://a.com/, https://b.com", ["https://a.com", "https://b.com"]),
])
def test_cors_origins_formats(monkeypatch, value, expected):
    from app.core.config import Settings
    monkeypatch.setenv("CORS_ORIGINS", value)
    assert Settings(_env_file=None).cors_origins == expected
