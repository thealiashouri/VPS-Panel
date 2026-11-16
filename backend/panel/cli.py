"""Command line utilities for installation and recovery.

Examples::

    python -m panel.cli init-db
    python -m panel.cli create-admin --username admin --email you@example.com --generate
    python -m panel.cli reset-password --username admin --generate
    python -m panel.cli create-token --username admin --name deploy --scopes read,write --days 30
    python -m panel.cli upgrade
    python -m panel.cli health
"""

from __future__ import annotations

import argparse
import getpass
import json
import secrets
import string
import sys
from datetime import timedelta

from sqlalchemy import func, select

from . import __version__
from .config import settings
from .db import SessionLocal, init_db
from .models import ApiToken, AuditLog, User, Website, utcnow
from .security import (
    WeakPasswordError,
    generate_api_token,
    hash_password,
    token_digest,
    validate_password_strength,
)


def generate_password(length: int = 24) -> str:
    alphabet = string.ascii_letters + string.digits + "!%^*-_=+"
    while True:
        candidate = "".join(secrets.choice(alphabet) for _ in range(length))
        try:
            validate_password_strength(candidate)
            return candidate
        except WeakPasswordError:
            continue


def _read_password(args) -> str:
    if getattr(args, "generate", False):
        password = generate_password()
        print(f"Generated password (shown once): {password}")
        return password
    if getattr(args, "password", None):
        return args.password
    password = getpass.getpass("Password: ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        raise SystemExit("Passwords do not match")
    return password


def cmd_init_db(_args) -> int:
    init_db()
    print(f"Database initialized at {settings.sqlalchemy_url}")
    return 0


def cmd_create_admin(args) -> int:
    init_db()
    password = _read_password(args)
    try:
        validate_password_strength(password)
    except WeakPasswordError as exc:
        raise SystemExit(f"Refusing weak password: {exc}")
    db = SessionLocal()
    try:
        if db.scalar(select(User).where(User.username == args.username)):
            raise SystemExit(f"User '{args.username}' already exists")
        if db.scalar(select(User).where(User.email == args.email.lower())):
            raise SystemExit(f"Email '{args.email}' is already registered")
        user = User(
            username=args.username,
            email=args.email.lower(),
            password_hash=hash_password(password),
            role=args.role,
            is_active=True,
        )
        db.add(user)
        db.add(AuditLog(username=args.username, action="cli.admin_created", target=args.username,
                        detail="Created by the vpspanel CLI"))
        db.commit()
        print(f"Created {args.role} account '{args.username}' ({args.email})")
    finally:
        db.close()
    return 0


def cmd_reset_password(args) -> int:
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.username == args.username))
        if user is None:
            raise SystemExit("User not found")
        password = _read_password(args)
        try:
            validate_password_strength(password)
        except WeakPasswordError as exc:
            raise SystemExit(f"Refusing weak password: {exc}")
        user.password_hash = hash_password(password)
        user.failed_logins = 0
        user.locked_until = None
        user.password_changed_at = utcnow()
        db.add(AuditLog(username="cli", action="cli.password_reset", target=args.username))
        db.commit()
        print(f"Password updated for '{args.username}'. Existing sessions remain valid until they expire.")
    finally:
        db.close()
    return 0


def cmd_list_users(_args) -> int:
    db = SessionLocal()
    try:
        users = list(db.scalars(select(User).order_by(User.username)))
        print(f"{'USERNAME':20} {'ROLE':10} {'ACTIVE':7} {'MFA':4} EMAIL")
        for user in users:
            print(f"{user.username:20} {user.role:10} {str(user.is_active):7} {str(user.totp_enabled):4} {user.email}")
    finally:
        db.close()
    return 0


def cmd_create_token(args) -> int:
    scopes = [scope.strip() for scope in args.scopes.split(",") if scope.strip()]
    if not set(scopes) <= {"read", "write"} or not scopes:
        raise SystemExit("Scopes must be a comma-separated subset of: read,write")
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.username == args.username))
        if user is None:
            raise SystemExit("User not found")
        raw, digest, prefix = generate_api_token()
        token = ApiToken(
            user_id=user.id,
            name=args.name,
            prefix=prefix,
            token_hash=digest,
            scopes=json.dumps(scopes),
            expires_at=utcnow() + timedelta(days=args.days) if args.days else None,
        )
        db.add(token)
        db.add(AuditLog(username="cli", action="cli.token_created", target=args.name, detail=f"user={args.username}"))
        db.commit()
        print(raw)
        print("Copy this token now; only its hash is stored.", file=sys.stderr)
    finally:
        db.close()
    return 0


def cmd_upgrade(_args) -> int:
    from alembic import command
    from sqlalchemy import inspect

    from .db import alembic_config, engine
    from . import models  # noqa: F401  (registers metadata for fresh installs)

    cfg = alembic_config()
    tables = set(inspect(engine).get_table_names())
    if tables and "alembic_version" not in tables:
        # Databases created by earlier releases (or `init-db`) already match the
        # initial schema; adopt the migration baseline instead of recreating it.
        command.stamp(cfg, "head")
        print("Stamped existing database at the current migration baseline")
    elif not tables:
        print("Empty database; applying migrations from scratch")
    command.upgrade(cfg, "head")
    print("Migrations applied (head)")
    return 0


def cmd_health(_args) -> int:
    from sqlalchemy import text

    from .db import engine

    problems = []
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:  # pragma: no cover
        db_ok = False
        problems.append(f"database: {exc}")
    db = SessionLocal()
    try:
        users = int(db.scalar(select(func.count(User.id))) or 0)
        sites = int(db.scalar(select(func.count(Website.id))) or 0)
    finally:
        db.close()
    if users == 0:
        problems.append("no administrator account exists")
    if not settings.data_path.exists():
        problems.append("data directory missing")
    report = {
        "version": __version__,
        "database_ok": db_ok,
        "users": users,
        "websites": sites,
        "data_dir": str(settings.data_path),
        "status": "healthy" if not problems else "degraded",
        "problems": problems,
    }
    print(json.dumps(report, indent=2))
    return 0 if db_ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vpspanel", description="VPS Panel administration CLI")
    parser.add_argument("--version", action="version", version=f"VPS Panel {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init-db", help="Create database tables")
    init.set_defaults(func=cmd_init_db)

    admin = sub.add_parser("create-admin", help="Create an administrator account")
    admin.add_argument("--username", required=True)
    admin.add_argument("--email", required=True)
    admin.add_argument("--password")
    admin.add_argument("--generate", action="store_true")
    admin.add_argument("--role", default="admin", choices=["admin", "operator", "user", "viewer"])
    admin.set_defaults(func=cmd_create_admin)

    reset = sub.add_parser("reset-password", help="Reset a user's password")
    reset.add_argument("--username", required=True)
    reset.add_argument("--password")
    reset.add_argument("--generate", action="store_true")
    reset.set_defaults(func=cmd_reset_password)

    users = sub.add_parser("list-users", help="List panel accounts")
    users.set_defaults(func=cmd_list_users)

    token = sub.add_parser("create-token", help="Issue an API token")
    token.add_argument("--username", required=True)
    token.add_argument("--name", default="cli-token")
    token.add_argument("--scopes", default="read")
    token.add_argument("--days", type=int, default=90)
    token.set_defaults(func=cmd_create_token)

    upgrade = sub.add_parser("upgrade", help="Apply database migrations")
    upgrade.set_defaults(func=cmd_upgrade)

    health = sub.add_parser("health", help="Print a health report")
    health.set_defaults(func=cmd_health)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
