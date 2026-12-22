from fastapi.testclient import TestClient

from app.main import create_app


def build(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>console</title>")
    (tmp_path / "widget.js").write_text("console.log('widget')")
    return TestClient(create_app(ui_dir=tmp_path), raise_server_exceptions=False)


def test_console_and_widget_are_served(tmp_path):
    client = build(tmp_path)
    r = client.get("/")
    assert r.status_code == 200 and "console" in r.text
    r = client.get("/widget.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]


def test_api_routes_still_win_over_ui(tmp_path):
    client = build(tmp_path)
    assert client.get("/health").headers["content-type"].startswith("application/json")
    assert client.get("/api/v1/leads").status_code == 401  # admin route, not a static file


def test_api_runs_without_built_ui(tmp_path):
    client = TestClient(create_app(ui_dir=tmp_path / "missing"), raise_server_exceptions=False)
    assert client.get("/").status_code == 404
    assert client.get("/health").status_code == 200


def test_security_headers(tmp_path):
    client = build(tmp_path)
    page = client.get("/")
    assert page.headers["X-Content-Type-Options"] == "nosniff"
    assert page.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
    api = client.get("/health")
    assert api.headers["X-Content-Type-Options"] == "nosniff"
    assert "Content-Security-Policy" not in api.headers


def test_pages_are_rechecked_and_hashed_assets_cached(tmp_path):
    client = build(tmp_path)
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc.js").write_text("1")
    assert client.get("/").headers["Cache-Control"] == "no-cache"
    assert client.get("/widget.js").headers["Cache-Control"] == "no-cache"
    assert "immutable" in client.get("/assets/index-abc.js").headers["Cache-Control"]
    missing = client.get("/assets/old.js")
    assert missing.status_code == 404 and "immutable" not in missing.headers.get("Cache-Control", "")
