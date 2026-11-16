"""Backup creation, encryption, verification, retention and restore."""

from __future__ import annotations

from pathlib import Path

from conftest import create_site


def _write(api, site, path: str, content: str):
    response = api("PUT", f"/api/websites/{site['id']}/files/content", json={"path": path, "content": content})
    assert response.status_code == 200, response.text


def test_site_backup_verify_and_restore(api, admin):
    site = create_site(api, "backup.example")
    _write(api, site, "index.html", "original-content")
    created = api("POST", "/api/backups", json={"kind": "site", "target_id": site["id"]})
    assert created.status_code == 200, created.text
    backup = created.json()
    assert backup["status"] == "verified"
    assert backup["encrypted"] is True
    assert len(backup["sha256"]) == 64
    raw = Path(created.json()["label"]) if False else None
    listing = api("GET", "/api/backups").json()
    record = next(item for item in listing if item["id"] == backup["id"])
    assert record["status"] == "verified"

    _write(api, site, "index.html", "modified-content")
    restored = api("POST", f"/api/backups/{backup['id']}/restore")
    assert restored.status_code == 200, restored.text
    assert (Path(site["document_root"]) / "index.html").read_text() == "original-content"
    assert restored.json()["safety_backup_id"]

    verified = api("POST", f"/api/backups/{backup['id']}/verify")
    assert verified.status_code == 200
    assert verified.json()["status"] == "verified"


def test_encrypted_backup_does_not_leak_content(api, admin):
    site = create_site(api, "secret.example")
    _write(api, site, "secret.txt", "TOP-SECRET-MARKER")
    backup = api("POST", "/api/backups", json={"kind": "site", "target_id": site["id"]}).json()
    from panel.db import SessionLocal
    from panel.models import Backup

    db = SessionLocal()
    try:
        record = db.get(Backup, backup["id"])
        data = Path(record.path).read_bytes()
    finally:
        db.close()
    assert b"TOP-SECRET-MARKER" not in data
    assert data.startswith(b"VPSPBK1\n")


def test_tampered_backup_fails_verification(api, admin):
    site = create_site(api, "tamper.example")
    _write(api, site, "file.txt", "data")
    backup = api("POST", "/api/backups", json={"kind": "site", "target_id": site["id"]}).json()
    from panel.db import SessionLocal
    from panel.models import Backup

    db = SessionLocal()
    try:
        record = db.get(Backup, backup["id"])
        path = Path(record.path)
    finally:
        db.close()
    data = bytearray(path.read_bytes())
    data[-10] ^= 0xFF
    path.write_bytes(bytes(data))
    response = api("POST", f"/api/backups/{backup['id']}/verify")
    assert response.status_code == 400
    assert "integrity" in response.json()["detail"].lower()


def test_retention_keeps_newest_and_one_copy(api, admin):
    site = create_site(api, "retention.example")
    _write(api, site, "index.html", "v1")
    schedule = api("PUT", "/api/backups/settings/schedule", json={"retention": 2})
    assert schedule.status_code == 200
    ids = []
    for index in range(4):
        _write(api, site, "index.html", f"v{index}")
        response = api("POST", "/api/backups", json={"kind": "site", "target_id": site["id"]})
        assert response.status_code == 200, response.text
        ids.append(response.json()["id"])
    listing = [item for item in api("GET", "/api/backups").json() if item["kind"] == "site"]
    verified = [item for item in listing if item["status"] == "verified"]
    assert len(verified) == 2
    assert ids[-1] in [item["id"] for item in verified]
    pruned = [item for item in listing if item["status"] == "pruned"]
    assert pruned


def test_panel_backup_and_database_backup(api, admin):
    panel = api("POST", "/api/backups", json={"kind": "panel"})
    assert panel.status_code == 200, panel.text
    assert panel.json()["status"] == "verified"

    created = api("POST", "/api/databases", json={"name": "backup_db", "engine": "sqlite"})
    assert created.status_code == 200, created.text
    db_id = created.json()["id"]
    backup = api("POST", "/api/backups", json={"kind": "database", "target_id": db_id})
    assert backup.status_code == 200, backup.text
    restored = api("POST", f"/api/backups/{backup.json()['id']}/restore")
    assert restored.status_code == 200, restored.text
    assert restored.json()["restored"] == "database"


def test_backup_requires_target(api, admin):
    response = api("POST", "/api/backups", json={"kind": "site"})
    assert response.status_code == 400
    missing = api("POST", "/api/backups", json={"kind": "site", "target_id": 9999})
    assert missing.status_code == 404
