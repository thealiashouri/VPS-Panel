"""Response serializers shared by API routers."""

from __future__ import annotations

from ..models import AuditLog, Backup, Certificate, DatabaseInstance, Domain, SystemEvent, User, Website


def iso(value) -> str | None:
    return value.isoformat() if value else None


def user_public(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "totp_enabled": user.totp_enabled,
        "last_login_at": iso(user.last_login_at),
        "created_at": iso(user.created_at),
    }


def domain_dict(domain: Domain) -> dict:
    return {
        "id": domain.id,
        "website_id": domain.website_id,
        "name": domain.name,
        "kind": domain.kind,
        "redirect_www": domain.redirect_www,
        "force_https": domain.force_https,
        "dns_status": domain.dns_status,
        "dns_detail": domain.dns_detail,
        "last_checked_at": iso(domain.last_checked_at),
    }


def website_dict(website: Website, *, include_domains: bool = True) -> dict:
    certificates = [c for c in getattr(website, "certificates", []) if c.status == "active"]
    certificate = None
    if certificates:
        latest = sorted(certificates, key=lambda c: c.id)[-1]
        certificate = {
            "id": latest.id,
            "provider": latest.provider,
            "expires_at": iso(latest.expires_at),
            "status": latest.status,
        }
    return {
        "id": website.id,
        "name": website.name,
        "slug": website.slug,
        "primary_domain": website.primary_domain,
        "document_root": website.document_root,
        "owner_id": website.owner_id,
        "owner": website.owner.username if website.owner else None,
        "runtime": website.runtime,
        "app_kind": website.app_kind,
        "php_version": website.php_version,
        "app_port": website.app_port,
        "status": website.status,
        "system_user": website.system_user,
        "env_vars": website.env_dict(),
        "nginx_extra": website.nginx_extra,
        "ssl_enabled": website.ssl_enabled,
        "certificate": certificate,
        "domains": [domain_dict(d) for d in website.domains] if include_domains else [],
        "created_at": iso(website.created_at),
    }


def certificate_dict(cert: Certificate) -> dict:
    return {
        "id": cert.id,
        "website_id": cert.website_id,
        "website": cert.website.primary_domain if cert.website else None,
        "domains": cert.domain_list(),
        "provider": cert.provider,
        "status": cert.status,
        "cert_path": cert.cert_path,
        "key_path": cert.key_path,
        "issued_at": iso(cert.issued_at),
        "expires_at": iso(cert.expires_at),
        "last_error": cert.last_error,
        "created_at": iso(cert.created_at),
    }


def database_dict(record: DatabaseInstance) -> dict:
    return {
        "id": record.id,
        "name": record.name,
        "engine": record.engine,
        "db_user": record.db_user,
        "host": record.host,
        "website_id": record.website_id,
        "website": record.website.primary_domain if record.website else None,
        "status": record.status,
        "created_at": iso(record.created_at),
    }


def backup_dict(record: Backup) -> dict:
    return {
        "id": record.id,
        "kind": record.kind,
        "target_id": record.target_id,
        "label": record.label,
        "status": record.status,
        "size_bytes": record.size_bytes,
        "sha256": record.sha256,
        "encrypted": record.encrypted,
        "remote": record.remote,
        "verified_at": iso(record.verified_at),
        "error": record.error,
        "created_at": iso(record.created_at),
        "downloadable": bool(record.path),
    }


def audit_dict(entry: AuditLog) -> dict:
    return {
        "id": entry.id,
        "username": entry.username,
        "action": entry.action,
        "target": entry.target,
        "detail": entry.detail,
        "ip_address": entry.ip_address,
        "success": entry.success,
        "created_at": iso(entry.created_at),
    }


def event_dict(event: SystemEvent) -> dict:
    return {
        "id": event.id,
        "level": event.level,
        "source": event.source,
        "message": event.message,
        "created_at": iso(event.created_at),
    }
