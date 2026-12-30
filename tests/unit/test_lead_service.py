import asyncio

import pytest
from pydantic import ValidationError

from app.schemas.leads import LeadCreate
from app.services.lead_service import LeadService, score_lead
from tests.factories import FakeLeadRepo


def lead(**kw):
    data = {"name": "Asha", "email": "asha@example.com"}
    data.update(kw)
    return LeadCreate(**data)


# ---------- scoring (LEAD-2) ----------


@pytest.mark.parametrize("kw,expected", [
    ({}, 30),
    ({"phone": "+91 98765 43210"}, 50),
    ({"interest": "Analytics for my team"}, 50),
    ({"message": "Can I get a quote?"}, 60),
    ({"phone": "9876543210", "interest": "Pro plan", "message": "pricing for 10 seats"}, 100),
])
def test_score(kw, expected):
    assert score_lead(lead(**kw)) == expected


def test_buying_intent_can_come_from_interest():
    # "Pro plan" in the interest field counts as buying intent.
    assert score_lead(lead(interest="Pro plan")) == 30 + 20 + 30


# ---------- LeadCreate ----------


def test_blank_optional_fields_become_none():
    created = lead(phone="  ", interest="", message=" ")
    assert (created.phone, created.interest, created.message) == (None, None, None)


def test_email_is_lowercased_and_name_stripped():
    created = lead(email="Asha@Example.COM", name="  Asha  ")
    assert (created.email, created.name) == ("asha@example.com", "Asha")


@pytest.mark.parametrize("kw", [{"name": "  "}, {"email": "nope"}, {"phone": "abc"},
                                {"message": "x" * 2001}, {"interest": "x" * 501}])
def test_invalid_input_rejected(kw):
    with pytest.raises(ValidationError):
        lead(**kw)


# ---------- capture: one lead per email (LEAD-3) ----------


def run(coro):
    return asyncio.run(coro)


def test_repeat_submission_updates_and_keeps_higher_score():
    repo = FakeLeadRepo()
    service = LeadService(repo)
    run(service.capture(None, lead(phone="9876543210", interest="Pro", message="pricing?")))
    run(service.capture(None, lead(email="ASHA@example.com", name="Asha R")))  # no phone, score 30
    [stored] = repo.items.values()
    assert (stored.name, stored.phone, stored.interest, stored.score) == (
        "Asha R", "9876543210", "Pro", 100)


def test_list_filters_by_min_score():
    repo = FakeLeadRepo()
    service = LeadService(repo)
    run(service.capture(None, lead(email="a@x.com")))                        # 30
    run(service.capture(None, lead(email="b@x.com", phone="9876543210")))   # 50
    assert [x.email for x in run(service.list(None, min_score=50))] == ["b@x.com"]
    assert len(run(service.list(None))) == 2
