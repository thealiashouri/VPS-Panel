"""Pydantic request models (validated before any service code runs)."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, max_length=10)


class SetupIn(BaseModel):
    token: str = Field(min_length=16, max_length=200)
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=12, max_length=256)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value):
            raise ValueError("Enter a valid email address")
        return value.lower()


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class TotpEnableIn(BaseModel):
    code: str = Field(min_length=6, max_length=10)
    password: str = Field(min_length=1, max_length=256)


class TotpDisableIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class UserCreateIn(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=12, max_length=256)
    role: Literal["admin", "operator", "user", "viewer"] = "user"


class UserUpdateIn(BaseModel):
    role: Literal["admin", "operator", "user", "viewer"] | None = None
    is_active: bool | None = None
    email: str | None = Field(default=None, max_length=255)


class UserPasswordIn(BaseModel):
    new_password: str = Field(min_length=12, max_length=256)


class WebsiteCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    domain: str = Field(min_length=3, max_length=253)
    runtime: Literal["static", "php", "node", "python"] = "static"
    php_version: Literal["8.1", "8.2", "8.3", "8.4"] | None = None
    app_port: int | None = Field(default=None, ge=1024, le=65535)
    owner_id: int | None = None
    nginx_extra: str = Field(default="", max_length=20000)
    env_vars: dict[str, str] = Field(default_factory=dict)


class WebsiteUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    runtime: Literal["static", "php", "node", "python"] | None = None
    php_version: Literal["8.1", "8.2", "8.3", "8.4"] | None = None
    app_port: int | None = Field(default=None, ge=1024, le=65535)
    nginx_extra: str | None = Field(default=None, max_length=20000)
    env_vars: dict[str, str] | None = None
    document_root: str | None = Field(default=None, max_length=500)


class StatusIn(BaseModel):
    status: Literal["active", "suspended"]


class DomainCreateIn(BaseModel):
    name: str = Field(min_length=3, max_length=253)
    kind: Literal["alias", "subdomain"] = "alias"


class DomainUpdateIn(BaseModel):
    redirect_www: bool | None = None
    force_https: bool | None = None


class FilePathIn(BaseModel):
    path: str = Field(default="", max_length=2000)


class FileWriteIn(BaseModel):
    path: str = Field(min_length=1, max_length=2000)
    content: str = Field(max_length=4_000_000)


class FileRenameIn(BaseModel):
    path: str = Field(min_length=1, max_length=2000)
    name: str = Field(min_length=1, max_length=255)


class FileMoveIn(BaseModel):
    source: str = Field(min_length=1, max_length=2000)
    destination: str = Field(min_length=1, max_length=2000)


class FileDeleteIn(BaseModel):
    path: str = Field(min_length=1, max_length=2000)
    recursive: bool = False


class FileChmodIn(BaseModel):
    path: str = Field(min_length=1, max_length=2000)
    mode: str = Field(min_length=3, max_length=4)
    recursive: bool = False


class FileZipIn(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=200)
    destination: str = Field(min_length=1, max_length=2000)


class FileExtractIn(BaseModel):
    archive: str = Field(min_length=1, max_length=2000)
    destination: str = Field(default="", max_length=2000)


class DatabaseCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=41)
    engine: Literal["mysql", "mariadb", "postgresql", "sqlite"] = "mysql"
    db_user: str | None = Field(default=None, max_length=32)
    website_id: int | None = None


class SslIssueIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    allow_dns_mismatch: bool = False


class SslManualIn(BaseModel):
    certificate: str = Field(min_length=100, max_length=20000)
    private_key: str = Field(min_length=100, max_length=20000)


class BackupCreateIn(BaseModel):
    kind: Literal["site", "database", "panel"]
    target_id: int | None = None
    label: str = Field(default="", max_length=200)


class BackupSettingsIn(BaseModel):
    schedule: Literal["off", "daily", "weekly", "monthly"] | None = None
    retention: int | None = Field(default=None, ge=1, le=365)


class StorageConfigIn(BaseModel):
    type: Literal["local", "s3", "sftp", "none"]
    bucket: str | None = None
    prefix: str | None = None
    endpoint_url: str | None = None
    region: str | None = None
    access_key: str | None = None
    secret_key: str | None = None
    host: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = None
    path: str | None = None
    password: str | None = None
    key_path: str | None = None


class TokenCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    scopes: list[Literal["read", "write"]] = Field(default_factory=lambda: ["read"])
    expires_in_days: int | None = Field(default=90, ge=1, le=3650)


class AppInstallIn(BaseModel):
    app: Literal["static", "wordpress", "laravel", "node", "python"]
    allow_third_party: bool = False


class ServiceActionIn(BaseModel):
    action: Literal["start", "stop", "restart", "reload"]


class CronCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    schedule: str = Field(min_length=9, max_length=100)
    command: str = Field(min_length=1, max_length=2000)
    enabled: bool = True
    website_id: int | None = None


class PanelSettingsIn(BaseModel):
    public_url: str | None = Field(default=None, max_length=255)
    session_hours: int | None = Field(default=None, ge=1, le=168)
