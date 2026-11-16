"""Security headers, audit trail, rate limiting and admin protections."""

from __future__ import annotations

from conftest import ADMIN_PASSWORD, create_user, csrf_headers, login, new_client


def test_security_headers(client):
    response = client.get("/api/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"


def test_security_overview(admin, api):
    response = api("GET", "/api/security/overview")
    assert response.status_code == 200
    body = response.json()
    assert "fail2ban" in body and "firewall" in body
    assert body["panel_hardening"]["password_hashing"] == "Argon2id"
    assert isinstance(body["recommendations"], list)


def test_viewer_cannot_read_security_center(admin, api):
    create_user(api, "peek", role="viewer")
    client = new_client()
    assert login(client, "peek", ADMIN_PASSWORD).status_code == 200
    assert client.get("/api/security/overview").status_code == 403
    assert client.get("/api/settings").status_code == 403


def test_audit_log_records_actions(admin, api):
    api("POST", "/api/websites", json={"name": "Audited", "domain": "audit.example", "runtime": "static"})
    entries = api("GET", "/api/logs/audit?action=website.created").json()
    assert any(entry["action"] == "website.created" for entry in entries)
    assert all("password" not in (entry["detail"] or "").lower() for entry in entries)


def test_login_rate_limit(client):
    statuses = []
    for _ in range(22):
        statuses.append(login(client, "ghost", "NoSuchPassword1!").status_code)
    assert 429 in statuses


def test_last_admin_protected(admin):
    client = admin["client"]
    demote = client.patch("/api/users/1", json={"role": "viewer"}, headers=csrf_headers(admin))
    assert demote.status_code == 400
    delete_self = client.delete("/api/users/1", headers=csrf_headers(admin))
    assert delete_self.status_code in (400, 403)


def test_service_control_requires_privileges(api, admin):
    create_user(api, "opless", role="user")
    client = new_client()
    assert login(client, "opless", ADMIN_PASSWORD).status_code == 200
    csrf = client.get("/api/auth/me").json()["csrf_token"]
    response = client.post(
        "/api/monitoring/services/nginx/restart",
        json={"action": "restart"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 403


def test_cron_shell_metacharacters_rejected(api, admin):
    bad = api(
        "POST",
        "/api/monitoring/cron",
        json={"name": "evil", "schedule": "0 3 * * *", "command": "/bin/sh -c 'curl evil'"},
    )
    assert bad.status_code == 400
    good = api(
        "POST",
        "/api/monitoring/cron",
        json={"name": "cleanup", "schedule": "0 3 * * *", "command": "/usr/bin/find /tmp -maxdepth 1 -name stale -delete"},
    )
    assert good.status_code == 200, good.text


def test_privileged_operations_unavailable_on_non_linux(api, admin):
    response = api("POST", "/api/monitoring/services/nginx/restart", json={"action": "restart"})
    if __import__("platform").system() == "Linux":
        assert response.status_code != 401
    else:
        assert response.status_code == 400
        assert "Linux" in response.json()["detail"]
