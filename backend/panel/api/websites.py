"""Website management and domain mapping endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import privileged
from ..audit import record_audit
from ..config import settings
from ..db import get_db
from ..deps import AuthContext, require_write, get_auth
from ..models import Domain, User, Website, utcnow
from ..schemas import DomainCreateIn, DomainUpdateIn, StatusIn, WebsiteCreateIn, WebsiteUpdateIn
from ..services import dns as dns_service
from ..services import monitoring, nginx
from ..services.files import FileError, FileManager
from ..services.websites import WebsiteError, WebsiteService, normalize_domain
from .common import load_site
from .serialize import domain_dict, website_dict

router = APIRouter(tags=["websites"])


def _visible_sites(db: Session, ctx: AuthContext) -> list[Website]:
    query = select(Website).order_by(Website.created_at.desc())
    if ctx.user.role not in {"admin", "operator"}:
        query = query.where(Website.owner_id == ctx.user.id)
    return list(db.scalars(query))


@router.get("/api/websites")
def list_websites(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    return [website_dict(site) for site in _visible_sites(db, ctx)]


@router.post("/api/websites")
def create_website(
    payload: WebsiteCreateIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    owner_id = payload.owner_id if ctx.user.role in {"admin", "operator"} else ctx.user.id
    owner_id = owner_id or ctx.user.id
    owner = db.get(User, owner_id)
    if owner is None:
        raise HTTPException(status_code=400, detail="Owner account not found")
    service = WebsiteService(db)
    try:
        site = service.create(
            name=payload.name,
            domain=payload.domain,
            runtime=payload.runtime,
            php_version=payload.php_version,
            app_port=payload.app_port,
            owner_id=owner.id,
            nginx_extra=payload.nginx_extra,
            env_vars=payload.env_vars,
        )
    except WebsiteError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except privileged.PrivilegedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="website.created", user=ctx.user, request=request,
                 target=site.primary_domain, detail=f"runtime={site.runtime} slug={site.slug}")
    applied = service.apply(site, raise_on_error=False)
    db.refresh(site)
    return {**website_dict(site), "apply": applied}


@router.get("/api/websites/{website_id}")
def get_website(website_id: int, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    site = load_site(db, website_id, ctx)
    return website_dict(site)


@router.patch("/api/websites/{website_id}")
def update_website(
    website_id: int,
    payload: WebsiteUpdateIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site = load_site(db, website_id, ctx, write=True)
    changes = payload.model_dump(exclude_none=True)
    try:
        WebsiteService(db).update(site, **changes)
        if changes.get("runtime") == "php":
            WebsiteService(db).apply_php_pool(site)
        if "nginx_extra" in changes:
            WebsiteService(db).apply(site, raise_on_error=False)
    except WebsiteError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="website.updated", user=ctx.user, request=request,
                 target=site.primary_domain, detail=", ".join(changes.keys()))
    return website_dict(site)


@router.delete("/api/websites/{website_id}")
def delete_website(
    website_id: int,
    request: Request,
    confirm: str = Query(default="", max_length=100),
    remove_files: bool = Query(default=True),
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site = load_site(db, website_id, ctx, write=True)
    if confirm != site.slug:
        raise HTTPException(status_code=400, detail="Type the website slug to confirm deletion")
    domain = site.primary_domain
    owner_id = site.owner_id
    try:
        WebsiteService(db).delete(site, remove_files=remove_files)
    except WebsiteError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="website.deleted", user=ctx.user, request=request, target=domain,
                 detail=f"owner_id={owner_id} files_removed={remove_files}")
    return {"ok": True}


@router.post("/api/websites/{website_id}/status")
def set_status(
    website_id: int,
    payload: StatusIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site = load_site(db, website_id, ctx, write=True)
    service = WebsiteService(db)
    try:
        service.set_status(site, payload.status)
    except WebsiteError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    applied = service.apply(site, raise_on_error=False)
    record_audit(db, action=f"website.{payload.status}", user=ctx.user, request=request, target=site.primary_domain)
    return {"ok": True, "status": site.status, "apply": applied}


@router.get("/api/websites/{website_id}/config")
def website_config(website_id: int, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    site = load_site(db, website_id, ctx)
    service = WebsiteService(db)
    staged = settings.nginx_dir / f"vpspanel-{site.slug}.conf"
    pool = settings.data_path / "php-fpm" / f"vpspanel-{site.slug}.conf"
    return {
        "nginx": staged.read_text(encoding="utf-8") if staged.exists() else nginx.render(site),
        "php_pool": pool.read_text(encoding="utf-8") if pool.exists() else (nginx.render_php_pool(site) if site.runtime == "php" else None),
        "applies_to": f"/etc/nginx/sites-available/vpspanel-{site.slug}.conf",
        "capabilities": privileged.capabilities(),
    }


@router.post("/api/websites/{website_id}/apply")
def apply_website(
    website_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site = load_site(db, website_id, ctx, write=True)
    service = WebsiteService(db)
    try:
        php = service.apply_php_pool(site)
        result = privileged.apply_nginx_site(site.slug, nginx.render(site))
    except privileged.PrivilegedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="website.config_applied", user=ctx.user, request=request, target=site.primary_domain)
    return {"ok": True, "nginx": result, "php_pool": php}


@router.get("/api/websites/{website_id}/logs")
def website_logs(
    website_id: int,
    kind: str = Query(default="error", pattern="^(access|error)$"),
    lines: int = Query(default=200, ge=1, le=2000),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    site = load_site(db, website_id, ctx)
    return {"kind": kind, "lines": WebsiteService(db).log_tail(site, kind, lines)}


@router.get("/api/websites/{website_id}/usage")
def website_usage(website_id: int, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    site = load_site(db, website_id, ctx)
    try:
        usage = FileManager(site.document_root).directory_usage()
    except FileError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"website": site.primary_domain, **usage}


# --------------------------------------------------------------------- domains


@router.get("/api/domains")
def list_domains(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    sites = _visible_sites(db, ctx)
    site_ids = [site.id for site in sites]
    if not site_ids:
        return []
    domains = db.scalars(select(Domain).where(Domain.website_id.in_(site_ids)).order_by(Domain.name))
    return [{**domain_dict(domain), "website": domain.website.primary_domain} for domain in domains]


@router.post("/api/websites/{website_id}/domains")
def add_domain(
    website_id: int,
    payload: DomainCreateIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site = load_site(db, website_id, ctx, write=True)
    try:
        domain = WebsiteService(db).add_domain(site, payload.name, kind=payload.kind)
    except WebsiteError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="domain.added", user=ctx.user, request=request,
                 target=domain.name, detail=f"website={site.primary_domain}")
    return domain_dict(domain)


@router.patch("/api/domains/{domain_id}")
def update_domain(
    domain_id: int,
    payload: DomainUpdateIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    domain = db.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")
    site = load_site(db, domain.website_id, ctx, write=True)
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(domain, field, value)
    db.commit()
    WebsiteService(db).apply(site, raise_on_error=False)
    record_audit(db, action="domain.updated", user=ctx.user, request=request, target=domain.name)
    return domain_dict(domain)


@router.delete("/api/websites/{website_id}/domains/{domain_id}")
def remove_domain(
    website_id: int,
    domain_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site = load_site(db, website_id, ctx, write=True)
    domain = db.get(Domain, domain_id)
    if domain is None or domain.website_id != site.id:
        raise HTTPException(status_code=404, detail="Domain not found")
    name = domain.name
    try:
        WebsiteService(db).remove_domain(site, domain)
    except WebsiteError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="domain.removed", user=ctx.user, request=request, target=name)
    return {"ok": True}


@router.post("/api/domains/{domain_id}/dns-check")
def check_domain_dns(
    domain_id: int,
    request: Request,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    domain = db.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")
    load_site(db, domain.website_id, ctx)
    result = dns_service.check_domain(domain, monitoring.sampler.public_ip())
    domain.dns_status = result["status"]
    domain.dns_detail = result["detail"]
    domain.last_checked_at = utcnow()
    db.commit()
    record_audit(db, action="domain.dns_checked", user=ctx.user, request=request,
                 target=domain.name, detail=result["status"])
    return result


@router.get("/api/dns/check")
def check_dns_name(
    name: str = Query(min_length=3, max_length=253),
    ctx: AuthContext = Depends(get_auth),
):
    try:
        normalized = normalize_domain(name)
    except WebsiteError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return dns_service.check_domain(normalized, monitoring.sampler.public_ip())
