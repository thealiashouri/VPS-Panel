"""Configuration for the panel.

All values can be overridden with ``PANEL_*`` environment variables.  The
installer writes a small environment file consumed by systemd, so the panel
process never needs a writable checkout.
"""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from . import __version__


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PANEL_", env_file=".env", extra="ignore"
    )

    app_name: str = "VPS Panel"
    version: str = __version__
    environment: str = "production"

    data_dir: Path = Path("data")
    database_url: str | None = None
    host: str = "127.0.0.1"
    port: int = 8000
    public_url: str = ""
    timezone: str = "UTC"

    session_hours: int = 12
    secure_cookies: bool = True
    allowed_origins: str = ""
    trust_proxy_headers: bool = True

    max_upload_mb: int = 512
    file_edit_max_kb: int = 1024
    metrics_interval: int = 5
    metrics_retention: int = 720  # samples (~1 hour at 5s resolution)

    default_backup_retention: int = 7
    backup_schedule: str = "daily"  # off | daily | weekly | monthly

    setup_token_file: str = "secrets/setup-token"

    @property
    def data_path(self) -> Path:
        path = self.data_dir
        if not path.is_absolute():
            path = Path.cwd() / path
        return path.resolve()

    @property
    def secrets_dir(self) -> Path:
        return self._dir("secrets")

    @property
    def sites_dir(self) -> Path:
        return self._dir("www")

    @property
    def nginx_dir(self) -> Path:
        return self._dir("nginx/sites")

    @property
    def ssl_dir(self) -> Path:
        return self._dir("ssl")

    @property
    def backups_dir(self) -> Path:
        return self._dir("backups")

    @property
    def databases_dir(self) -> Path:
        return self._dir("databases")

    @property
    def logs_dir(self) -> Path:
        return self._dir("logs")

    @property
    def staging_dir(self) -> Path:
        return self._dir("staging")

    @property
    def uploads_tmp_dir(self) -> Path:
        return self._dir("tmp")

    def _dir(self, name: str) -> Path:
        path = self.data_path / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_path / 'panel.db').as_posix()}"

    @property
    def cors_origins(self) -> list[str]:
        if self.allowed_origins:
            return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]
        if self.environment == "development":
            return ["http://localhost:5173", "http://127.0.0.1:5173"]
        return []

    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def setup_token_path(self) -> Path:
        return self.data_path / self.setup_token_file

    def read_or_create_setup_token(self) -> str:
        path = self.setup_token_path
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        token = secrets.token_urlsafe(32)
        _write_private(path, token + "\n")
        return token


def _write_private(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(content)
    try:
        os.chmod(path, 0o600)
    except OSError:  # pragma: no cover - Windows / restricted filesystems
        pass


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
