"""Test fixtures.

The panel reads its configuration at import time, so the test data directory is
created before any ``panel`` module is imported.
"""

from __future__ import annotations

import os
import tempfile

TEST_DATA = tempfile.mkdtemp(prefix="vpspanel-test-")
os.environ.update(
    {
        "PANEL_DATA_DIR": TEST_DATA,
        "PANEL_ENVIRONMENT": "development",
        "PANEL_SECURE_COOKIES": "false",
        "PANEL_DISABLE_SCHEDULER": "1",
        "PANEL_ALLOWED_ORIGINS": "",
        "PANEL_ENABLE_SQLITE_ENGINE": "1",
        "PANEL_SETUP_TOKEN": "",
        "PANEL_SESSION_HOURS": "12",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from panel.config import settings  # noqa: E402
from panel.db import Base, engine  # noqa: E402
from panel.main import app  # noqa: E402

ADMIN_PASSWORD = "CorrectHorseBattery9!"


@pytest.fixture()
def client():
    from panel.security import rate_limiter

    rate_limiter._hits.clear()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def admin(client):
    token = settings.read_or_create_setup_token()
    response = client.post(
        "/api/setup",
        json={
            "token": token,
            "username": "admin",
            "email": "admin@example.com",
            "password": ADMIN_PASSWORD,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    return {"client": client, "csrf": payload["csrf_token"], "user": payload["user"]}


@pytest.fixture()
def api(admin):
    def call(method: str, url: str, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        headers.setdefault("X-CSRF-Token", admin["csrf"])
        return admin["client"].request(method, url, headers=headers, **kwargs)

    return call


def new_client() -> TestClient:
    return TestClient(app)


def login(client: TestClient, username: str, password: str, totp: str | None = None):
    payload = {"username": username, "password": password}
    if totp:
        payload["totp_code"] = totp
    return client.post("/api/auth/login", json=payload)


def create_site(api, domain: str = "example.com", runtime: str = "static", **extra):
    body = {"name": domain.split(".")[0].title(), "domain": domain, "runtime": runtime}
    body.update(extra)
    response = api("POST", "/api/websites", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def csrf_headers(admin) -> dict:
    return {"X-CSRF-Token": admin["csrf"]}


def create_user(api, username: str, role: str = "viewer", password: str = ADMIN_PASSWORD) -> dict:
    response = api(
        "POST",
        "/api/users",
        json={"username": username, "email": f"{username}@example.com", "password": password, "role": role},
    )
    assert response.status_code == 200, response.text
    return response.json()
