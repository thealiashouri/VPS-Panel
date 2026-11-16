"""Certificate management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import privileged
from ..audit import record_audit
from ..db import get_db
from ..deps import AuthContext, get_auth, require_write
from ..models import Certificate, Website
from ..schemas import SslIssueIn, SslManualIn
from ..services import monitoring
from ..services.ssl import (
    CertificateError,
    check_prerequisites,
    install_manual,
    issue_letsencrypt,
    refresh_status,
    revoke,
)
from ..services.websites import WebsiteService
from .common import load_site
from .serialize import certificate_dict

router = APIRouter(tags=["ssl"])


@router.get("/api/certificates")
def list_certificates(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    query = select(Certificate).order_by(Certificate.created_at.desc())
    records = list(db.scalars(query))
    result = []
    for record in records:
        site = db.get(Website, record.website_id)
        if site is None:
            continue
        try:
            load_site(db, site.id, ctx)
        except HTTPException:
            continue
        result.append(certificate_dict(record))
    return result


@router.get("/api/websites/{website_id}/ssl/prerequisites")
def prerequisites(website_id: int, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    site = load_site(db, website_id, ctx)
    checks = check_prerequisites(site, monitoring.sampler.public_ip())
    return {
        "checks": checks,
        "server_ip": monitoring.sampler.public_ip(),
        "certbot": privileged.capabilities()["certbot"],
        "linux": privileged.capabilities()["linux"],
        "note": "Let's Encrypt requires each domain to resolve to this server and port 80 to be reachable.",
    }


@router.post("/api/websites/{website_id}/ssl/issue")
def issue(
    website_id: int,
    payload: SslIssueIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site = load_site(db, website_id, ctx, write=True)
    try:
        certificate = issue_letsencrypt(
            db, site, email=payload.email, expected_ip=monitoring.sampler.public_ip(),
            allow_mismatch=payload.allow_dns_mismatch,
        )
    except CertificateError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except privileged.PrivilegedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="ssl.issued", user=ctx.user, request=request,
                 target=site.primary_domain, detail="provider=letsencrypt")
    return certificate_dict(certificate)


@router.post("/api/websites/{website_id}/ssl/manual")
def manual_import(
    website_id: int,
    payload: SslManualIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site = load_site(db, website_id, ctx, write=True)
    try:
        certificate = install_manual(site, payload.certificate, payload.private_key, db)
    except CertificateError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="ssl.imported", user=ctx.user, request=request,
                 target=site.primary_domain, detail="provider=manual")
    return certificate_dict(certificate)


@router.post("/api/certificates/{certificate_id}/refresh")
def refresh(
    certificate_id: int,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    record = db.get(Certificate, certificate_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Certificate not found")
    load_site(db, record.website_id, ctx, write=True)
    refresh_status(db, record)
    return certificate_dict(record)


@router.post("/api/certificates/{certificate_id}/revoke")
def revoke_certificate(
    certificate_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    record = db.get(Certificate, certificate_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Certificate not found")
    site = load_site(db, record.website_id, ctx, write=True)
    try:
        revoke(db, record, remove_files=True)
        WebsiteService(db).apply(site, raise_on_error=False)
    except privileged.PrivilegedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="ssl.revoked", user=ctx.user, request=request, target=site.primary_domain)
    return {"ok": True}
