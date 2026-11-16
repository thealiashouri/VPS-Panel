"""File manager endpoints (jailed to the website document root)."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..db import get_db
from ..deps import AuthContext, get_auth, require_write
from ..schemas import (
    FileChmodIn,
    FileDeleteIn,
    FileExtractIn,
    FileMoveIn,
    FilePathIn,
    FileRenameIn,
    FileWriteIn,
    FileZipIn,
)
from ..services.files import FileError, FileManager, PathTraversalError
from .common import site_manager

router = APIRouter(tags=["files"])


def _guard(fn):
    try:
        return fn()
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileExistsError:
        raise HTTPException(status_code=409, detail="Destination already exists") from None
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"Filesystem error: {exc}") from exc


@router.get("/api/websites/{website_id}/files")
def list_files(
    website_id: int,
    path: str = Query(default="", max_length=2000),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    _site, manager = site_manager(db, website_id, ctx)
    return _guard(lambda: manager.list(path))


@router.get("/api/websites/{website_id}/files/read")
def read_file(
    website_id: int,
    path: str = Query(min_length=1, max_length=2000),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    _site, manager = site_manager(db, website_id, ctx)
    return _guard(lambda: manager.read_text(path))


@router.put("/api/websites/{website_id}/files/content")
def write_file(
    website_id: int,
    payload: FileWriteIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx, write=True)
    result = _guard(lambda: manager.write_text(payload.path, payload.content))
    record_audit(db, action="file.written", user=ctx.user, request=request,
                 target=payload.path, detail=f"website={site.primary_domain}")
    return result


@router.post("/api/websites/{website_id}/files/upload")
async def upload_file(
    website_id: int,
    request: Request,
    file: UploadFile = File(...),
    path: str = Form(default=""),
    overwrite: bool = Form(default=False),
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx, write=True)
    if not file.filename:
        raise HTTPException(status_code=400, detail="A file name is required")
    result = _guard(lambda: manager.save_stream(path, file.filename, file.file, overwrite=overwrite))
    record_audit(db, action="file.uploaded", user=ctx.user, request=request,
                 target=result["path"], detail=f"{site.primary_domain} ({result['size']} bytes)")
    return result


@router.get("/api/websites/{website_id}/files/download")
def download_file(
    website_id: int,
    request: Request,
    path: str = Query(min_length=1, max_length=2000),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx)
    target = _guard(lambda: manager.resolve(path))
    if not target.is_file():
        raise HTTPException(status_code=400, detail="Only regular files can be downloaded")
    media_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    record_audit(db, action="file.downloaded", user=ctx.user, request=request,
                 target=path, detail=f"website={site.primary_domain}", commit=False)
    db.commit()
    return FileResponse(target, media_type=media_type, filename=target.name)


@router.post("/api/websites/{website_id}/files/mkdir")
def make_directory(
    website_id: int,
    payload: FilePathIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx, write=True)
    result = _guard(lambda: manager.mkdir(payload.path))
    record_audit(db, action="file.mkdir", user=ctx.user, request=request, target=payload.path,
                 detail=f"website={site.primary_domain}")
    return result


@router.post("/api/websites/{website_id}/files/rename")
def rename_file(
    website_id: int,
    payload: FileRenameIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx, write=True)
    result = _guard(lambda: manager.rename(payload.path, payload.name))
    record_audit(db, action="file.renamed", user=ctx.user, request=request,
                 target=payload.path, detail=f"new_name={payload.name} website={site.primary_domain}")
    return result


@router.post("/api/websites/{website_id}/files/delete")
def delete_file(
    website_id: int,
    payload: FileDeleteIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx, write=True)
    _guard(lambda: manager.delete(payload.path, recursive=payload.recursive))
    record_audit(db, action="file.deleted", user=ctx.user, request=request,
                 target=payload.path, detail=f"recursive={payload.recursive} website={site.primary_domain}")
    return {"ok": True}


@router.post("/api/websites/{website_id}/files/copy")
def copy_file(
    website_id: int,
    payload: FileMoveIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx, write=True)
    result = _guard(lambda: manager.copy(payload.source, payload.destination))
    record_audit(db, action="file.copied", user=ctx.user, request=request,
                 target=payload.source, detail=f"to={payload.destination} website={site.primary_domain}")
    return result


@router.post("/api/websites/{website_id}/files/move")
def move_file(
    website_id: int,
    payload: FileMoveIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx, write=True)
    result = _guard(lambda: manager.move(payload.source, payload.destination))
    record_audit(db, action="file.moved", user=ctx.user, request=request,
                 target=payload.source, detail=f"to={payload.destination} website={site.primary_domain}")
    return result


@router.post("/api/websites/{website_id}/files/chmod")
def chmod_file(
    website_id: int,
    payload: FileChmodIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx, write=True)
    result = _guard(lambda: manager.chmod(payload.path, payload.mode, recursive=payload.recursive))
    record_audit(db, action="file.chmod", user=ctx.user, request=request,
                 target=payload.path, detail=f"mode={payload.mode} website={site.primary_domain}")
    return result


@router.post("/api/websites/{website_id}/files/zip")
def create_archive(
    website_id: int,
    payload: FileZipIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx, write=True)
    result = _guard(lambda: manager.create_zip(payload.paths, payload.destination))
    record_audit(db, action="file.archive_created", user=ctx.user, request=request,
                 target=payload.destination, detail=f"website={site.primary_domain}")
    return result


@router.post("/api/websites/{website_id}/files/extract")
def extract_archive(
    website_id: int,
    payload: FileExtractIn,
    request: Request,
    ctx: AuthContext = Depends(require_write),
    db: Session = Depends(get_db),
):
    site, manager = site_manager(db, website_id, ctx, write=True)
    result = _guard(lambda: manager.extract(payload.archive, payload.destination))
    record_audit(db, action="file.archive_extracted", user=ctx.user, request=request,
                 target=payload.archive, detail=f"website={site.primary_domain}")
    return result


@router.get("/api/websites/{website_id}/files/search")
def search_files(
    website_id: int,
    q: str = Query(min_length=2, max_length=200),
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    _site, manager = site_manager(db, website_id, ctx)
    return _guard(lambda: manager.search(q))


@router.get("/api/websites/{website_id}/files/usage")
def file_usage(
    website_id: int,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    _site, manager = site_manager(db, website_id, ctx)
    return _guard(lambda: manager.directory_usage())
