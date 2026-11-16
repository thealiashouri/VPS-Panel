"""Shared API helpers."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..config import settings
from ..deps import AuthContext, can_manage_site
from ..models import Website
from ..services.files import FileError, FileManager


def load_site(db: Session, website_id: int, ctx: AuthContext, *, write: bool = False) -> Website:
    website = db.get(Website, website_id)
    if website is None:
        raise HTTPException(status_code=404, detail="Website not found")
    if not can_manage_site(ctx.user, website.owner_id):
        raise HTTPException(status_code=403, detail="You do not have access to this website")
    if write and ctx.user.role == "viewer":
        raise HTTPException(status_code=403, detail="Viewer accounts are read-only")
    return website


def site_manager(db: Session, website_id: int, ctx: AuthContext, *, write: bool = False) -> tuple[Website, FileManager]:
    website = load_site(db, website_id, ctx, write=write)
    try:
        manager = FileManager(
            website.document_root,
            edit_max_kb=settings.file_edit_max_kb,
            upload_max_mb=settings.max_upload_mb,
        )
    except FileError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return website, manager
