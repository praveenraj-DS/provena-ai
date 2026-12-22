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


# --- Which IP the limits count --------------------------------------------------

from starlette.requests import Request

from app.core.rate_limit import client_ip


def _request(headers: dict[str, str], peer: str = "10.0.0.1") -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": raw, "client": (peer, 1234)})


def _settings(**kw):
    return get_settings().model_copy(update=kw)


def test_without_proxy_trust_headers_are_ignored():
    req = _request({"True-Client-IP": "8.8.8.8", "X-Forwarded-For": "6.6.6.6"})
    assert client_ip(req, _settings(trust_proxy=False)) == "10.0.0.1"


def test_behind_proxy_uses_the_header_the_proxy_overwrites():
    # As seen on Render: the visitor prepended a fake X-Forwarded-For entry.
    req = _request({"X-Forwarded-For": "6.6.6.6, 103.120.51.74, 172.71.195.93",
                    "True-Client-IP": "103.120.51.74"})
    assert client_ip(req, _settings(trust_proxy=True)) == "103.120.51.74"


def test_fake_x_forwarded_for_alone_is_never_trusted():
    req = _request({"X-Forwarded-For": "6.6.6.6"})
    assert client_ip(req, _settings(trust_proxy=True)) == "10.0.0.1"


def test_client_ip_header_is_configurable():
    req = _request({"X-Real-IP": "5.5.5.5", "True-Client-IP": "8.8.8.8"})
    s = _settings(trust_proxy=True, client_ip_header="x-real-ip")
    assert client_ip(req, s) == "5.5.5.5"


def test_chat_does_not_reveal_the_admin_key_to_a_guesser(client, services, admin_headers):
    for i in range(max(LIMIT, ADMIN_FAILS) + 1):
        r = chat(client, headers={"X-Admin-Key": f"guess-{i}"})
    assert r.status_code == 429
    # The right key must look exactly like a wrong one now.
    assert chat(client, headers=admin_headers).status_code == 429
    # And those guesses count towards the admin lockout.
    assert client.get("/api/v1/admin/ping", headers=admin_headers).status_code == 429


def test_ipv6_addresses_in_one_network_count_together():
    s = _settings(trust_proxy=True)
    a = client_ip(_request({"True-Client-IP": "2001:db8:1:2::1"}), s)
    assert a == client_ip(_request({"True-Client-IP": "2001:db8:1:2:ffff::9"}), s)
    assert a != client_ip(_request({"True-Client-IP": "2001:db8:1:3::1"}), s)
    assert client_ip(_request({"True-Client-IP": "::ffff:8.8.8.8"}), s) == "8.8.8.8"


def test_sliding_window_forgets_old_clients(monkeypatch):
    monkeypatch.setattr("app.core.rate_limit.MAX_KEYS", 3)
    now = [0.0]
    w = SlidingWindow(limit=2, window=60, clock=lambda: now[0])
    for ip in "abc":
        w.hit(ip)
    now[0] = 61
    w.hit("d")
    assert list(w._events) == ["d"]
