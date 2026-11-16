"""Database hosting endpoints."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..config import settings
from ..db import get_db
from ..deps import AuthContext, get_auth, require_write
from ..models import DatabaseInstance
from ..schemas import DatabaseCreateIn
from ..services import dbcore
from ..services.databases import (
    DatabaseServiceError,
    create_database,
    delete_database,
    export_database,
    import_database,
    list_databases,
    reset_password,
    reveal_password,
)
from .common import load_site
from .serialize import database_dict

router = APIRouter(prefix="/api/databases", tags=["databases"])


def _record_for(db: Session, record_id: int, ctx: AuthContext, *, write: bool = False) -> DatabaseInstance:
    record = db.get(DatabaseInstance, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Database not found")
    if record.website_id:
        load_site(db, record.website_id, ctx, write=write)
    elif ctx.user.role not in {"admin", "operator"}:
        raise HTTPException(status_code=403, detail="You do not have access to this database")
    elif write and ctx.user.role == "viewer":
        raise HTTPException(status_code=403, detail="Viewer accounts are read-only")
    return record


@router.get("")
def index(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)):
    records = list_databases(db)
    visible = []
    for record in records:
        if record.website_id:
            try:
                load_site(db, record.website_id, ctx)
            except HTTPException:
                continue
        elif ctx.user.role not in {"admin", "operator"}:
            continue
        visible.append(database_dict(record))
    return visible


@router.get("/engines")
def engines(ctx: AuthContext = Depends(get_auth)):
    return dbcore.engine_matrix()


@router.post("")
def create(
    payload: DatabaseCreateIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    if payload.website_id:
        load_site(db, payload.website_id, ctx, write=True)
    elif ctx.user.role not in {"admin", "operator"}:
        raise HTTPException(status_code=403, detail="Only administrators can create unassigned databases")
    try:
        record = create_database(
            db, name=payload.name, engine=payload.engine,
            website_id=payload.website_id, db_user=payload.db_user,
        )
    except (DatabaseServiceError, dbcore.DatabaseEngineError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="database.created", user=ctx.user, request=request,
                 target=record.name, detail=f"engine={record.engine}")
    return database_dict(record)


@router.delete("/{record_id}")
def remove(
    record_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    record = _record_for(db, record_id, ctx, write=True)
    name, engine = record.name, record.engine
    try:
        delete_database(db, record)
    except dbcore.DatabaseEngineError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="database.deleted", user=ctx.user, request=request, target=name, detail=f"engine={engine}")
    return {"ok": True}


@router.post("/{record_id}/password")
def change_password(
    record_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    record = _record_for(db, record_id, ctx, write=True)
    try:
        password = reset_password(db, record)
    except dbcore.DatabaseEngineError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="database.password_reset", user=ctx.user, request=request, target=record.name)
    return {"password": password, "username": record.db_user,
            "message": "Update the application configuration with the new password."}


@router.get("/{record_id}/credentials")
def credentials(
    record_id: int,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    record = _record_for(db, record_id, ctx)
    return {
        "host": record.host,
        "port": 3306 if record.engine in {"mysql", "mariadb"} else (5432 if record.engine == "postgresql" else None),
        "database": record.name,
        "username": record.db_user,
        "password": reveal_password(record),
        "engine": record.engine,
    }


@router.get("/{record_id}/export")
def export(
    record_id: int,
    request: Request,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    record = _record_for(db, record_id, ctx)
    suffix = ".sqlite3" if record.engine == "sqlite" else ".sql"
    handle = tempfile.NamedTemporaryFile(prefix=f"db-{record.name}-", suffix=suffix, delete=False,
                                         dir=settings.uploads_tmp_dir)
    handle.close()
    destination = Path(handle.name)
    try:
        export_database(record, destination)
    except dbcore.DatabaseEngineError as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(db, action="database.exported", user=ctx.user, request=request, target=record.name)
    return FileResponse(
        destination,
        media_type="application/octet-stream",
        filename=f"{record.name}{suffix}",
        background=BackgroundTask(lambda: destination.unlink(missing_ok=True)),
    )


@router.post("/{record_id}/import")
async def import_sql(
    record_id: int,
    request: Request,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    record = _record_for(db, record_id, ctx, write=True)
    if not file.filename:
        raise HTTPException(status_code=400, detail="A dump file is required")
    handle = tempfile.NamedTemporaryFile(prefix="import-", delete=False, dir=settings.uploads_tmp_dir)
    size = 0
    try:
        with handle:
            while chunk := await file.read(256 * 1024):
                size += len(chunk)
                if size > settings.max_upload_mb * 1024 * 1024:
                    raise HTTPException(status_code=413, detail="Dump exceeds the upload limit")
                handle.write(chunk)
        if size == 0:
            raise HTTPException(status_code=400, detail="Dump file is empty")
        try:
            import_database(record, Path(handle.name))
        except dbcore.DatabaseEngineError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        Path(handle.name).unlink(missing_ok=True)
    record_audit(db, action="database.imported", user=ctx.user, request=request,
                 target=record.name, detail=f"{size} bytes")
    return {"ok": True, "bytes": size}
