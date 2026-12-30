"""Shared test setup.

Test settings are set as environment variables before the app is imported, so
tests never use the real keys in .env and never need network access.
"""

import os

TEST_ADMIN_KEY = "test-admin-key"

os.environ.update({
    "ADMIN_API_KEY": TEST_ADMIN_KEY,
    "GROQ_API_KEY": "test-groq-key",
    "PINECONE_API_KEY": "test-pinecone-key",
    "MONGO_URI": "mongodb://127.0.0.1:1",  # nothing listens here
    # Google sign-in off, whatever .env says; tests that need it turn it on.
    "GOOGLE_CLIENT_ID": "",
    "ADMIN_EMAILS": "",
    "SESSION_SECRET": "",
    "NEO4J_URI": "",
    "STARTER_QUESTIONS": "",
    "PINECONE_NAMESPACE": "default",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.main import create_app  # noqa: E402


@pytest.fixture
def app(tmp_path):
    # A fresh app per test, without the built UI, so tests never depend on
    # whether `npm run build` has been run.
    return create_app(ui_dir=tmp_path / "no-ui")


@pytest.fixture
def client(app):
    # Not used as a context manager, so startup (MongoDB connect) does not run.
    # raise_server_exceptions=False lets tests see the 500 response body.
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def admin_headers():
    return {"X-Admin-Key": TEST_ADMIN_KEY}
