"""Authentication, authorization and shared request dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import ApiToken, SessionRecord, User, utcnow
from .security import constant_time_equals, token_digest

ROLE_RANK = {"viewer": 1, "user": 2, "operator": 3, "admin": 4}
SESSION_COOKIE = "vpspanel_session"


@dataclass
class AuthContext:
    user: User
    session: SessionRecord | None = None
    token: ApiToken | None = None

    @property
    def scopes(self) -> set[str]:
        return set(self.token.scope_list()) if self.token else {"read", "write"}

    @property
    def is_api_token(self) -> bool:
        return self.token is not None


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def authenticate_request(request: Request, db: Session) -> AuthContext:
    cached = getattr(request.state, "auth", None)
    if cached is not None:
        return cached
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        raw = header[7:].strip()
        if not raw:
            raise _unauthorized()
        digest = token_digest(raw)
        token = db.scalar(select(ApiToken).where(ApiToken.token_hash == digest))
        if token is None or token.revoked_at is not None:
            raise _unauthorized("Invalid API token")
        if token.expires_at and token.expires_at <= utcnow():
            raise _unauthorized("API token expired")
        user = db.get(User, token.user_id)
        if user is None or not user.is_active:
            raise _unauthorized("Account is not active")
        token.last_used_at = utcnow()
        db.commit()
        ctx = AuthContext(user=user, token=token)
        request.state.auth = ctx
        request.state.auth_method = "token"
        return ctx

    raw_session = request.cookies.get(SESSION_COOKIE)
    if not raw_session:
        raise _unauthorized()
    record = db.scalar(select(SessionRecord).where(SessionRecord.token_hash == token_digest(raw_session)))
    if record is None:
        raise _unauthorized("Session is not valid")
    if record.expires_at <= utcnow():
        db.delete(record)
        db.commit()
        raise _unauthorized("Session expired")
    user = db.get(User, record.user_id)
    if user is None or not user.is_active:
        raise _unauthorized("Account is disabled")
    if record.last_seen_at < utcnow() - timedelta(minutes=5):
        record.last_seen_at = utcnow()
        db.commit()
    ctx = AuthContext(user=user, session=record)
    request.state.auth = ctx
    request.state.auth_method = "cookie"
    return ctx


def get_auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    try:
        return authenticate_request(request, db)
    except HTTPException:
        raise
    except Exception:  # pragma: no cover - defensive
        raise _unauthorized() from None


def current_user(ctx: AuthContext = Depends(get_auth)) -> User:
    return ctx.user


def require_role(minimum: str):
    def dependency(ctx: AuthContext = Depends(get_auth)) -> AuthContext:
        if ROLE_RANK.get(ctx.user.role, 0) < ROLE_RANK.get(minimum, 99):
            raise HTTPException(status_code=403, detail=f"Requires {minimum} privileges")
        if ctx.token and "write" not in ctx.scopes:
            raise HTTPException(status_code=403, detail="This token is read-only")
        return ctx

    return dependency


def require_read(ctx: AuthContext = Depends(get_auth)) -> AuthContext:
    if ctx.token and not ({"read", "write"} & ctx.scopes):
        raise HTTPException(status_code=403, detail="Token has no read scope")
    return ctx


def require_write(ctx: AuthContext = Depends(get_auth)) -> AuthContext:
    if ctx.token and "write" not in ctx.scopes:
        raise HTTPException(status_code=403, detail="This token is read-only")
    if ctx.user.role == "viewer":
        raise HTTPException(status_code=403, detail="Viewer accounts are read-only")
    return ctx


def verify_csrf(request: Request, ctx: AuthContext) -> None:
    if ctx.session is None:
        return
    header = request.headers.get("x-csrf-token", "")
    if not header or not constant_time_equals(header, ctx.session.csrf_token):
        raise HTTPException(status_code=403, detail="CSRF token missing or invalid")


def can_manage_site(user: User, owner_id: int | None) -> bool:
    return user.role in {"admin", "operator"} or (user.role == "user" and owner_id == user.id)
