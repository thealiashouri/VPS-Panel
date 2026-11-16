"""Remote backup storage adapters: local directory, S3-compatible, SFTP.

Credentials are stored encrypted with the panel key (``remote_storage``
setting).  Adapters are optional: if the relevant library is missing the UI
reports the adapter as unavailable instead of failing silently.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import settings
from ..models import setting_get, setting_set
from ..security import decrypt_secret, encrypt_secret

SETTING_KEY = "remote_storage"


class StorageError(RuntimeError):
    pass


class LocalStorage:
    name = "local"

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or (settings.backups_dir / "remote")
        self.root.mkdir(parents=True, exist_ok=True)

    def upload(self, local_path: Path, key: str) -> str:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local_path, target)
        return str(target)

    def download(self, key: str, destination: Path) -> None:
        source = self._resolve(key)
        if not source.exists():
            raise StorageError("Remote backup not found")
        shutil.copy2(source, destination)

    def delete(self, key: str) -> None:
        self._resolve(key).unlink(missing_ok=True)

    def _resolve(self, key: str) -> Path:
        clean = key.replace("\\", "/").lstrip("/")
        if not clean or ".." in clean.split("/"):
            raise StorageError("Invalid remote object key")
        return self.root / clean


class S3Storage:
    name = "s3"

    def __init__(self, config: dict) -> None:
        try:
            import boto3
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise StorageError("boto3 is not installed; install the 's3' extra") from exc
        bucket = config.get("bucket")
        if not bucket:
            raise StorageError("S3 bucket is required")
        self.bucket = bucket
        self.prefix = (config.get("prefix") or "").strip("/")
        self.client = boto3.client(
            "s3",
            endpoint_url=config.get("endpoint_url") or None,
            region_name=config.get("region") or "us-east-1",
            aws_access_key_id=config.get("access_key"),
            aws_secret_access_key=config.get("secret_key"),
        )

    def _key(self, key: str) -> str:
        return f"{self.prefix}/{key}".lstrip("/")

    def upload(self, local_path: Path, key: str) -> str:
        self.client.upload_file(str(local_path), self.bucket, self._key(key))
        return f"s3://{self.bucket}/{self._key(key)}"

    def download(self, key: str, destination: Path) -> None:
        try:
            self.client.download_file(self.bucket, self._key(key), str(destination))
        except Exception as exc:
            raise StorageError(f"S3 download failed: {exc}") from exc

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self._key(key))


class SftpStorage:
    name = "sftp"

    def __init__(self, config: dict) -> None:
        try:
            import paramiko
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise StorageError("paramiko is not installed; install the 'sftp' extra") from exc
        host = config.get("host")
        if not host:
            raise StorageError("SFTP host is required")
        self.host = host
        self.port = int(config.get("port") or 22)
        self.username = config.get("username") or "backup"
        self.remote_dir = (config.get("path") or "/backups").rstrip("/")
        self._paramiko = paramiko
        self._password = config.get("password")
        self._key_path = config.get("key_path")

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs = {"hostname": self.host, "port": self.port, "username": self.username, "timeout": 15}
        if self._key_path:
            kwargs["key_filename"] = self._key_path
        else:
            kwargs["password"] = self._password
        client.connect(**kwargs)
        self.sftp = client.open_sftp()
        self._client = client

    def _path(self, key: str) -> str:
        clean = key.replace("\\", "/").lstrip("/")
        if ".." in clean.split("/"):
            raise StorageError("Invalid remote key")
        try:
            self.sftp.stat(self.remote_dir)
        except OSError:
            self.sftp.mkdir(self.remote_dir)
        return f"{self.remote_dir}/{clean}"

    def upload(self, local_path: Path, key: str) -> str:
        remote = self._path(key)
        parts = remote.split("/")
        for index in range(2, len(parts)):
            partial = "/".join(parts[:index])
            try:
                self.sftp.stat(partial)
            except OSError:
                self.sftp.mkdir(partial)
        self.sftp.put(str(local_path), remote)
        return f"sftp://{self.host}{remote}"

    def download(self, key: str, destination: Path) -> None:
        self.sftp.get(self._path(key), str(destination))

    def delete(self, key: str) -> None:
        self.sftp.remove(self._path(key))


def load_config(db: Session) -> dict:
    raw = setting_get(db, SETTING_KEY, "")
    if not raw:
        return {"type": "local"}
    try:
        encrypted = json.loads(raw)
    except ValueError:
        return {"type": "local"}
    try:
        return json.loads(decrypt_secret(encrypted["payload"]))
    except (KeyError, ValueError):
        return {"type": "local"}


def save_config(db: Session, config: dict) -> dict:
    kind = (config.get("type") or "local").lower()
    if kind not in {"local", "s3", "sftp", "none"}:
        raise StorageError("Unsupported storage type")
    clean: dict = {"type": kind}
    if kind == "s3":
        for field in ("bucket", "prefix", "endpoint_url", "region", "access_key", "secret_key"):
            if config.get(field):
                clean[field] = str(config[field])
        if not clean.get("bucket") or not clean.get("access_key"):
            raise StorageError("S3 requires a bucket and access key")
    elif kind == "sftp":
        for field in ("host", "port", "username", "path", "password", "key_path"):
            if config.get(field):
                clean[field] = config[field]
        if not clean.get("host"):
            raise StorageError("SFTP requires a host")
    setting_set(db, SETTING_KEY, json.dumps({"payload": encrypt_secret(json.dumps(clean))}))
    return clean


def build(config: dict):
    kind = config.get("type", "local")
    if kind in {"none", ""}:
        return None
    if kind == "local":
        return LocalStorage()
    if kind == "s3":
        return S3Storage(config)
    if kind == "sftp":
        return SftpStorage(config)
    raise StorageError("Unsupported storage type")


def get_storage(db: Session):
    try:
        return build(load_config(db))
    except StorageError:
        raise
    except Exception as exc:
        raise StorageError(f"Remote storage unavailable: {exc}") from exc
