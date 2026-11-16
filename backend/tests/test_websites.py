"""Website lifecycle, domain mapping and ownership isolation."""

from __future__ import annotations

from pathlib import Path

from conftest import ADMIN_PASSWORD, create_site, create_user, login, new_client


def test_create_site_and_filesystem(api, admin):
    site = create_site(api, "example.com")
    assert site["status"] == "active"
    assert site["primary_domain"] == "example.com"
    assert len(site["domains"]) == 1
    assert Path(site["document_root"]).is_dir()
    config = api("GET", f"/api/websites/{site['id']}/config").json()
    assert "server_name example.com" in config["nginx"]
    assert "www.example.com" in config["nginx"]


def test_invalid_and_duplicate_domains(api, admin):
    create_site(api, "example.com")
    duplicate = api("POST", "/api/websites", json={"name": "Other", "domain": "example.com", "runtime": "static"})
    assert duplicate.status_code == 400
    invalid = api("POST", "/api/websites", json={"name": "Bad", "domain": "not a domain", "runtime": "static"})
    assert invalid.status_code == 400


def test_domain_aliases_and_suspension(api, admin):
    site = create_site(api, "example.com")
    added = api("POST", f"/api/websites/{site['id']}/domains", json={"name": "shop.example.com", "kind": "subdomain"})
    assert added.status_code == 200, added.text
    config = api("GET", f"/api/websites/{site['id']}/config").json()
    assert "shop.example.com" in config["nginx"]
    suspended = api("POST", f"/api/websites/{site['id']}/status", json={"status": "suspended"})
    assert suspended.status_code == 200
    config = api("GET", f"/api/websites/{site['id']}/config").json()
    assert "suspended" in config["nginx"]
    assert api("POST", f"/api/websites/{site['id']}/status", json={"status": "active"}).status_code == 200
    primary = site["domains"][0]["id"]
    refused = api("DELETE", f"/api/websites/{site['id']}/domains/{primary}")
    assert refused.status_code == 400


def test_delete_requires_confirmation(api, admin):
    site = create_site(api, "delete.example")
    root = Path(site["document_root"])
    assert api("DELETE", f"/api/websites/{site['id']}").status_code == 400
    deleted = api("DELETE", f"/api/websites/{site['id']}?confirm={site['slug']}")
    assert deleted.status_code == 200
    assert not root.exists()


def test_owner_isolation(admin):
    api = admin["client"].request
    headers = {"X-CSRF-Token": admin["csrf"]}

    def call(method, url, **kwargs):
        return api(method, url, headers=headers, **kwargs)

    owner = create_user(call, "alice", role="user")
    owned = create_site(call, "alice.example", owner_id=owner["id"])
    other = create_site(call, "private.example")
    viewer = new_client()
    assert login(viewer, "alice", ADMIN_PASSWORD).status_code == 200
    listing = viewer.get("/api/websites").json()
    assert [site["id"] for site in listing] == [owned["id"]]
    assert viewer.get(f"/api/websites/{owned['id']}").status_code == 200
    assert viewer.get(f"/api/websites/{other['id']}").status_code == 403
    assert viewer.get(f"/api/websites/{owned['id']}/files").status_code == 200


def test_dns_check_endpoint(api, admin):
    bad = api("GET", "/api/dns/check?name=not_a_domain")
    assert bad.status_code == 400
    site = create_site(api, "dns.example")
    domain_id = site["domains"][0]["id"]
    checked = api("POST", f"/api/domains/{domain_id}/dns-check")
    assert checked.status_code == 200
    assert checked.json()["status"] in {"ok", "pending", "mismatch"}


def test_logs_endpoint(api, admin):
    site = create_site(api, "logs.example")
    response = api("GET", f"/api/websites/{site['id']}/logs?kind=error")
    assert response.status_code == 200
    assert isinstance(response.json()["lines"], list)


def test_unauthenticated_access_denied(client):
    assert client.get("/api/websites").status_code == 401
    assert client.get("/api/dashboard").status_code == 401
