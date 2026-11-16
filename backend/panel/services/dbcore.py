"""Database engine adapters.

MySQL/MariaDB and PostgreSQL are managed through their native administrative
credentials configured in the panel environment (``PANEL_MYSQL_*`` /
``PANEL_POSTGRES_*``).  A SQLite adapter exists for development and testing of
the panel itself; it is never presented as a hosting database engine unless it
is explicitly enabled.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import string
import subprocess
from pathlib import Path

from .. import privileged
from ..config import settings

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
USER_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
RESERVED = {"mysql", "information_schema", "performance_schema", "sys", "postgres", "template0", "template1", "panel"}


class DatabaseEngineError(RuntimeError):
    pass


def validate_identifier(value: str, kind: str = "database") -> str:
    value = (value or "").strip().lower()
    pattern = USER_RE if kind == "user" else NAME_RE
    if not pattern.match(value):
        raise DatabaseEngineError(
            f"Invalid {kind} name: use 2-41 lowercase letters, digits or underscores starting with a letter"
        )
    if value in RESERVED or value.startswith("panel_"):
        raise DatabaseEngineError(f"'{value}' is reserved")
    return value


def generate_password(length: int = 28) -> str:
    alphabet = string.ascii_letters + string.digits + "!%^*-_=+"
    while True:
        candidate = "".join(secrets.choice(alphabet) for _ in range(length))
        if any(c.islower() for c in candidate) and any(c.isupper() for c in candidate) and any(c.isdigit() for c in candidate):
            return candidate


class BaseProvider:
    engine = "base"

    def available(self) -> tuple[bool, str]:
        return False, "Not implemented"

    def create(self, name: str, user: str, password: str) -> None:
        raise DatabaseEngineError("Engine unavailable")

    def drop(self, name: str, user: str) -> None:
        raise DatabaseEngineError("Engine unavailable")

    def set_password(self, name: str, user: str, password: str) -> None:
        raise DatabaseEngineError("Engine unavailable")

    def dump(self, name: str, destination: Path) -> None:
        raise DatabaseEngineError("Engine unavailable")

    def restore(self, name: str, source: Path) -> None:
        raise DatabaseEngineError("Engine unavailable")


class MySQLProvider(BaseProvider):
    engine = "mysql"

    def __init__(self) -> None:
        self.host = os.environ.get("PANEL_MYSQL_HOST", "127.0.0.1")
        self.port = int(os.environ.get("PANEL_MYSQL_PORT", "3306"))
        self.admin_user = os.environ.get("PANEL_MYSQL_ADMIN_USER", "root")
        self.admin_password = os.environ.get("PANEL_MYSQL_ADMIN_PASSWORD", "")
        self.socket = os.environ.get("PANEL_MYSQL_SOCKET", "") or None

    def _connect(self, database: str | None = None):
        try:
            import pymysql
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise DatabaseEngineError(
                "The MySQL client library is not installed; install the 'mysql' extra"
            ) from exc
        try:
            return pymysql.connect(
                host=self.host,
                port=self.port,
                user=self.admin_user,
                password=self.admin_password,
                database=database,
                unix_socket=self.socket,
                connect_timeout=5,
                autocommit=True,
                charset="utf8mb4",
            )
        except Exception as exc:  # pragma: no cover - depends on host services
            raise DatabaseEngineError(f"Cannot connect to MySQL as {self.admin_user}: {exc}") from exc

    def available(self) -> tuple[bool, str]:
        if not shutil.which("mysqldump"):
            return False, "mysqldump is not installed"
        try:
            connection = self._connect()
            connection.close()
            return True, "MySQL/MariaDB reachable"
        except DatabaseEngineError as exc:
            return False, str(exc)

    def create(self, name: str, user: str, password: str) -> None:
        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute(f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
                cursor.execute(f"CREATE USER %s@'localhost' IDENTIFIED BY %s", (user, password))
                cursor.execute(f"GRANT ALL PRIVILEGES ON `{name}`.* TO %s@'localhost'", (user,))
                cursor.execute("FLUSH PRIVILEGES")
        finally:
            connection.close()

    def drop(self, name: str, user: str) -> None:
        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute(f"DROP DATABASE IF EXISTS `{name}`")
                cursor.execute("DROP USER IF EXISTS %s@'localhost'", (user,))
        finally:
            connection.close()

    def set_password(self, name: str, user: str, password: str) -> None:
        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute("ALTER USER %s@'localhost' IDENTIFIED BY %s", (user, password))
        finally:
            connection.close()

    def _dump_argv(self, name: str) -> list[str]:
        argv = ["mysqldump", "--single-transaction", "--routines", "--triggers", "-h", self.host, "-P", str(self.port), "-u", self.admin_user]
        if self.socket:
            argv += ["--socket", self.socket]
        return argv + [name]

    def dump(self, name: str, destination: Path) -> None:
        env = {**os.environ, "MYSQL_PWD": self.admin_password}
        try:
            with destination.open("wb") as handle:
                result = subprocess.run(
                    self._dump_argv(name), stdout=handle, stderr=subprocess.PIPE,
                    env=env, timeout=1800, shell=False, check=False,
                )
        except FileNotFoundError as exc:
            raise DatabaseEngineError("mysqldump is not installed") from exc
        if result.returncode != 0 or destination.stat().st_size == 0:
            raise DatabaseEngineError(f"mysqldump failed: {result.stderr.decode(errors='replace')[:1000]}")

    def restore(self, name: str, source: Path) -> None:
        env = {**os.environ, "MYSQL_PWD": self.admin_password}
        argv = ["mysql", "-h", self.host, "-P", str(self.port), "-u", self.admin_user]
        if self.socket:
            argv += ["--socket", self.socket]
        argv.append(name)
        with source.open("rb") as handle:
            result = subprocess.run(argv, stdin=handle, capture_output=True, env=env, timeout=1800, shell=False, check=False)
        if result.returncode != 0:
            raise DatabaseEngineError(f"mysql import failed: {result.stderr.decode(errors='replace')[:1000]}")


class PostgresProvider(BaseProvider):
    engine = "postgresql"

    def __init__(self) -> None:
        self.host = os.environ.get("PANEL_POSTGRES_HOST", "127.0.0.1")
        self.port = int(os.environ.get("PANEL_POSTGRES_PORT", "5432"))
        self.admin_user = os.environ.get("PANEL_POSTGRES_ADMIN_USER", "postgres")
        self.admin_password = os.environ.get("PANEL_POSTGRES_ADMIN_PASSWORD", "")
        self.maintenance_db = os.environ.get("PANEL_POSTGRES_MAINTENANCE_DB", "postgres")

    def _connect(self, database: str | None = None):
        try:
            import psycopg
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise DatabaseEngineError(
                "The PostgreSQL client library is not installed; install the 'postgres' extra"
            ) from exc
        try:
            return psycopg.connect(
                host=self.host, port=self.port, user=self.admin_user,
                password=self.admin_password, dbname=database or self.maintenance_db,
                connect_timeout=5, autocommit=True,
            )
        except Exception as exc:  # pragma: no cover - depends on host services
            raise DatabaseEngineError(f"Cannot connect to PostgreSQL: {exc}") from exc

    def available(self) -> tuple[bool, str]:
        if not shutil.which("pg_dump"):
            return False, "pg_dump is not installed"
        try:
            self._connect().close()
            return True, "PostgreSQL reachable"
        except DatabaseEngineError as exc:
            return False, str(exc)

    def create(self, name: str, user: str, password: str) -> None:
        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute(f'CREATE ROLE "{user}" LOGIN PASSWORD %s', (password,))
                cursor.execute(f'CREATE DATABASE "{name}" OWNER "{user}"')
        finally:
            connection.close()

    def drop(self, name: str, user: str) -> None:
        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
                cursor.execute(f'DROP ROLE IF EXISTS "{user}"')
        finally:
            connection.close()

    def set_password(self, name: str, user: str, password: str) -> None:
        connection = self._connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute(f'ALTER ROLE "{user}" WITH PASSWORD %s', (password,))
        finally:
            connection.close()

    def dump(self, name: str, destination: Path) -> None:
        env = {**os.environ, "PGPASSWORD": self.admin_password}
        result = subprocess.run(
            ["pg_dump", "-h", self.host, "-p", str(self.port), "-U", self.admin_user, "-Fc", name],
            capture_output=True, env=env, timeout=1800, shell=False, check=False,
        )
        if result.returncode != 0 or not result.stdout:
            raise DatabaseEngineError(f"pg_dump failed: {result.stderr.decode(errors='replace')[:1000]}")
        destination.write_bytes(result.stdout)

    def restore(self, name: str, source: Path) -> None:
        env = {**os.environ, "PGPASSWORD": self.admin_password}
        result = subprocess.run(
            ["pg_restore", "-h", self.host, "-p", str(self.port), "-U", self.admin_user,
             "--clean", "--if-exists", "--no-owner", "-d", name, str(source)],
            capture_output=True, env=env, timeout=1800, shell=False, check=False,
        )
        if result.returncode not in (0, 1):  # pg_restore warns with exit 1
            raise DatabaseEngineError(f"pg_restore failed: {result.stderr.decode(errors='replace')[:1000]}")


class SQLiteProvider(BaseProvider):
    engine = "sqlite"

    def available(self) -> tuple[bool, str]:
        if settings.environment == "development" or os.environ.get("PANEL_ENABLE_SQLITE_ENGINE") == "1":
            return True, "Development SQLite engine enabled"
        return False, "SQLite hosting databases are only available in development mode"

    def _path(self, name: str) -> Path:
        return settings.databases_dir / f"{name}.sqlite3"

    def create(self, name: str, user: str, password: str) -> None:
        import sqlite3

        connection = sqlite3.connect(self._path(name))
        connection.execute("PRAGMA journal_mode=WAL")
        connection.close()

    def drop(self, name: str, user: str) -> None:
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(self._path(name)) + suffix)
            path.unlink(missing_ok=True)

    def set_password(self, name: str, user: str, password: str) -> None:
        # SQLite has no users; the credential is stored for the UI only.
        return None

    def dump(self, name: str, destination: Path) -> None:
        import sqlite3

        source = sqlite3.connect(self._path(name))
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()

    def restore(self, name: str, source: Path) -> None:
        import sqlite3

        source_conn = sqlite3.connect(source)
        target_conn = sqlite3.connect(self._path(name))
        try:
            source_conn.backup(target_conn)
        finally:
            target_conn.close()
            source_conn.close()


def get_provider(engine: str) -> BaseProvider:
    mapping = {"mysql": MySQLProvider, "mariadb": MySQLProvider, "postgresql": PostgresProvider, "sqlite": SQLiteProvider}
    provider = mapping.get(engine)
    if provider is None:
        raise DatabaseEngineError(f"Unsupported database engine: {engine}")
    return provider()


def engine_matrix() -> list[dict]:
    result = []
    for engine in ("mysql", "mariadb", "postgresql", "sqlite"):
        provider = get_provider(engine)
        ok, detail = provider.available()
        result.append({"engine": engine, "available": ok, "detail": detail})
    return result
