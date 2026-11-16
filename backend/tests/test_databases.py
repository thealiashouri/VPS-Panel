"""Database hosting endpoints using the development SQLite engine."""

from __future__ import annotations

from conftest import create_site


def test_engine_matrix(api, admin):
    engines = api("GET", "/api/databases/engines").json()
    sqlite = next(item for item in engines if item["engine"] == "sqlite")
    assert sqlite["available"] is True


def test_database_lifecycle(api, admin):
    created = api("POST", "/api/databases", json={"name": "app_db", "engine": "sqlite"})
    assert created.status_code == 200, created.text
    record = created.json()
    assert record["name"] == "app_db"
    assert record["db_user"]

    duplicate = api("POST", "/api/databases", json={"name": "app_db", "engine": "sqlite"})
    assert duplicate.status_code == 400

    invalid = api("POST", "/api/databases", json={"name": "bad name!", "engine": "sqlite"})
    assert invalid.status_code == 400

    credentials = api("GET", f"/api/databases/{record['id']}/credentials")
    assert credentials.status_code == 200
    original_password = credentials.json()["password"]

    reset = api("POST", f"/api/databases/{record['id']}/password")
    assert reset.status_code == 200
    assert reset.json()["password"] != original_password

    exported = api("GET", f"/api/databases/{record['id']}/export")
    assert exported.status_code == 200
    assert len(exported.content) > 0

    imported = admin["client"].post(
        f"/api/databases/{record['id']}/import",
        files={"file": ("dump.sqlite3", exported.content)},
        headers={"X-CSRF-Token": admin["csrf"]},
    )
    assert imported.status_code == 200, imported.text

    deleted = api("DELETE", f"/api/databases/{record['id']}")
    assert deleted.status_code == 200
    assert api("GET", f"/api/databases/{record['id']}/credentials").status_code == 404


def test_database_scoped_to_website(admin):
    api = admin["client"].request
    headers = {"X-CSRF-Token": admin["csrf"]}

    def call(method, url, **kwargs):
        return api(method, url, headers=headers, **kwargs)

    from conftest import ADMIN_PASSWORD, create_user, login, new_client

    site = create_site(call, "dbsite.example")
    created = call("POST", "/api/databases", json={"name": "site_db", "engine": "sqlite", "website_id": site["id"]})
    assert created.status_code == 200, created.text

    owner = create_user(call, "dbuser", role="user")
    call("POST", "/api/websites", json={"name": "Owned", "domain": "owned.example", "runtime": "static", "owner_id": owner["id"]})
    other = new_client()
    assert login(other, "dbuser", ADMIN_PASSWORD).status_code == 200
    listing = other.get("/api/databases").json()
    assert all(item["website"] != "dbsite.example" for item in listing)
