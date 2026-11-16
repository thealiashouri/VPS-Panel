"""In-process scheduler for backups and certificate checks.

Kept deliberately small: a single thread ticking once a minute.  A distributed
task queue is not required for a single-server control panel, and avoiding one
keeps installation and recovery simple.
"""

from __future__ import annotations

import os
import threading
from datetime import datetime, timedelta

from sqlalchemy import select

from ..config import settings
from ..db import SessionLocal
from ..models import Backup, Certificate, setting_get, setting_set, utcnow
from .backups import BackupService
from .ssl import renew_due


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _due(last: datetime | None, schedule: str) -> bool:
    now = utcnow()
    if last is None:
        return True
    deltas = {"daily": timedelta(hours=24), "weekly": timedelta(days=7), "monthly": timedelta(days=28)}
    delta = deltas.get(schedule)
    return bool(delta and now - last >= delta)


class Scheduler:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if os.environ.get("PANEL_DISABLE_SCHEDULER") == "1":
            return
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="panel-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # pragma: no cover - background safety
                pass
            self._stop.wait(60)

    def tick(self) -> dict:
        created: list[int] = []
        renewed = 0
        db = SessionLocal()
        try:
            schedule = setting_get(db, "backup_schedule", settings.backup_schedule)
            last = _parse(setting_get(db, "backup_last_run", ""))
            if schedule in {"daily", "weekly", "monthly"} and _due(last, schedule):
                created = BackupService(db).run_scheduled()
                setting_set(db, "backup_last_run", utcnow().isoformat())
            last_cert = _parse(setting_get(db, "certificate_check_last_run", ""))
            if _due(last_cert, "daily"):
                renewed = renew_due(db)
                setting_set(db, "certificate_check_last_run", utcnow().isoformat())
        finally:
            db.close()
        return {"backups": created, "certificates_renewed": renewed}


scheduler = Scheduler()
