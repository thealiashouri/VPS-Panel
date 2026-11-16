"""Audit trail and system event endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import AuthContext, get_auth
from ..models import AuditLog, SystemEvent
from .serialize import audit_dict, event_dict

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get("/audit")
def audit(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=100000),
    action: str | None = Query(default=None, max_length=80),
    q: str | None = Query(default=None, max_length=200),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    query = select(AuditLog)
    if ctx.user.role not in {"admin", "operator"}:
        query = query.where(AuditLog.user_id == ctx.user.id)
    if action:
        query = query.where(AuditLog.action.like(f"{action}%"))
    if q:
        pattern = f"%{q}%"
        query = query.where(or_(AuditLog.target.like(pattern), AuditLog.username.like(pattern), AuditLog.detail.like(pattern)))
    entries = db.scalars(query.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit))
    return [audit_dict(entry) for entry in entries]


@router.get("/events")
def events(
    limit: int = Query(default=100, ge=1, le=500),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    return [event_dict(event) for event in db.scalars(select(SystemEvent).order_by(SystemEvent.created_at.desc()).limit(limit))]
