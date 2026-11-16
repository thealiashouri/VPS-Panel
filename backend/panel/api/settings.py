"""Panel settings and health endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from .. import privileged
from ..audit import record_audit
from ..config import settings
from ..db import get_db
from ..deps import AuthContext, require_role
from ..models import setting_get, setting_set
from ..schemas import PanelSettingsIn
from ..services import storage

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def get_settings(ctx: AuthContext = Depends(require_role("operator")), db: Session = Depends(get_db)):
    return {
        "name": settings.app_name,
        "version": settings.version,
        "environment": settings.environment,
        "public_url": setting_get(db, "public_url", settings.public_url),
        "session_hours": int(setting_get(db, "session_hours", str(settings.session_hours))),
        "data_dir": str(settings.data_path),
        "database": "postgresql" if "postgresql" in settings.sqlalchemy_url else "sqlite",
        "backup_schedule": setting_get(db, "backup_schedule", settings.backup_schedule),
        "backup_retention": setting_get(db, "backup_retention", str(settings.default_backup_retention)),
        "remote_storage": {k: v for k, v in storage.load_config(db).items() if k not in {"secret_key", "password"}},
        "capabilities": privileged.capabilities(),
        "limits": {
            "upload_mb": settings.max_upload_mb,
            "editor_kb": settings.file_edit_max_kb,
        },
    }


@router.put("")
def update_settings(
    payload: PanelSettingsIn,
    request: Request,
    ctx: AuthContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    changes = payload.model_dump(exclude_none=True)
    if "public_url" in changes:
        setting_set(db, "public_url", changes["public_url"])
    if "session_hours" in changes:
        setting_set(db, "session_hours", str(changes["session_hours"]))
    record_audit(db, action="settings.updated", user=ctx.user, request=request,
                 detail=", ".join(changes.keys()) or "no changes")
    return get_settings(ctx, db)
