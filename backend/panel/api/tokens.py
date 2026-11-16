"""API tokens with scopes and expiry."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..db import get_db
from ..deps import AuthContext, get_auth, require_write
from ..models import ApiToken, utcnow
from ..schemas import TokenCreateIn
from ..security import generate_api_token
from .serialize import iso

router = APIRouter(prefix="/api/tokens", tags=["api-tokens"])


@router.get("")
def list_tokens(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    tokens = db.scalars(select(ApiToken).where(ApiToken.user_id == ctx.user.id).order_by(ApiToken.created_at.desc()))
    return [
        {
            "id": token.id,
            "name": token.name,
            "prefix": token.prefix,
            "scopes": token.scope_list(),
            "created_at": iso(token.created_at),
            "expires_at": iso(token.expires_at),
            "last_used_at": iso(token.last_used_at),
            "revoked": token.revoked_at is not None,
        }
        for token in tokens
    ]


@router.post("")
def create_token(
    payload: TokenCreateIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    if "write" in payload.scopes and ctx.user.role == "viewer":
        raise HTTPException(status_code=403, detail="Viewer accounts cannot create write tokens")
    raw, digest, prefix = generate_api_token()
    token = ApiToken(
        user_id=ctx.user.id,
        name=payload.name,
        prefix=prefix,
        token_hash=digest,
        scopes=__import__("json").dumps(payload.scopes),
        expires_at=utcnow() + timedelta(days=payload.expires_in_days) if payload.expires_in_days else None,
    )
    db.add(token)
    db.commit()
    db.refresh(token)
    record_audit(db, action="token.created", user=ctx.user, request=request, target=payload.name,
                 detail=f"scopes={','.join(payload.scopes)}")
    return {"id": token.id, "name": token.name, "token": raw, "scopes": payload.scopes,
            "expires_at": iso(token.expires_at),
            "message": "Copy this token now. It is stored only as a hash and cannot be shown again."}


@router.delete("/{token_id}")
def revoke_token(
    token_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    token = db.get(ApiToken, token_id)
    if token is None or token.user_id != ctx.user.id:
        raise HTTPException(status_code=404, detail="Token not found")
    token.revoked_at = utcnow()
    db.commit()
    record_audit(db, action="token.revoked", user=ctx.user, request=request, target=token.name)
    return {"ok": True}
