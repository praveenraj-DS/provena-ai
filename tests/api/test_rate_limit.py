import pytest

from app.api.deps import get_chat_service, get_lead_service
from app.core.config import get_settings
from app.core.rate_limit import SlidingWindow
from app.services.chat_service import ChatService
from app.services.lead_service import LeadService
from tests.factories import FakeLeadRepo
from tests.unit.test_chat_service import PRO, FakeLLM, FakeSearch, ok

LIMIT = get_settings().rate_limit_per_minute
ADMIN_FAILS = get_settings().admin_fails_per_minute


@pytest.fixture
def services(app):
    app.dependency_overrides[get_chat_service] = lambda: ChatService(
        FakeSearch([PRO]), FakeLLM(*[ok()] * 100))
    app.dependency_overrides[get_lead_service] = lambda: LeadService(FakeLeadRepo())
    yield
    app.dependency_overrides.clear()


def chat(client, **kw):
    return client.post("/api/v1/chat", json={"message": "What does Pro cost?"}, **kw)


def test_public_routes_share_a_per_minute_limit(client, services):
    for _ in range(LIMIT - 1):
        assert chat(client).status_code == 200
    lead = client.post("/api/v1/leads", json={"name": "A", "email": "a@x.com"})
    assert lead.status_code == 202  # request number LIMIT, still allowed
    r = chat(client)
    assert r.status_code == 429
    assert r.json()["error"] == "rate_limited"
    assert 1 <= int(r.headers["Retry-After"]) <= 60
    assert client.post("/api/v1/leads", json={"name": "A", "email": "a@x.com"}).status_code == 429


def test_owner_with_admin_key_is_not_limited(client, services, admin_headers):
    for _ in range(LIMIT + 5):
        assert chat(client, headers=admin_headers).status_code == 200


def test_health_is_not_limited(client):
    for _ in range(LIMIT + 5):
        assert client.get("/health").status_code == 200


def test_wrong_admin_keys_lock_out_that_ip(client, admin_headers):
    bad = {"X-Admin-Key": "guess"}
    for _ in range(ADMIN_FAILS):
        assert client.get("/api/v1/leads", headers=bad).status_code == 401
    r = client.get("/api/v1/leads", headers=bad)
    assert r.status_code == 429 and "Retry-After" in r.headers
    # Even the right key waits out the lockout, so guessing gains nothing.
    assert client.get("/api/v1/admin/ping", headers=admin_headers).status_code == 429


def test_sliding_window_frees_up_after_the_window():
    now = [0.0]
    w = SlidingWindow(limit=2, window=60, clock=lambda: now[0])
    assert w.hit("ip") == 0 and w.hit("ip") == 0
    assert w.hit("ip") == 60
    now[0] = 30
    assert w.hit("ip") == 30
    now[0] = 60
    assert w.hit("ip") == 0          # first event expired
    assert w.hit("other") == 0       # keys are independent
