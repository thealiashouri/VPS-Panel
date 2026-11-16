"""One-click application installation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..db import get_db
from ..deps import AuthContext, get_auth, require_write
from ..schemas import AppInstallIn
from ..services import apps
from ..services.apps import AppError
from .common import load_site

router = APIRouter(tags=["applications"])


@router.get("/api/apps")
def catalog(ctx: AuthContext = Depends(get_auth)):
    return apps.app_catalog()


@router.post("/api/websites/{website_id}/apps/install")
def install(
    website_id: int,
    payload: AppInstallIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site = load_site(db, website_id, ctx, write=True)
    try:
        result = apps.install(db, site, payload.app, allow_third_party=payload.allow_third_party)
    except AppError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    site.app_kind = payload.app
    db.commit()
    record_audit(db, action="app.installed", user=ctx.user, request=request,
                 target=site.primary_domain, detail=f"app={payload.app}")
    return result
