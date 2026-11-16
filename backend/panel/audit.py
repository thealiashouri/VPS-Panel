"""Audit trail helpers."""

from __future__ import annotations

from fastapi import Request
from sqlalchemy.orm import Session

from .models import AuditLog, SystemEvent, User


def client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host[:64] if request.client else None


def record_audit(
    db: Session,
    *,
    action: str,
    user: User | None = None,
    request: Request | None = None,
    target: str = "",
    detail: str = "",
    success: bool = True,
    username: str | None = None,
    commit: bool = True,
) -> AuditLog:
    entry = AuditLog(
        user_id=user.id if user else None,
        username=(user.username if user else (username or "anonymous")),
        action=action,
        target=target[:200],
        detail=detail[:4000],
        ip_address=client_ip(request),
        success=success,
    )
    db.add(entry)
    if commit:
        db.commit()
    return entry


def record_event(db: Session, message: str, *, level: str = "info", source: str = "panel", commit: bool = True) -> None:
    db.add(SystemEvent(level=level, source=source, message=message[:2000]))
    if commit:
        db.commit()
