import pytest
from fastapi import APIRouter
from pymongo.errors import ServerSelectionTimeoutError

from app.core.errors import LLMError

# ---------- /health ----------

def test_health_is_public(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["app"] == "Provena AI"


def test_health_reports_mongo_down_when_not_connected(client):
    assert client.get("/health").json()["mongo"] == "down"


# ---------- admin key ----------

PING = "/api/v1/admin/ping"


def test_admin_route_without_key_is_401(client):
    r = client.get(PING)
    assert r.status_code == 401
    assert r.json() == {"error": "unauthorized", "message": "Missing or invalid admin key."}


@pytest.mark.parametrize("key", ["wrong-key", "", "test-admin-key "])
def test_admin_route_with_wrong_key_is_401(client, key):
    assert client.get(PING, headers={"X-Admin-Key": key}).status_code == 401


def test_admin_route_with_right_key_is_200(client, admin_headers):
    r = client.get(PING, headers=admin_headers)
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "admin": True}


# ---------- error format ----------

@pytest.fixture
def failing_routes(app):
    """Temporary routes that raise, removed after the test."""
    router = APIRouter(prefix="/_test")

    @router.get("/provena-error")
    def provena_error():
        raise LLMError(provider="groq", attempt=3)

    @router.get("/mongo-error")
    def mongo_error():
        raise ServerSelectionTimeoutError("bad auth : authentication failed")

    @router.get("/unexpected-error")
    def unexpected_error():
        raise RuntimeError("secret internals")

    before = list(app.router.routes)
    app.include_router(router)
    yield
    app.router.routes[:] = before


def test_provena_error_uses_its_status_and_body(client, failing_routes):
    r = client.get("/_test/provena-error")
    assert r.status_code == 503
    assert r.json() == {
        "error": "llm_unavailable",
        "message": "The language model is temporarily unavailable. Please retry.",
        "details": {"provider": "groq", "attempt": 3},
    }


def test_mongo_error_is_503_without_details(client, failing_routes):
    r = client.get("/_test/mongo-error")
    assert r.status_code == 503
    assert r.json()["error"] == "dependency_unavailable"
    assert "auth" not in r.text


def test_unexpected_error_hides_internals(client, failing_routes):
    r = client.get("/_test/unexpected-error")
    assert r.status_code == 500
    assert r.json() == {"error": "internal_error", "message": "An internal error occurred."}
    assert "secret" not in r.text


# ---------- CORS ----------

def test_cors_allows_ui_origin_with_admin_header(monkeypatch):
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import create_app
    monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:5500"]')
    get_settings.cache_clear()
    try:
        client = TestClient(create_app())
    finally:
        monkeypatch.delenv("CORS_ORIGINS")
        get_settings.cache_clear()
    r = client.options(PING, headers={
        "Origin": "http://localhost:5500",
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "X-Admin-Key",
    })
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5500"


def test_cors_rejects_unknown_origin(client):
    r = client.options(PING, headers={
        "Origin": "https://evil.example",
        "Access-Control-Request-Method": "GET",
    })
    assert "access-control-allow-origin" not in r.headers


def test_health_answers_head_for_uptime_monitors(client):
    assert client.head("/health").status_code == 200


def test_oversized_bodies_are_refused_before_auth_and_parsing(client):
    big = b"x" * (65 * 1024)
    r = client.post("/api/v1/chat", content=big)
    assert r.status_code == 413 and r.json()["error"] == "payload_too_large"
    # Without a declared length the bytes are counted as they arrive.
    assert client.post("/api/v1/chat", content=iter([big]),
                       headers={"content-type": "application/json"}).status_code == 413
    # Uploads get more room: this one is only stopped by the missing key.
    assert client.post("/api/v1/sources/upload", files={"file": ("a.csv", big)}).status_code == 401


def test_docs_work_in_development_and_are_off_in_production(client, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import create_app

    assert "Content-Security-Policy" not in client.get("/docs").headers
    prod = get_settings().model_copy(update={"app_env": "production"})
    monkeypatch.setattr("app.main.get_settings", lambda: prod)
    live = TestClient(create_app(ui_dir=tmp_path / "x"))
    assert [live.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
