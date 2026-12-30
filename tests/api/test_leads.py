import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_lead_service
from app.services.lead_service import LeadService
from tests.factories import FakeLeadRepo

URL = "/api/v1/leads"


@pytest.fixture
def repo(app):
    repo = FakeLeadRepo()
    app.dependency_overrides[get_lead_service] = lambda: LeadService(repo)
    yield repo
    app.dependency_overrides.clear()


@pytest.fixture
def client(client, admin_headers):
    client.headers.update(admin_headers)
    return client


def test_submit_echoes_nothing(client, repo):
    r = client.post(URL, json={"name": "Asha", "email": "asha@example.com",
                               "phone": "+91 98765-43210", "message": "Can I book a demo?"})
    assert r.status_code == 202
    assert r.json() == {"status": "received"}
    assert repo.items[None, "asha@example.com"].score == 80


def test_resubmit_does_not_reveal_stored_data(client, repo):
    client.post(URL, json={"name": "Asha", "email": "asha@example.com", "phone": "9876543210"})
    r = client.post(URL, json={"name": "Someone", "email": "asha@example.com"})
    assert r.json() == {"status": "received"}
    assert "9876543210" not in r.text


def test_submit_validates(client, repo):
    r = client.post(URL, json={"name": "Asha", "email": "not-an-email"})
    assert r.status_code == 422


def test_leads_need_a_sign_in(app, repo):
    anyone = TestClient(app)
    assert anyone.get(URL).status_code == 401
    assert anyone.post(URL, json={"name": "A", "email": "a@x.com"}).status_code == 401
    assert repo.items == {}


def test_list_with_min_score(client, repo, admin_headers):
    client.post(URL, json={"name": "A", "email": "a@x.com"})
    client.post(URL, json={"name": "B", "email": "b@x.com", "message": "pricing please"})
    all_leads = client.get(URL, headers=admin_headers).json()
    assert {x["email"] for x in all_leads} == {"a@x.com", "b@x.com"}
    hot = client.get(URL, params={"min_score": 60}, headers=admin_headers).json()
    assert [(x["email"], x["score"]) for x in hot] == [("b@x.com", 60)]


@pytest.mark.parametrize("bad", [-1, 101])
def test_min_score_range(client, repo, admin_headers, bad):
    assert client.get(URL, params={"min_score": bad}, headers=admin_headers).status_code == 422
