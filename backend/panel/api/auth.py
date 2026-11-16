"""Authentication, first-run setup, sessions and TOTP."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import privileged
from ..audit import client_ip, record_audit, record_event
from ..config import settings
from ..db import get_db
from ..deps import SESSION_COOKIE, AuthContext, get_auth, require_write
from ..models import AuditLog, SessionRecord, User, setting_get, utcnow
from ..schemas import (
    LoginIn,
    PasswordChangeIn,
    SetupIn,
    TotpDisableIn,
    TotpEnableIn,
)
from ..security import (
    constant_time_equals,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    new_token,
    new_totp_secret,
    rate_limiter,
    token_digest,
    totp_provisioning_uri,
    validate_password_strength,
    verify_password,
    verify_totp,
    WeakPasswordError,
)
from .serialize import iso, user_public

router = APIRouter(tags=["auth"])

# Constant-cost dummy hash so unknown usernames take the same time to reject.
_DUMMY_HASH = hash_password("vpspanel-dummy-password-value")


def _cookie_secure() -> bool:
    return bool(settings.secure_cookies and not settings.is_development)


def _create_session(db: Session, user: User, request: Request) -> tuple[str, SessionRecord]:
    raw = new_token(32)
    csrf = new_token(24)
    try:
        hours = int(setting_get(db, "session_hours", str(settings.session_hours)))
    except ValueError:
        hours = settings.session_hours
    record = SessionRecord(
        user_id=user.id,
        token_hash=token_digest(raw),
        csrf_token=csrf,
        ip_address=client_ip(request),
        user_agent=(request.headers.get("user-agent") or "")[:500],
        expires_at=utcnow() + timedelta(hours=hours),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return raw, record


def _panel_info() -> dict:
    return {
        "name": settings.app_name,
        "version": settings.version,
        "environment": settings.environment,
        "capabilities": privileged.capabilities(),
    }


@router.post("/api/setup")
def first_run_setup(payload: SetupIn, request: Request, db: Session = Depends(get_db)):
    if db.scalar(select(func.count(User.id))):
        raise HTTPException(status_code=403, detail="Setup has already been completed")
    try:
        expected = settings.read_or_create_setup_token()
    except OSError as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail=f"Cannot read setup token: {exc}") from exc
    import os

    env_token = os.environ.get("PANEL_SETUP_TOKEN")
    valid = constant_time_equals(payload.token, expected) or (
        bool(env_token) and constant_time_equals(payload.token, env_token)
    )
    if not valid:
        record_audit(db, action="setup.failed", request=request, target="first-run", success=False, username="anonymous")
        raise HTTPException(status_code=403, detail="Invalid setup token")
    try:
        validate_password_strength(payload.password)
    except WeakPasswordError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    user = User(
        username=payload.username,
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        role="admin",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    try:
        settings.setup_token_path.unlink(missing_ok=True)
    except OSError:
        pass
    record_audit(db, action="setup.completed", user=user, request=request, target=user.username)
    record_event(db, f"Initial administrator '{user.username}' created", source="auth")
    raw, session = _create_session(db, user, request)
    response = Response(
        content=__import__("json").dumps(
            {"user": user_public(user), "csrf_token": session.csrf_token, "panel": _panel_info()}
        ),
        media_type="application/json",
    )
    response.set_cookie(SESSION_COOKIE, raw, httponly=True, samesite="lax", secure=_cookie_secure(),
                        max_age=settings.session_hours * 3600, path="/")
    return response


@router.post("/api/auth/login")
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request) or "unknown"
    if not rate_limiter.allow(f"login-ip:{ip}", 20, 300):
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again in a few minutes.")
    if not rate_limiter.allow(f"login-user:{ip}:{payload.username.lower()}", 8, 300):
        raise HTTPException(status_code=429, detail="Too many login attempts for this account.")
    identifier = payload.username.strip()
    user = db.scalar(
        select(User).where(or_(User.username == identifier, User.email == identifier.lower()))
    )
    if user is None:
        verify_password(_DUMMY_HASH, payload.password)
        record_audit(db, action="auth.login", request=request, username=identifier,
                     detail="Unknown account", success=False)
        raise HTTPException(status_code=401, detail="Invalid username or password")
    if user.locked_until and user.locked_until > utcnow():
        record_audit(db, action="auth.login", user=user, request=request, detail="Account locked", success=False)
        raise HTTPException(status_code=423, detail="Account is temporarily locked after failed logins")
    if not verify_password(user.password_hash, payload.password):
        user.failed_logins += 1
        detail = "Invalid password"
        if user.failed_logins >= 5:
            user.locked_until = utcnow() + timedelta(minutes=15)
            detail = "Account locked for 15 minutes after 5 failed attempts"
            record_event(db, f"Account '{user.username}' locked after repeated failed logins", level="warning", source="auth")
        db.commit()
        record_audit(db, action="auth.login", user=user, request=request, detail=detail, success=False)
        raise HTTPException(status_code=401, detail=detail)
    if not user.is_active:
        record_audit(db, action="auth.login", user=user, request=request, detail="Account disabled", success=False)
        raise HTTPException(status_code=403, detail="Account is disabled")
    if user.totp_enabled:
        if not payload.totp_code:
            raise HTTPException(status_code=401, detail="TOTP code required", headers={"X-MFA-Required": "1"})
        secret = decrypt_secret(user.totp_secret or "")
        if not verify_totp(secret, payload.totp_code):
            record_audit(db, action="auth.login", user=user, request=request, detail="Invalid TOTP code", success=False)
            raise HTTPException(status_code=401, detail="Invalid TOTP code")
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = utcnow()
    db.commit()
    raw, session = _create_session(db, user, request)
    rate_limiter.reset(f"login-user:{ip}:{payload.username.lower()}")
    record_audit(db, action="auth.login", user=user, request=request, detail="Password + MFA" if user.totp_enabled else "Password")
    response.set_cookie(SESSION_COOKIE, raw, httponly=True, samesite="lax", secure=_cookie_secure(),
                        max_age=settings.session_hours * 3600, path="/")
    return {"user": user_public(user), "csrf_token": session.csrf_token, "panel": _panel_info()}


@router.post("/api/auth/logout")
def logout(response: Response, request: Request, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    if ctx.session:
        record = db.get(SessionRecord, ctx.session.id)
        if record:
            db.delete(record)
            db.commit()
    record_audit(db, action="auth.logout", user=ctx.user, request=request)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/api/auth/me")
def me(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    payload = {
        "user": user_public(ctx.user),
        "csrf_token": ctx.session.csrf_token if ctx.session else None,
        "panel": _panel_info(),
        "auth_method": "api_token" if ctx.is_api_token else "session",
        "scopes": sorted(ctx.scopes),
    }
    return payload


@router.post("/api/auth/password")
def change_password(
    payload: PasswordChangeIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    if not verify_password(ctx.user.password_hash, payload.current_password):
        record_audit(db, action="user.password_change", user=ctx.user, request=request, success=False,
                     detail="Wrong current password")
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    try:
        validate_password_strength(payload.new_password)
    except WeakPasswordError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    ctx.user.password_hash = hash_password(payload.new_password)
    ctx.user.password_changed_at = utcnow()
    for session in db.scalars(select(SessionRecord).where(SessionRecord.user_id == ctx.user.id)):
        if ctx.session is None or session.id != ctx.session.id:
            db.delete(session)
    db.commit()
    record_audit(db, action="user.password_change", user=ctx.user, request=request, target=ctx.user.username)
    return {"ok": True, "message": "Password updated; other sessions were signed out"}


@router.post("/api/auth/totp/setup")
def totp_setup(ctx: AuthContext = Depends(require_write), db: Session = Depends(get_db)):
    secret = new_totp_secret()
    ctx.user.totp_secret = encrypt_secret(secret)
    ctx.user.totp_enabled = False
    db.commit()
    return {
        "secret": secret,
        "otpauth_uri": totp_provisioning_uri(secret, ctx.user.username, settings.app_name),
        "message": "Scan the URI with an authenticator app, then confirm a code to enable MFA.",
    }


@router.post("/api/auth/totp/enable")
def totp_enable(
    payload: TotpEnableIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    if not verify_password(ctx.user.password_hash, payload.password):
        raise HTTPException(status_code=400, detail="Password is incorrect")
    if not ctx.user.totp_secret:
        raise HTTPException(status_code=400, detail="Start MFA setup first")
    secret = decrypt_secret(ctx.user.totp_secret)
    if not verify_totp(secret, payload.code):
        raise HTTPException(status_code=400, detail="The code is not valid; check your authenticator clock")
    ctx.user.totp_enabled = True
    db.commit()
    record_audit(db, action="security.mfa_enabled", user=ctx.user, request=request, target=ctx.user.username)
    return {"ok": True, "totp_enabled": True}


@router.post("/api/auth/totp/disable")
def totp_disable(
    payload: TotpDisableIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    if not verify_password(ctx.user.password_hash, payload.password):
        raise HTTPException(status_code=400, detail="Password is incorrect")
    ctx.user.totp_secret = None
    ctx.user.totp_enabled = False
    db.commit()
    record_audit(db, action="security.mfa_disabled", user=ctx.user, request=request, target=ctx.user.username)
    return {"ok": True, "totp_enabled": False}


@router.get("/api/auth/sessions")
def list_sessions(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    sessions = db.scalars(
        select(SessionRecord).where(SessionRecord.user_id == ctx.user.id).order_by(SessionRecord.created_at.desc())
    )
    return [
        {
            "id": record.id,
            "ip_address": record.ip_address,
            "user_agent": record.user_agent,
            "created_at": iso(record.created_at),
            "last_seen_at": iso(record.last_seen_at),
            "expires_at": iso(record.expires_at),
            "current": bool(ctx.session and record.id == ctx.session.id),
        }
        for record in sessions
    ]


@router.delete("/api/auth/sessions/{session_id}")
def revoke_session(
    session_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    record = db.get(SessionRecord, session_id)
    if record is None or record.user_id != ctx.user.id:
        raise HTTPException(status_code=404, detail="Session not found")
    if ctx.session and record.id == ctx.session.id:
        raise HTTPException(status_code=400, detail="Use sign out to end the current session")
    db.delete(record)
    db.commit()
    record_audit(db, action="auth.session_revoked", user=ctx.user, request=request, target=str(session_id))
    return {"ok": True}


@router.get("/api/auth/audit")
def my_audit(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db), limit: int = 50):
    entries = db.scalars(
        select(AuditLog).where(AuditLog.user_id == ctx.user.id).order_by(AuditLog.created_at.desc()).limit(min(limit, 200))
    )
    from .serialize import audit_dict

    return [audit_dict(entry) for entry in entries]
