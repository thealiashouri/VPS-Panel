"""Panel-level database management on top of the engine adapters."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DatabaseInstance, Website
from ..security import decrypt_secret, encrypt_secret
from . import dbcore


class DatabaseServiceError(ValueError):
    pass


def list_databases(db: Session, website_id: int | None = None) -> list[DatabaseInstance]:
    query = select(DatabaseInstance).order_by(DatabaseInstance.created_at.desc())
    if website_id is not None:
        query = query.where(DatabaseInstance.website_id == website_id)
    return list(db.scalars(query))


def create_database(
    db: Session,
    *,
    name: str,
    engine: str,
    website_id: int | None = None,
    db_user: str | None = None,
) -> DatabaseInstance:
    name = dbcore.validate_identifier(name, "database")
    engine = (engine or "").lower()
    provider = dbcore.get_provider(engine)
    ok, detail = provider.available()
    if not ok:
        raise DatabaseServiceError(f"{engine} is unavailable: {detail}")
    user = dbcore.validate_identifier(db_user or f"{name}_user"[:32], "user")
    if db.scalar(select(DatabaseInstance).where(DatabaseInstance.engine == engine, DatabaseInstance.name == name)):
        raise DatabaseServiceError(f"A {engine} database named '{name}' already exists")
    if db.scalar(select(DatabaseInstance).where(DatabaseInstance.engine == "mysql", DatabaseInstance.db_user == user)):
        raise DatabaseServiceError("That database user already exists")
    password = dbcore.generate_password()
    provider.create(name, user, password)
    record = DatabaseInstance(
        name=name,
        engine=engine,
        db_user=user,
        password_enc=encrypt_secret(password),
        website_id=website_id,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def delete_database(db: Session, record: DatabaseInstance) -> None:
    provider = dbcore.get_provider(record.engine)
    provider.drop(record.name, record.db_user)
    db.delete(record)
    db.commit()


def reset_password(db: Session, record: DatabaseInstance) -> str:
    password = dbcore.generate_password()
    dbcore.get_provider(record.engine).set_password(record.name, record.db_user, password)
    record.password_enc = encrypt_secret(password)
    db.commit()
    return password


def reveal_password(record: DatabaseInstance) -> str:
    return decrypt_secret(record.password_enc)


def export_database(record: DatabaseInstance, destination: Path) -> Path:
    dbcore.get_provider(record.engine).dump(record.name, destination)
    return destination


def import_database(record: DatabaseInstance, source: Path) -> None:
    dbcore.get_provider(record.engine).restore(record.name, source)


def databases_for_site(db: Session, website: Website) -> list[DatabaseInstance]:
    return list(db.scalars(select(DatabaseInstance).where(DatabaseInstance.website_id == website.id)))
