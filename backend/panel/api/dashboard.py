"""Dashboard aggregate endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import privileged
from ..config import settings
from ..db import get_db
from ..deps import AuthContext, get_auth
from ..models import (
    AuditLog,
    Backup,
    Certificate,
    DatabaseInstance,
    Domain,
    SystemEvent,
    Website,
    setting_get,
    setting_set,
    utcnow,
)
from ..services import monitoring
from .serialize import audit_dict, event_dict, iso

router = APIRouter(tags=["dashboard"])

WATCHED_SERVICES = ["nginx", "mysql", "mariadb", "postgresql", "php8.2-fpm", "php8.3-fpm", "fail2ban", "ssh"]


def _service_states() -> list[dict]:
    states = []
    for unit in WATCHED_SERVICES:
        try:
            state = privileged.systemd_status(unit)
        except privileged.PrivilegedError as exc:
            state = {"unit": unit, "available": False, "reason": str(exc), "running": False}
        states.append(state)
    return states


@router.get("/api/dashboard")
def dashboard(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    overview = monitoring.overview()
    sites = int(db.scalar(select(func.count(Website.id))) or 0)
    suspended = int(db.scalar(select(func.count(Website.id)).where(Website.status == "suspended")) or 0)
    domains = int(db.scalar(select(func.count(Domain.id))) or 0)
    databases = int(db.scalar(select(func.count(DatabaseInstance.id))) or 0)
    active_certs = int(
        db.scalar(select(func.count(Certificate.id)).where(Certificate.status == "active")) or 0
    )
    expiring = int(
        db.scalar(
            select(func.count(Certificate.id)).where(
                Certificate.status == "active",
                Certificate.expires_at.is_not(None),
                Certificate.expires_at < utcnow() + __import__("datetime").timedelta(days=21),
            )
        )
        or 0
    )
    latest_backup = db.scalar(select(Backup).where(Backup.status == "verified").order_by(Backup.created_at.desc()))
    verified_backups = int(db.scalar(select(func.count(Backup.id)).where(Backup.status == "verified")) or 0)
    events = db.scalars(select(SystemEvent).order_by(SystemEvent.created_at.desc()).limit(8))
    audit_query = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(10)
    if ctx.user.role not in {"admin", "operator"}:
        audit_query = audit_query.where(AuditLog.user_id == ctx.user.id)
    audit_entries = db.scalars(audit_query)
    latest_metrics = monitoring.sampler.history(1)

    return {
        "server": overview,
        "metrics": latest_metrics[0] if latest_metrics else None,
        "counts": {
            "websites": sites,
            "suspended_websites": suspended,
            "domains": domains,
            "databases": databases,
            "certificates": active_certs,
            "certificates_expiring": expiring,
            "verified_backups": verified_backups,
        },
        "backup": {
            "last_verified_at": iso(latest_backup.created_at) if latest_backup else None,
            "label": latest_backup.label if latest_backup else None,
            "schedule": setting_get(db, "backup_schedule", settings.backup_schedule),
            "retention": setting_get(db, "backup_retention", str(settings.default_backup_retention)),
        },
        "services": _service_states(),
        "recent_events": [event_dict(event) for event in events],
        "recent_activity": [audit_dict(entry) for entry in audit_entries],
        "capabilities": privileged.capabilities(),
    }
