import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core import session
from app.core.config import Settings, get_settings
from app.core.headers import console_csp

CLIENT_ID = "test-client.apps.googleusercontent.com"
OWNER = "owner@gmail.com"
GOOGLE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PING = "/api/v1/admin/ping"


@pytest.fixture
def google(monkeypatch):
    """Google sign-in on, with our own key standing in for Google's."""
    class Keys:
        def get_signing_key_from_jwt(self, token):
            jwt.get_unverified_header(token)  # raises on garbage, like the real one
            return type("Key", (), {"key": GOOGLE_KEY.public_key()})

    settings = get_settings()
    monkeypatch.setattr(settings, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(settings, "admin_emails", [OWNER, "boss@acme.com"])
    monkeypatch.setattr(session, "google_keys", Keys)
    return settings


def token(key=GOOGLE_KEY, **changes):
    now = int(time.time())
    claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "1", "iat": now,
              "exp": now + 3600, "email": OWNER, "email_verified": True, "name": "The Owner"}
    return jwt.encode({**claims, **changes}, key, algorithm="RS256")


def sign_in(client, credential):
    return client.post("/api/v1/auth/google", json={"credential": credential})


def test_approved_account_gets_in_and_signs_out(client, google):
    assert client.get(PING).status_code == 401
    r = sign_in(client, token(email="Owner@Gmail.com"))
    assert r.status_code == 200 and r.json() == {"email": OWNER, "name": "The Owner"}
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert client.get(PING).status_code == 200
    assert client.get("/api/v1/auth/session").json() == {
        "google_client_id": CLIENT_ID, "user": {"email": OWNER, "name": "The Owner"}, "graph": False}
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get(PING).status_code == 401


def test_cookie_is_https_only_in_production(client, google, monkeypatch):
    monkeypatch.setattr(google, "app_env", "production")
    assert "secure" in sign_in(client, token()).headers["set-cookie"].lower()


@pytest.mark.parametrize("changes", [
    {"email": "stranger@gmail.com"},
    {"email_verified": False},
    {"email": "boss@acme.com"},  # approved, but Google does not vouch for the address
    {"email": None},
])
def test_other_google_accounts_are_refused(client, google, changes):
    r = sign_in(client, token(**changes))
    assert r.status_code == 403 and r.json()["error"] == "no_access"
    assert "set-cookie" not in r.headers and client.get(PING).status_code == 401


def test_workspace_account_gets_in(client, google):
    assert sign_in(client, token(email="boss@acme.com", hd="acme.com")).status_code == 200


@pytest.mark.parametrize("bad", [
    lambda: token(key=OTHER_KEY),                       # not signed by Google
    lambda: token(aud="another-app"),                   # meant for another app
    lambda: token(iss="https://evil.example"),
    lambda: token(exp=int(time.time()) - 3600),
    lambda: jwt.encode({"email": OWNER}, "", algorithm="none"),
    lambda: "garbage",
])
def test_forged_tokens_are_refused(client, google, bad):
    r = sign_in(client, bad())
    assert r.status_code == 401 and "set-cookie" not in r.headers


def test_failed_sign_ins_are_limited(client, google):
    for _ in range(google.admin_fails_per_minute):
        assert sign_in(client, "garbage").status_code == 401
    assert sign_in(client, token()).status_code == 429


def test_google_unreachable_is_a_retry_not_a_failed_attempt(client, google, monkeypatch):
    class Down:
        def get_signing_key_from_jwt(self, token):
            raise jwt.PyJWKClientConnectionError("down")

    monkeypatch.setattr(session, "google_keys", Down)
    for _ in range(google.admin_fails_per_minute + 1):
        assert sign_in(client, token()).status_code == 503


def test_removing_an_email_ends_its_session(client, google, monkeypatch):
    sign_in(client, token())
    monkeypatch.setattr(google, "admin_emails", [])
    assert client.get(PING).status_code == 401
    assert client.get("/api/v1/auth/session").json()["user"] is None


@pytest.mark.parametrize("claims, secret", [
    ({"aud": session.SESSION_AUDIENCE, "sub": OWNER, "exp": 9999999999}, "x" * 40),
    ({"aud": session.SESSION_AUDIENCE, "sub": OWNER, "exp": 1}, None),
    ({"aud": "something-else", "sub": OWNER, "exp": 9999999999}, None),
])
def test_forged_or_expired_cookies_are_refused(client, google, claims, secret):
    value = jwt.encode(claims, secret or session._secret(google), algorithm="HS256")
    client.cookies.set(session.COOKIE, value)
    assert client.get(PING).status_code == 401


def test_expired_sessions_do_not_lock_the_office_out(client, google):
    for _ in range(google.admin_fails_per_minute + 1):
        assert client.get(PING).status_code == 401
    assert sign_in(client, token()).status_code == 200


def test_off_unless_configured(client, admin_headers):
    assert client.get("/api/v1/auth/session").json() == {
        "google_client_id": None, "user": None, "graph": False}
    assert sign_in(client, "anything").status_code == 404
    assert client.get(PING, headers=admin_headers).status_code == 200


def test_console_is_told_when_the_graph_is_set_up(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "neo4j_uri", "neo4j+s://example.test")
    assert client.get("/api/v1/auth/session").json()["graph"] is True


def test_admin_key_still_works_with_google_on(client, google, admin_headers):
    assert client.get(PING, headers=admin_headers).status_code == 200


def test_settings_read_emails_and_refuse_a_short_secret():
    s = Settings(_env_file=None, admin_emails=" A@Gmail.com, b@x.com ,", session_secret="")
    assert s.admin_emails == ["a@gmail.com", "b@x.com"]
    with pytest.raises(ValueError):
        Settings(_env_file=None, session_secret="short")


def test_csp_allows_google_only_when_it_is_on():
    assert "google" not in console_csp(False)
    assert "script-src 'self' https://accounts.google.com/gsi/client;" in console_csp(True)
