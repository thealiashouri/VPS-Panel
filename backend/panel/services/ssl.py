"""TLS certificate lifecycle (Let's Encrypt via certbot, plus manual imports)."""

from __future__ import annotations

from datetime import datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import privileged
from ..config import settings
from ..models import Certificate, Website, utcnow
from . import dns, nginx
from .websites import WebsiteService


class CertificateError(ValueError):
    pass


def _load_cert(pem: str) -> x509.Certificate:
    try:
        return x509.load_pem_x509_certificate(pem.encode())
    except Exception as exc:
        raise CertificateError("Could not parse the PEM certificate") from exc


def _load_key(pem: str):
    try:
        return serialization.load_pem_private_key(pem.encode(), password=None)
    except Exception as exc:
        raise CertificateError("Could not parse the PEM private key (encrypted keys are not supported)") from exc


def _public_der(key) -> bytes:
    try:
        if hasattr(key, "public_key"):
            key = key.public_key()
        return key.public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    except Exception as exc:
        raise CertificateError("Unsupported key type") from exc


def _cert_to_record(website: Website, cert: x509.Certificate, provider: str) -> Certificate:
    expires = cert.not_valid_after_utc.replace(tzinfo=None)
    if expires <= utcnow():
        raise CertificateError("The certificate has already expired")
    try:
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        names = [cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)[0].value]
    return Certificate(
        website_id=website.id,
        domains=__import__("json").dumps(sorted(set(names))),
        provider=provider,
        status="active",
        issued_at=cert.not_valid_before_utc.replace(tzinfo=None),
        expires_at=expires,
    )


def install_manual(website: Website, cert_pem: str, key_pem: str, db: Session) -> Certificate:
    cert = _load_cert(cert_pem)
    key = _load_key(key_pem)
    if _public_der(key) != _public_der(cert.public_key()):
        raise CertificateError("The private key does not match the certificate")
    names = []
    try:
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        names = []
    site_names = set(nginx.site_domains(website))
    if names and not site_names.intersection({n.lower() for n in names}):
        raise CertificateError("The certificate does not cover any domain assigned to this website")

    record = _cert_to_record(website, cert, "manual")
    directory = settings.ssl_dir / website.slug
    directory.mkdir(parents=True, exist_ok=True)
    cert_path = directory / "fullchain.pem"
    key_path = directory / "privkey.pem"
    cert_path.write_text(cert_pem.strip() + "\n", encoding="utf-8")
    key_path.write_text(key_pem.strip() + "\n", encoding="utf-8")
    key_path.chmod(0o600)
    cert_path.chmod(0o644)
    record.cert_path = str(cert_path)
    record.key_path = str(key_path)
    for existing in website.certificates:
        if existing.status == "active":
            existing.status = "superseded"
    db.add(record)
    website.ssl_enabled = True
    db.commit()
    WebsiteService(db).stage_config(website)
    return record


def check_prerequisites(website: Website, expected_ip: str | None) -> list[dict]:
    results = [dns.check_domain(name, expected_ip) for name in nginx.site_domains(website)]
    return results


def issue_letsencrypt(db: Session, website: Website, *, email: str, expected_ip: str | None, allow_mismatch: bool = False) -> Certificate:
    if not privileged.is_linux():
        raise CertificateError(
            "Let's Encrypt issuance requires a Linux server with certbot; import a certificate manually instead."
        )
    if not privileged.is_root():
        raise CertificateError("The panel must run as root to issue certificates")
    checks = check_prerequisites(website, expected_ip)
    failing = [c for c in checks if c["status"] != "ok"]
    if failing and not allow_mismatch:
        detail = "; ".join(f"{c['domain']}: {c['detail']}" for c in failing)
        raise CertificateError(f"DNS prerequisites are not met. {detail}")
    domains = [c["domain"] for c in checks]
    root = settings.sites_dir / website.slug
    challenge = root / ".well-known" / "acme-challenge"
    challenge.mkdir(parents=True, exist_ok=True)
    result = privileged.certbot_issue(domains, email, root)
    cert_pem = ""
    key_pem = ""
    try:
        from pathlib import Path

        cert_pem = Path(result["cert_path"]).read_text(encoding="utf-8")
        key_pem = Path(result["key_path"]).read_text(encoding="utf-8")
    except OSError:
        # certbot succeeded but files are root-only; record the paths and expiry by reading via openssl.
        cert_pem = ""

    if cert_pem and key_pem:
        record = install_manual(website, cert_pem, key_pem, db)
        record.provider = "letsencrypt"
        record.cert_path = result["cert_path"]
        record.key_path = result["key_path"]
        db.commit()
        return record

    record = Certificate(
        website_id=website.id,
        domains=__import__("json").dumps(domains),
        provider="letsencrypt",
        status="active",
        cert_path=result["cert_path"],
        key_path=result["key_path"],
        issued_at=utcnow(),
        expires_at=utcnow() + timedelta(days=90),
    )
    website.ssl_enabled = True
    db.add(record)
    db.commit()
    WebsiteService(db).stage_config(website)
    return record


def refresh_status(db: Session, record: Certificate) -> Certificate:
    from pathlib import Path

    if record.cert_path and Path(record.cert_path).exists():
        try:
            cert = _load_cert(Path(record.cert_path).read_text(encoding="utf-8"))
            record.expires_at = cert.not_valid_after_utc.replace(tzinfo=None)
            record.status = "expired" if record.expires_at <= utcnow() else "active"
        except (OSError, CertificateError):
            record.status = "unknown"
    elif record.expires_at and record.expires_at <= utcnow():
        record.status = "expired"
    db.commit()
    return record


def revoke(db: Session, record: Certificate, *, remove_files: bool = False) -> None:
    if record.provider == "letsencrypt" and record.cert_path:
        privileged.certbot_revoke(record.cert_path)
    record.status = "revoked"
    website = db.get(Website, record.website_id)
    remaining = [
        c for c in db.scalars(select(Certificate).where(Certificate.website_id == record.website_id, Certificate.id != record.id))
        if c.status == "active"
    ]
    if website and not remaining:
        website.ssl_enabled = False
        WebsiteService(db).stage_config(website)
    if remove_files and record.cert_path and record.cert_path.startswith(str(settings.ssl_dir)):
        from pathlib import Path

        Path(record.cert_path).unlink(missing_ok=True)
        if record.key_path:
            Path(record.key_path).unlink(missing_ok=True)
    db.commit()


def renew_due(db: Session, days: int = 20) -> int:
    """Renew Let's Encrypt certificates expiring within ``days``."""
    renewed = 0
    threshold = utcnow() + timedelta(days=days)
    records = list(db.scalars(select(Certificate).where(Certificate.provider == "letsencrypt", Certificate.status == "active")))
    for record in records:
        refresh_status(db, record)
        if not record.expires_at or record.expires_at > threshold:
            continue
        website = db.get(Website, record.website_id)
        if website is None:
            continue
        try:
            privileged.certbot_issue(record.domain_list(), "admin@localhost", settings.sites_dir / website.slug)
            record.expires_at = utcnow() + timedelta(days=90)
            record.status = "active"
            renewed += 1
        except privileged.PrivilegedError:
            record.status = "renewal-failed"
        db.commit()
    return renewed
