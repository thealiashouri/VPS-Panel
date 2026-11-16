"""Authentication, MFA, CSRF and API token behaviour."""

from __future__ import annotations

import pyotp

from conftest import ADMIN_PASSWORD, create_user, csrf_headers, login, new_client


def test_setup_login_logout(client):
    token = __import__("panel.config", fromlist=["settings"]).settings.read_or_create_setup_token()
    response = client.post(
        "/api/setup",
        json={"token": token, "username": "root", "email": "root@example.com", "password": ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "admin"
    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": response.json()["csrf_token"]}).status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_setup_requires_token_and_runs_once(client):
    bad = client.post(
        "/api/setup",
        json={"token": "x" * 32, "username": "root", "email": "root@example.com", "password": ADMIN_PASSWORD},
    )
    assert bad.status_code == 403
    settings = __import__("panel.config", fromlist=["settings"]).settings
    good = client.post(
        "/api/setup",
        json={"token": settings.read_or_create_setup_token(), "username": "root",
              "email": "root@example.com", "password": ADMIN_PASSWORD},
    )
    assert good.status_code == 200
    again = client.post(
        "/api/setup",
        json={"token": settings.read_or_create_setup_token(), "username": "other",
              "email": "other@example.com", "password": ADMIN_PASSWORD},
    )
    assert again.status_code == 403


def test_failed_logins_lock_account(admin):
    client = new_client()
    for _ in range(5):
        response = login(client, "admin", "WrongPassword123!")
        assert response.status_code == 401
    locked = login(client, "admin", "WrongPassword123!")
    assert locked.status_code == 423
    ok = login(client, "admin", ADMIN_PASSWORD)
    assert ok.status_code == 423


def test_csrf_required_for_cookie_mutations(admin):
    response = admin["client"].post(
        "/api/websites", json={"name": "NoCsrf", "domain": "nocsrf.example", "runtime": "static"}
    )
    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]


def test_viewer_is_read_only(admin, api):
    create_user(api, "viewer", role="viewer")
    client = new_client()
    assert login(client, "viewer", ADMIN_PASSWORD).status_code == 200
    assert client.get("/api/dashboard").status_code == 200
    denied = client.post(
        "/api/websites",
        json={"name": "ViewerSite", "domain": "viewer.example", "runtime": "static"},
        headers={"X-CSRF-Token": client.get("/api/auth/me").json()["csrf_token"]},
    )
    assert denied.status_code == 403


def test_password_change(admin):
    client = admin["client"]
    wrong = client.post(
        "/api/auth/password",
        json={"current_password": "nope", "new_password": "AnotherStrongPass1!"},
        headers=csrf_headers(admin),
    )
    assert wrong.status_code == 400
    weak = client.post(
        "/api/auth/password",
        json={"current_password": ADMIN_PASSWORD, "new_password": "short"},
        headers=csrf_headers(admin),
    )
    assert weak.status_code in (400, 422)
    changed = client.post(
        "/api/auth/password",
        json={"current_password": ADMIN_PASSWORD, "new_password": "AnotherStrongPass1!"},
        headers=csrf_headers(admin),
    )
    assert changed.status_code == 200
    fresh = new_client()
    assert login(fresh, "admin", ADMIN_PASSWORD).status_code == 401
    assert login(fresh, "admin", "AnotherStrongPass1!").status_code == 200


def test_totp_enrollment_and_login(admin):
    client = admin["client"]
    setup = client.post("/api/auth/totp/setup", headers=csrf_headers(admin))
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    code = pyotp.TOTP(secret).now()
    enabled = client.post(
        "/api/auth/totp/enable",
        json={"code": code, "password": ADMIN_PASSWORD},
        headers=csrf_headers(admin),
    )
    assert enabled.status_code == 200, enabled.text
    client.post("/api/auth/logout", headers=csrf_headers(admin))
    fresh = new_client()
    assert login(fresh, "admin", ADMIN_PASSWORD).status_code == 401
    assert login(fresh, "admin", ADMIN_PASSWORD, totp="000000").status_code == 401
    assert login(fresh, "admin", ADMIN_PASSWORD, totp=pyotp.TOTP(secret).now()).status_code == 200


def test_api_tokens_scopes_and_revocation(admin):
    created = admin["client"].post(
        "/api/tokens",
        json={"name": "read-only", "scopes": ["read"], "expires_in_days": 5},
        headers=csrf_headers(admin),
    )
    assert created.status_code == 200
    token = created.json()["token"]
    reader = new_client()
    headers = {"Authorization": f"Bearer {token}"}
    assert reader.get("/api/websites", headers=headers).status_code == 200
    denied = reader.post(
        "/api/websites",
        json={"name": "TokenSite", "domain": "token.example", "runtime": "static"},
        headers=headers,
    )
    assert denied.status_code == 403
    token_id = created.json()["id"]
    revoked = admin["client"].delete(f"/api/tokens/{token_id}", headers=csrf_headers(admin))
    assert revoked.status_code == 200
    assert reader.get("/api/websites", headers=headers).status_code == 401


def test_session_revocation(admin):
    second = new_client()
    assert login(second, "admin", ADMIN_PASSWORD).status_code == 200
    sessions = admin["client"].get("/api/auth/sessions").json()
    other = [s for s in sessions if not s["current"]]
    assert other
    response = admin["client"].delete(f"/api/auth/sessions/{other[0]['id']}", headers=csrf_headers(admin))
    assert response.status_code == 200
    assert second.get("/api/auth/me").status_code == 401
