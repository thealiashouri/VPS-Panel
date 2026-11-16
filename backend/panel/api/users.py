"""User administration (admin only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..db import get_db
from ..deps import AuthContext, require_role
from ..models import SessionRecord, User, Website, utcnow
from ..schemas import UserCreateIn, UserPasswordIn, UserUpdateIn
from ..security import WeakPasswordError, hash_password, validate_password_strength
from .serialize import user_public

router = APIRouter(prefix="/api/users", tags=["users"])


def _admin_count(db: Session) -> int:
    return int(db.scalar(select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True))) or 0)


@router.get("")
def list_users(ctx: AuthContext = Depends(require_role("admin")), db: Session = Depends(get_db)):
    users = list(db.scalars(select(User).order_by(User.username)))
    return [
        {
            **user_public(user),
            "websites": len(user.websites),
        }
        for user in users
    ]


@router.post("")
def create_user(
    payload: UserCreateIn,
    request: Request,
    ctx: AuthContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    if db.scalar(select(User).where(User.username == payload.username)):
        raise HTTPException(status_code=409, detail="Username is already taken")
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(status_code=409, detail="Email is already registered")
    try:
        validate_password_strength(payload.password)
    except WeakPasswordError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    user = User(
        username=payload.username,
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    record_audit(db, action="user.created", user=ctx.user, request=request, target=user.username,
                 detail=f"role={user.role}")
    return user_public(user)


@router.patch("/{user_id}")
def update_user(
    user_id: int,
    payload: UserUpdateIn,
    request: Request,
    ctx: AuthContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    changes = payload.model_dump(exclude_none=True)
    if user.id == ctx.user.id and changes.get("is_active") is False:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account")
    removing_admin = user.role == "admin" and changes.get("role") and changes["role"] != "admin"
    deactivating_admin = user.role == "admin" and changes.get("is_active") is False
    if (removing_admin or deactivating_admin) and _admin_count(db) <= 1:
        raise HTTPException(status_code=400, detail="At least one active administrator must remain")
    if "email" in changes:
        changes["email"] = changes["email"].lower()
        if db.scalar(select(User).where(User.email == changes["email"], User.id != user.id)):
            raise HTTPException(status_code=409, detail="Email is already registered")
    for field, value in changes.items():
        setattr(user, field, value)
    db.commit()
    record_audit(db, action="user.updated", user=ctx.user, request=request, target=user.username,
                 detail=", ".join(f"{k}={v}" for k, v in changes.items()))
    return user_public(user)


@router.post("/{user_id}/password")
def reset_password(
    user_id: int,
    payload: UserPasswordIn,
    request: Request,
    ctx: AuthContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    try:
        validate_password_strength(payload.new_password)
    except WeakPasswordError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = utcnow()
    user.failed_logins = 0
    user.locked_until = None
    for session in db.scalars(select(SessionRecord).where(SessionRecord.user_id == user.id)):
        if not (ctx.session and session.id == ctx.session.id):
            db.delete(session)
    db.commit()
    record_audit(db, action="user.password_reset", user=ctx.user, request=request, target=user.username)
    return {"ok": True}


@router.delete("/{user_id}")
def delete_user(
    user_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == ctx.user.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if user.role == "admin" and _admin_count(db) <= 1:
        raise HTTPException(status_code=400, detail="At least one active administrator must remain")
    owned = db.scalar(select(func.count(Website.id)).where(Website.owner_id == user.id))
    for session in db.scalars(select(SessionRecord).where(SessionRecord.user_id == user.id)):
        db.delete(session)
    db.delete(user)
    db.commit()
    record_audit(db, action="user.deleted", user=ctx.user, request=request, target=user.username,
                 detail=f"owned_websites={owned or 0}")
    return {"ok": True}


@router.get("/{user_id}/sessions")
def user_sessions(
    user_id: int,
    ctx: AuthContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    sessions = db.scalars(select(SessionRecord).where(SessionRecord.user_id == user_id))
    return [
        {"id": s.id, "ip_address": s.ip_address, "user_agent": s.user_agent,
         "last_seen_at": s.last_seen_at.isoformat() if s.last_seen_at else None}
        for s in sessions
    ]
