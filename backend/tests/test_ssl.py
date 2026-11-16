"""TLS certificate import validation and revocation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from conftest import create_site


def make_certificate(domain: str = "ssl.example", *, days: int = 90, expired: bool = False, key=None):
    key = key or rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(UTC)
    not_before = now - timedelta(days=120) if expired else now - timedelta(days=1)
    not_after = now - timedelta(days=30) if expired else now + timedelta(days=days)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, domain)])
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(domain), x509.DNSName(f"www.{domain}")]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_pem = certificate.public_bytes(serialization.Encoding.PEM).decode()
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return cert_pem, key_pem


def test_manual_certificate_import(api, admin):
    site = create_site(api, "ssl.example")
    cert_pem, key_pem = make_certificate()
    response = api("POST", f"/api/websites/{site['id']}/ssl/manual",
                   json={"certificate": cert_pem, "private_key": key_pem})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "active"
    assert body["provider"] == "manual"
    detail = api("GET", f"/api/websites/{site['id']}").json()
    assert detail["ssl_enabled"] is True
    listed = api("GET", "/api/certificates").json()
    assert any(item["website_id"] == site["id"] for item in listed)


def test_key_mismatch_rejected(api, admin):
    site = create_site(api, "mismatch.example")
    cert_pem, _ = make_certificate("mismatch.example")
    _, other_key = make_certificate("mismatch.example")
    response = api("POST", f"/api/websites/{site['id']}/ssl/manual",
                   json={"certificate": cert_pem, "private_key": other_key})
    assert response.status_code == 400
    assert "does not match" in response.json()["detail"]


def test_expired_certificate_rejected(api, admin):
    site = create_site(api, "expired.example")
    cert_pem, key_pem = make_certificate("expired.example", expired=True)
    response = api("POST", f"/api/websites/{site['id']}/ssl/manual",
                   json={"certificate": cert_pem, "private_key": key_pem})
    assert response.status_code == 400


def test_certificate_must_cover_site_domain(api, admin):
    site = create_site(api, "covered.example")
    cert_pem, key_pem = make_certificate("different.example")
    response = api("POST", f"/api/websites/{site['id']}/ssl/manual",
                   json={"certificate": cert_pem, "private_key": key_pem})
    assert response.status_code == 400
    assert "does not cover" in response.json()["detail"]


def test_revoke_clears_https(api, admin):
    site = create_site(api, "revoke.example")
    cert_pem, key_pem = make_certificate("revoke.example")
    created = api("POST", f"/api/websites/{site['id']}/ssl/manual",
                  json={"certificate": cert_pem, "private_key": key_pem})
    cert_id = created.json()["id"]
    revoked = api("POST", f"/api/certificates/{cert_id}/revoke")
    assert revoked.status_code == 200, revoked.text
    assert api("GET", f"/api/websites/{site['id']}").json()["ssl_enabled"] is False
    certs = api("GET", "/api/certificates").json()
    record = next(item for item in certs if item["id"] == cert_id)
    assert record["status"] == "revoked"


def test_prerequisites_endpoint(api, admin):
    site = create_site(api, "prereq.example")
    response = api("GET", f"/api/websites/{site['id']}/ssl/prerequisites")
    assert response.status_code == 200
    body = response.json()
    assert body["checks"][0]["domain"] == "prereq.example"
    assert "certbot" in body
