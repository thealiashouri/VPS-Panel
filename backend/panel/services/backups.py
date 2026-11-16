"""Backup, verification, retention and restore.

Design rules enforced here:

* A backup is ``running`` until its encrypted archive has been decrypted,
  hashed and structurally validated; only then does it become ``verified``.
* The encryption key lives in ``<data>/secrets/backup.key`` and is never part of
  the backup payload.
* Retention never removes the newest verified backup or the last remaining one.
* Restores always take a safety snapshot of the current state first.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Backup, DatabaseInstance, Website, setting_get, setting_set, utcnow
from . import crypto_stream, storage
from .databases import export_database, import_database
from .websites import WebsiteService


class BackupError(ValueError):
    pass


def _stamp() -> str:
    return datetime.utcnow().strftime("%Y%m%d-%H%M%S")


class BackupService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------ create

    def create(self, *, kind: str, target_id: int | None = None, user_id: int | None = None, label: str = "") -> Backup:
        if kind not in {"site", "database", "panel"}:
            raise BackupError("Unsupported backup kind")
        target = self._target(kind, target_id)
        record = Backup(kind=kind, target_id=target_id, label=label or self._default_label(kind, target), status="running", created_by=user_id)
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)

        workdir = Path(tempfile.mkdtemp(prefix=f"backup-{record.id}-", dir=settings.staging_dir))
        try:
            payload = workdir / "payload"
            payload.mkdir()
            manifest = self._build_payload(payload, kind, target)
            (payload / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
            archive = workdir / "archive.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                tar.add(payload, arcname=".")
            encrypted = workdir / "archive.tar.gz.enc"
            plaintext_hash = crypto_stream.encrypt_file(archive, encrypted)
            if not self._validate_archive(encrypted, plaintext_hash):
                raise BackupError("Backup failed self-verification")
            destination = settings.backups_dir / kind
            destination.mkdir(parents=True, exist_ok=True)
            final = destination / f"{_stamp()}-{kind}-{record.id}.tar.gz.enc"
            shutil.move(str(encrypted), final)
            record.path = str(final)
            record.sha256 = plaintext_hash
            record.size_bytes = final.stat().st_size
            record.encrypted = True
            record.verified_at = utcnow()
            record.status = "verified"
            final.with_suffix(final.suffix + ".sha256").write_text(plaintext_hash + "\n", encoding="utf-8")
            remote_name = "local"
            try:
                remote = storage.get_storage(self.db)
                if remote and remote.name != "local":
                    key = f"{kind}/{final.name}"
                    remote.upload(final, key)
                    remote_name = remote.name
            except storage.StorageError as exc:
                record.remote = f"local (remote upload failed: {exc})"[:40]
            else:
                record.remote = remote_name
            self.db.commit()
            self.enforce_retention(kind, target_id)
            return record
        except Exception as exc:
            record.status = "failed"
            record.error = str(exc)[:4000]
            self.db.commit()
            raise BackupError(f"Backup failed: {exc}") from exc
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def _target(self, kind: str, target_id: int | None):
        if kind == "site":
            website = self.db.get(Website, target_id) if target_id else None
            if website is None:
                raise BackupError("Website not found")
            return website
        if kind == "database":
            record = self.db.get(DatabaseInstance, target_id) if target_id else None
            if record is None:
                raise BackupError("Database not found")
            return record
        return None

    def _default_label(self, kind: str, target) -> str:
        if kind == "site":
            return f"Website {target.primary_domain}"
        if kind == "database":
            return f"Database {target.name} ({target.engine})"
        return "Panel configuration"

    def _build_payload(self, payload: Path, kind: str, target) -> dict:
        manifest = {
            "format": 1,
            "kind": kind,
            "created_at": utcnow().isoformat(),
            "panel_version": settings.version,
        }
        if kind == "site":
            root = Path(target.document_root).resolve()
            if not root.is_relative_to(settings.sites_dir.resolve()):
                raise BackupError("Website root is outside the panel sites directory")
            shutil.copytree(root, payload / "site", symlinks=False, ignore_dangling_symlinks=True)
            WebsiteService(self.db).stage_config(target)
            config_path = settings.nginx_dir / f"vpspanel-{target.slug}.conf"
            if config_path.exists():
                shutil.copy2(config_path, payload / "nginx.conf")
            manifest["website"] = {
                "id": target.id,
                "slug": target.slug,
                "name": target.name,
                "primary_domain": target.primary_domain,
                "runtime": target.runtime,
                "document_root": target.document_root,
                "ssl_enabled": target.ssl_enabled,
                "env_vars": target.env_dict(),
            }
            manifest["files"] = ["site/", "nginx.conf"]
        elif kind == "database":
            dump_path = payload / "database.sql"
            export_database(target, dump_path)
            if dump_path.stat().st_size == 0:
                raise BackupError("Database export produced an empty dump")
            manifest["database"] = {
                "id": target.id,
                "name": target.name,
                "engine": target.engine,
                "db_user": target.db_user,
                "website_id": target.website_id,
            }
            manifest["files"] = ["database.sql"]
        else:
            exported = payload / "settings.json"
            exported.write_text(json.dumps(self._panel_metadata(), indent=2, default=str), encoding="utf-8")
            db_path = None
            if settings.sqlalchemy_url.startswith("sqlite"):
                db_path = settings.data_path / "panel.db"
            if db_path and db_path.exists():
                target_db = payload / "panel.db"
                source = sqlite3.connect(db_path)
                dest = sqlite3.connect(target_db)
                try:
                    source.backup(dest)
                finally:
                    dest.close()
                    source.close()
            manifest["files"] = ["settings.json"] + (["panel.db"] if db_path else [])
            manifest["note"] = "Restore panel metadata with restore-panel.sh; the live database is not replaced over HTTP."
        return manifest

    def _panel_metadata(self) -> dict:
        from ..models import Domain, Setting

        return {
            "settings": {row.key: row.value for row in self.db.scalars(select(Setting))},
            "domains": [
                {"website_id": d.website_id, "name": d.name, "kind": d.kind, "redirect_www": d.redirect_www, "force_https": d.force_https}
                for d in self.db.scalars(select(Domain))
            ],
            "websites": [
                {"slug": w.slug, "name": w.name, "primary_domain": w.primary_domain, "runtime": w.runtime}
                for w in self.db.scalars(select(Website))
            ],
        }

    # ------------------------------------------------------------------ verify

    def _validate_archive(self, encrypted_path: Path, expected_hash: str) -> bool:
        temp_dir = Path(tempfile.mkdtemp(prefix="verify-", dir=settings.staging_dir))
        try:
            plain = temp_dir / "archive.tar.gz"
            actual = crypto_stream.decrypt_file(encrypted_path, plain)
            if actual != expected_hash:
                return False
            with tarfile.open(plain, "r:gz") as tar:
                names = tar.getnames()
                if "./manifest.json" not in names and "manifest.json" not in names:
                    return False
                member = tar.extractfile("./manifest.json") or tar.extractfile("manifest.json")
                if member is None:
                    return False
                data = json.loads(member.read().decode("utf-8"))
                return data.get("format") == 1
        except (tarfile.TarError, crypto_stream.DecryptionError, ValueError, OSError):
            return False
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def verify(self, record: Backup) -> Backup:
        if not record.path or not Path(record.path).exists():
            record.status = "failed"
            record.error = "Backup file is missing"
            self.db.commit()
            raise BackupError(record.error)
        if not record.sha256:
            raise BackupError("Backup has no recorded checksum")
        if not self._validate_archive(Path(record.path), record.sha256):
            record.status = "failed"
            record.error = "Integrity verification failed"
            self.db.commit()
            raise BackupError(record.error)
        record.status = "verified"
        record.verified_at = utcnow()
        record.error = ""
        self.db.commit()
        return record

    # ----------------------------------------------------------------- restore

    def restore(self, record: Backup) -> dict:
        if record.status != "verified":
            self.verify(record)
        if not record.path:
            raise BackupError("Backup has no file")
        workdir = Path(tempfile.mkdtemp(prefix="restore-", dir=settings.staging_dir))
        try:
            plain = workdir / "archive.tar.gz"
            actual = crypto_stream.decrypt_file(Path(record.path), plain)
            if actual != record.sha256:
                raise BackupError("Checksum mismatch; refusing to restore")
            content = workdir / "content"
            content.mkdir(parents=True, exist_ok=True)
            with tarfile.open(plain, "r:gz") as tar:
                for member in tar.getmembers():
                    name = member.name
                    if name.startswith("/") or ".." in name.split("/"):
                        raise BackupError("Archive contains unsafe paths")
                tar.extractall(content, filter="data")
            manifest = json.loads((content / "manifest.json").read_text(encoding="utf-8"))
            if record.kind == "site":
                return self._restore_site(record, content, manifest)
            if record.kind == "database":
                return self._restore_database(record, content, manifest)
            raise BackupError(
                "Panel metadata backups are restored with restore-panel.sh, not over the web interface"
            )
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def _restore_site(self, record: Backup, content: Path, manifest: dict) -> dict:
        info = manifest.get("website") or {}
        website = self.db.get(Website, info.get("id") or record.target_id)
        if website is None:
            raise BackupError("The website for this backup no longer exists")
        if website.slug != info.get("slug"):
            raise BackupError("Backup does not belong to this website")
        payload = content / "site"
        if not payload.is_dir():
            raise BackupError("Backup does not contain website files")
        root = Path(website.document_root).resolve()
        if not root.is_relative_to(settings.sites_dir.resolve()):
            raise BackupError("Refusing to restore outside the panel sites directory")
        safety = self.create(kind="site", target_id=website.id, label=f"Pre-restore safety copy of {website.primary_domain}")
        for entry in root.iterdir():
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
        for entry in payload.iterdir():
            target = root / entry.name
            if entry.is_dir():
                shutil.copytree(entry, target, dirs_exist_ok=True)
            else:
                shutil.copy2(entry, target)
        nginx_conf = content / "nginx.conf"
        if nginx_conf.exists():
            (settings.nginx_dir / f"vpspanel-{website.slug}.conf").write_text(nginx_conf.read_text(encoding="utf-8"), encoding="utf-8")
        WebsiteService(self.db).stage_config(website)
        return {
            "restored": "site",
            "website": website.primary_domain,
            "safety_backup_id": safety.id,
            "note": "The staged Nginx configuration was restored; apply it from the website page to activate.",
        }

    def _restore_database(self, record: Backup, content: Path, manifest: dict) -> dict:
        info = manifest.get("database") or {}
        target = self.db.get(DatabaseInstance, info.get("id") or record.target_id)
        if target is None:
            raise BackupError("The database for this backup no longer exists")
        dump = content / "database.sql"
        if not dump.exists():
            raise BackupError("Backup does not contain a database dump")
        safety = self.create(kind="database", target_id=target.id, label=f"Pre-restore safety copy of {target.name}")
        import_database(target, dump)
        return {"restored": "database", "database": target.name, "safety_backup_id": safety.id}

    # --------------------------------------------------------------- retention

    def enforce_retention(self, kind: str, target_id: int | None) -> int:
        try:
            keep = max(1, int(setting_get(self.db, "backup_retention", str(settings.default_backup_retention))))
        except ValueError:
            keep = settings.default_backup_retention
        query = select(Backup).where(Backup.kind == kind, Backup.status == "verified")
        if target_id is None:
            query = query.where(Backup.target_id.is_(None))
        else:
            query = query.where(Backup.target_id == target_id)
        verified = list(self.db.scalars(query.order_by(Backup.created_at.desc())))
        pruned = 0
        for index, old in enumerate(verified):
            if index < keep:
                continue
            # Never delete the only valid backup for this target.
            if len(verified) - pruned <= 1:
                break
            if old.path:
                Path(old.path).unlink(missing_ok=True)
                sidecar = Path(old.path + ".sha256")
                sidecar.unlink(missing_ok=True)
            old.path = None
            old.status = "pruned"
            pruned += 1
        if pruned:
            self.db.commit()
        return pruned

    # ------------------------------------------------------------------ delete

    def delete(self, record: Backup) -> None:
        if record.path:
            Path(record.path).unlink(missing_ok=True)
            Path(record.path + ".sha256").unlink(missing_ok=True)
        self.db.delete(record)
        self.db.commit()

    # --------------------------------------------------------------- scheduler

    def run_scheduled(self) -> list[int]:
        """Back up every website and database; returns created backup ids."""
        created: list[int] = []
        for website in self.db.scalars(select(Website)):
            try:
                created.append(self.create(kind="site", target_id=website.id, label="Scheduled website backup").id)
            except BackupError:
                continue
        for database in self.db.scalars(select(DatabaseInstance)):
            try:
                created.append(self.create(kind="database", target_id=database.id, label="Scheduled database backup").id)
            except BackupError:
                continue
        try:
            created.append(self.create(kind="panel", label="Scheduled panel backup").id)
        except BackupError:
            pass
        setting_set(self.db, "backup_last_run", utcnow().isoformat())
        return created
