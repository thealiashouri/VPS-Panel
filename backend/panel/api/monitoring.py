"""Server monitoring, service control, logs, updates and cron jobs."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import privileged
from ..audit import record_audit
from ..db import get_db
from ..deps import AuthContext, get_auth, require_role, require_write
from ..models import CronEntry, Website
from ..schemas import CronCreateIn, ServiceActionIn
from ..services import monitoring
from .common import load_site
from .serialize import iso

router = APIRouter(prefix="/api/monitoring", tags=["monitoring"])

SCHEDULE_FIELD = re.compile(r"^[0-9*/,\-]+$")
COMMAND_RE = re.compile(r"^/[A-Za-z0-9_./\-]+(?: [A-Za-z0-9_./:\-=@%+,]+)*$")
FORBIDDEN_SHELL = re.compile(r"[;|&$><`()'\"\\\n]")
SHELL_BINARIES = {"/bin/sh", "/bin/bash", "/usr/bin/sh", "/usr/bin/bash", "/usr/bin/env"}
MONITORED_UNITS = [
    "nginx", "mysql", "mariadb", "postgresql", "php8.1-fpm", "php8.2-fpm",
    "php8.3-fpm", "php8.4-fpm", "fail2ban", "ssh", "cron", "redis-server", "vpspanel",
]


@router.get("/overview")
def overview(ctx: AuthContext = Depends(get_auth)):
    return monitoring.overview()


@router.get("/history")
def history(
    limit: int = Query(default=120, ge=10, le=720),
    ctx: AuthContext = Depends(get_auth),
):
    return monitoring.sampler.history(limit)


@router.get("/processes")
def processes(ctx: AuthContext = Depends(require_role("operator"))):
    return monitoring.top_processes()


@router.get("/services")
def services(ctx: AuthContext = Depends(get_auth)):
    result = []
    for unit in MONITORED_UNITS:
        try:
            result.append(privileged.systemd_status(unit))
        except privileged.PrivilegedError as exc:
            result.append({"unit": unit, "available": False, "reason": str(exc), "running": False})
    return result


@router.post("/services/{unit}/{action}")
def service_action(
    unit: str,
    action: str,
    payload: ServiceActionIn,
    request: Request,
    ctx: AuthContext = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    if action != payload.action:
        raise HTTPException(status_code=400, detail="Action mismatch")
    if ctx.user.role != "admin" and unit == "vpspanel":
        raise HTTPException(status_code=403, detail="Only administrators may restart the panel service")
    try:
        result = privileged.systemctl(payload.action, unit)
    except privileged.PrivilegedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="service.control", user=ctx.user, request=request,
                 target=unit, detail=payload.action)
    return result


@router.get("/logs")
def logs(
    lines: int = Query(default=200, ge=10, le=1000),
    ctx: AuthContext = Depends(require_role("operator")),
):
    return monitoring.system_logs(lines)


@router.get("/updates")
def updates(ctx: AuthContext = Depends(require_role("operator"))):
    return privileged.check_updates()


@router.get("/cron")
def list_cron(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    entries = list(db.scalars(select(CronEntry).order_by(CronEntry.created_at.desc())))
    return [
        {
            "id": entry.id,
            "name": entry.name,
            "schedule": entry.schedule,
            "command": entry.command,
            "enabled": entry.enabled,
            "website_id": entry.website_id,
            "created_at": iso(entry.created_at),
        }
        for entry in entries
    ]


def _validate_cron(payload: CronCreateIn, db: Session, ctx: AuthContext) -> None:
    fields = payload.schedule.split()
    if len(fields) != 5 or not all(SCHEDULE_FIELD.match(field) for field in fields):
        raise HTTPException(status_code=400, detail="Schedule must be five cron fields (minute hour day month weekday)")
    command = payload.command.strip()
    if FORBIDDEN_SHELL.search(command) or not COMMAND_RE.match(command):
        raise HTTPException(
            status_code=400,
            detail="Command must be an absolute path with plain arguments; shell operators and quoting are not allowed",
        )
    if command.split()[0] in SHELL_BINARIES:
        raise HTTPException(status_code=400, detail="Wrapping commands in a shell is not allowed")
    if payload.website_id:
        load_site(db, payload.website_id, ctx, write=True)


@router.post("/cron")
def create_cron(
    payload: CronCreateIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    _validate_cron(payload, db, ctx)
    entry = CronEntry(
        name=payload.name.strip(),
        schedule=" ".join(payload.schedule.split()),
        command=payload.command.strip(),
        enabled=payload.enabled,
        website_id=payload.website_id,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    record_audit(db, action="cron.created", user=ctx.user, request=request,
                 target=entry.name, detail=entry.command)
    return {"id": entry.id, "applied": False,
            "message": "Cron entry saved. Apply the schedule to install it on the server."}


@router.delete("/cron/{cron_id}")
def delete_cron(
    cron_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    entry = db.get(CronEntry, cron_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Cron entry not found")
    name = entry.name
    db.delete(entry)
    db.commit()
    record_audit(db, action="cron.deleted", user=ctx.user, request=request, target=name)
    return {"ok": True}


@router.post("/cron/apply")
def apply_cron(
    request: Request,
    ctx: AuthContext = Depends(require_role("operator")),
    db: Session = Depends(get_db),
):
    entries = list(db.scalars(select(CronEntry).where(CronEntry.enabled.is_(True))))
    lines = ["# Managed by VPS Panel - regenerated on apply\n", "SHELL=/bin/sh\n", "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n"]
    for entry in entries:
        user = "root"
        if entry.website_id:
            site = db.get(Website, entry.website_id)
            if site and site.system_user:
                user = site.system_user
        lines.append(f"{entry.schedule} {user} {entry.command}\n")
    try:
        result = privileged.install_cron("cron", "".join(lines))
    except privileged.PrivilegedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="cron.applied", user=ctx.user, request=request, detail=f"{len(entries)} entries")
    return {"ok": True, **result, "entries": len(entries)}
