"""Backup, verification, restore and storage configuration endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..config import settings
from ..db import get_db
from ..deps import AuthContext, get_auth, require_write
from ..models import Backup, DatabaseInstance, Website, setting_get, setting_set
from ..schemas import BackupCreateIn, BackupSettingsIn, StorageConfigIn
from ..services import storage
from ..services.backups import BackupError, BackupService
from .common import load_site
from .serialize import backup_dict

router = APIRouter(prefix="/api/backups", tags=["backups"])


def _visible(db: Session, ctx: AuthContext, record: Backup, *, write: bool = False) -> Backup:
    if ctx.user.role in {"admin", "operator"}:
        if write and ctx.user.role == "viewer":
            raise HTTPException(status_code=403, detail="Viewer accounts are read-only")
        return record
    if record.kind == "site" and record.target_id:
        load_site(db, record.target_id, ctx, write=write)
        return record
    if record.kind == "database" and record.target_id:
        database = db.get(DatabaseInstance, record.target_id)
        if database and database.website_id:
            load_site(db, database.website_id, ctx, write=write)
            return record
    raise HTTPException(status_code=403, detail="You do not have access to this backup")


@router.get("")
def index(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    records = list(db.scalars(select(Backup).order_by(Backup.created_at.desc()).limit(200)))
    visible = []
    for record in records:
        try:
            _visible(db, ctx, record)
        except HTTPException:
            continue
        visible.append(backup_dict(record))
    return visible


@router.post("")
def create(
    payload: BackupCreateIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    if payload.kind == "site" and payload.target_id:
        load_site(db, payload.target_id, ctx, write=True)
    if payload.kind == "panel" and ctx.user.role != "admin":
        raise HTTPException(status_code=403, detail="Only administrators can back up panel metadata")
    service = BackupService(db)
    try:
        record = service.create(kind=payload.kind, target_id=payload.target_id,
                                user_id=ctx.user.id, label=payload.label)
    except BackupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="backup.created", user=ctx.user, request=request,
                 target=record.label, detail=f"kind={record.kind} size={record.size_bytes} verified={record.status}")
    return backup_dict(record)


@router.post("/{backup_id}/verify")
def verify(
    backup_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    record = db.get(Backup, backup_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Backup not found")
    _visible(db, ctx, record, write=True)
    try:
        BackupService(db).verify(record)
    except BackupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="backup.verified", user=ctx.user, request=request, target=record.label)
    return backup_dict(record)


@router.post("/{backup_id}/restore")
def restore(
    backup_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    record = db.get(Backup, backup_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Backup not found")
    _visible(db, ctx, record, write=True)
    try:
        result = BackupService(db).restore(record)
    except BackupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="backup.restored", user=ctx.user, request=request,
                 target=record.label, detail=str(result))
    return result


@router.get("/{backup_id}/download")
def download(
    backup_id: int,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    record = db.get(Backup, backup_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Backup not found")
    _visible(db, ctx, record)
    if not record.path or not Path(record.path).exists():
        raise HTTPException(status_code=404, detail="Backup file is no longer present")
    return FileResponse(record.path, media_type="application/octet-stream", filename=Path(record.path).name)


@router.delete("/{backup_id}")
def delete(
    backup_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    record = db.get(Backup, backup_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Backup not found")
    _visible(db, ctx, record, write=True)
    label = record.label
    BackupService(db).delete(record)
    record_audit(db, action="backup.deleted", user=ctx.user, request=request, target=label)
    return {"ok": True}


@router.get("/settings/schedule")
def get_schedule(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    return {
        "schedule": setting_get(db, "backup_schedule", settings.backup_schedule),
        "retention": int(setting_get(db, "backup_retention", str(settings.default_backup_retention))),
        "last_run": setting_get(db, "backup_last_run", "") or None,
        "encryption": "AES-256-GCM (streaming), key stored outside the backup directory",
    }


@router.put("/settings/schedule")
def update_schedule(
    payload: BackupSettingsIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    if payload.schedule is not None:
        setting_set(db, "backup_schedule", payload.schedule)
    if payload.retention is not None:
        setting_set(db, "backup_retention", str(payload.retention))
    record_audit(db, action="backup.settings_updated", user=ctx.user, request=request,
                 detail=f"schedule={payload.schedule} retention={payload.retention}")
    return get_schedule(ctx, db)


@router.get("/settings/storage")
def get_storage(ctx: AuthContext = Depends(require_write), db: Session = Depends(get_db)):
    config = storage.load_config(db)
    redacted = {k: v for k, v in config.items() if k not in {"secret_key", "password"}}
    return redacted


@router.put("/settings/storage")
def update_storage(
    payload: StorageConfigIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    from ..deps import ROLE_RANK

    if ROLE_RANK.get(ctx.user.role, 0) < ROLE_RANK["admin"]:
        raise HTTPException(status_code=403, detail="Requires administrator privileges")
    config = payload.model_dump(exclude_none=True)
    try:
        clean = storage.save_config(db, config)
        adapter = storage.build(clean)
    except storage.StorageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="backup.storage_updated", user=ctx.user, request=request,
                 target=clean.get("type", ""))
    return {"type": clean.get("type"), "configured": adapter is not None,
            "message": "Storage settings saved. Credentials are encrypted with the panel key."}
