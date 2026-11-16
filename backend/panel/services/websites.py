"""Website lifecycle: filesystem layout, system user, Nginx config, state."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import privileged
from ..config import settings
from ..models import Domain, User, Website, utcnow
from . import nginx

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}$")
DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$"
)
RUNTIMES = {"static", "php", "node", "python"}
PHP_VERSIONS = {"8.1", "8.2", "8.3", "8.4"}


class WebsiteError(ValueError):
    pass


def normalize_domain(value: str) -> str:
    domain = (value or "").strip().lower().rstrip(".")
    domain = re.sub(r"^https?://", "", domain)
    domain = domain.split("/")[0]
    if not DOMAIN_RE.match(domain):
        raise WebsiteError("Enter a valid domain name such as example.com")
    return domain


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)[:40].strip("-")
    if len(slug) < 2:
        raise WebsiteError("Site name must contain at least two letters or digits")
    return slug


class WebsiteService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def _unique_slug(self, base: str) -> str:
        slug = base
        index = 2
        while self.db.scalar(select(Website).where(Website.slug == slug)) or (settings.sites_dir / slug).exists():
            slug = f"{base[:36]}-{index}"
            index += 1
        return slug

    def site_root(self, website: Website) -> Path:
        return Path(website.document_root).resolve()

    def _ensure_unique_domain(self, domain: str, ignore_website_id: int | None = None) -> None:
        query = select(Domain).where(Domain.name == domain)
        existing = self.db.scalar(query)
        if existing and existing.website_id != ignore_website_id:
            raise WebsiteError(f"{domain} is already assigned to another website")
        primary = self.db.scalar(select(Website).where(Website.primary_domain == domain))
        if primary and primary.id != ignore_website_id:
            raise WebsiteError(f"{domain} is already the primary domain of another website")

    def create(
        self,
        *,
        name: str,
        domain: str,
        runtime: str = "static",
        php_version: str | None = None,
        app_port: int | None = None,
        owner_id: int | None = None,
        nginx_extra: str = "",
        env_vars: dict[str, str] | None = None,
    ) -> Website:
        primary_domain = normalize_domain(domain)
        if runtime not in RUNTIMES:
            raise WebsiteError("Unsupported runtime")
        if runtime == "php" and (php_version or "8.3") not in PHP_VERSIONS:
            raise WebsiteError("Unsupported PHP version")
        if runtime in {"node", "python"}:
            app_port = app_port or 3000
            if not (1024 <= app_port <= 65535):
                raise WebsiteError("Application port must be between 1024 and 65535")
        self._ensure_unique_domain(primary_domain)
        slug = self._unique_slug(slugify(name))
        root = settings.sites_dir / slug
        root.mkdir(parents=True, exist_ok=False)
        (root / "public").mkdir(exist_ok=True)

        # Static sites are served from the site root; app frameworks use public/.
        document_root = root if runtime == "static" else root / "public"
        system_user = f"vp_{slug.replace('-', '_')}"[:32]
        warnings: list[str] = []
        try:
            privileged.create_system_user(system_user, root)
        except privileged.PrivilegedError as exc:
            warnings.append(f"System user was not created: {exc}")

        website = Website(
            name=name.strip()[:100] or slug,
            slug=slug,
            primary_domain=primary_domain,
            document_root=str(document_root.resolve()),
            owner_id=owner_id,
            runtime=runtime,
            php_version=php_version or ("8.3" if runtime == "php" else None),
            app_port=app_port if runtime in {"node", "python"} else None,
            system_user=system_user,
            env_vars=json.dumps(env_vars or {}),
            nginx_extra=nginx_extra[:20_000],
        )
        self.db.add(website)
        self.db.flush()
        self.db.add(Domain(website_id=website.id, name=primary_domain, kind="primary"))
        self._write_env(website)
        self.db.commit()
        self.stage_config(website)
        if website.runtime == "php":
            self.apply_php_pool(website, warnings=warnings)
        self.apply(website, raise_on_error=False, warnings=warnings)
        return website

    def _write_env(self, website: Website) -> None:
        env = website.env_dict()
        target = settings.sites_dir.resolve() / website.slug / ".env.panel"
        if not target.parent.is_relative_to(settings.sites_dir.resolve()):
            return
        content = "# Managed by VPS Panel\n" + "".join(f"{k}={v}\n" for k, v in env.items())
        target.write_text(content, encoding="utf-8")
        try:
            target.chmod(0o640)
        except OSError:  # pragma: no cover
            pass

    def stage_config(self, website: Website) -> Path:
        path = settings.nginx_dir / f"vpspanel-{website.slug}.conf"
        path.write_text(nginx.render(website), encoding="utf-8")
        if website.runtime == "php":
            pool_dir = settings.data_path / "php-fpm"
            pool_dir.mkdir(parents=True, exist_ok=True)
            (pool_dir / f"vpspanel-{website.slug}.conf").write_text(
                nginx.render_php_pool(website), encoding="utf-8"
            )
        return path

    def apply_php_pool(self, website: Website, *, warnings: list[str] | None = None) -> dict:
        if website.runtime != "php":
            return {"applied": False, "reason": "Not a PHP website"}
        try:
            return privileged.apply_php_pool(
                website.php_version or "8.3", website.slug, nginx.render_php_pool(website)
            )
        except privileged.PrivilegedError as exc:
            if warnings is not None:
                warnings.append(f"PHP pool staged but not applied: {exc}")
                return {"applied": False, "reason": str(exc)}
            raise

    def apply(self, website: Website, *, raise_on_error: bool = True, warnings: list[str] | None = None) -> dict:
        self.stage_config(website)
        try:
            result = privileged.apply_nginx_site(website.slug, nginx.render(website))
            return result
        except privileged.PrivilegedError as exc:
            if warnings is not None:
                warnings.append(f"Configuration staged but not applied: {exc}")
                return {"applied": False, "reason": str(exc)}
            if raise_on_error:
                raise
            return {"applied": False, "reason": str(exc)}

    def update(self, website: Website, **changes) -> Website:
        if "runtime" in changes and changes["runtime"] not in RUNTIMES:
            raise WebsiteError("Unsupported runtime")
        for field in ("name", "runtime", "php_version", "app_port", "nginx_extra"):
            if field in changes and changes[field] is not None:
                setattr(website, field, changes[field])
        if "env_vars" in changes and changes["env_vars"] is not None:
            website.env_vars = json.dumps({str(k): str(v) for k, v in changes["env_vars"].items()})
            self._write_env(website)
        if "document_root" in changes and changes["document_root"]:
            new_root = (settings.sites_dir / website.slug / changes["document_root"]).resolve()
            if not new_root.is_relative_to((settings.sites_dir / website.slug).resolve()):
                raise WebsiteError("Document root must stay inside the website directory")
            if not new_root.exists():
                raise WebsiteError("Document root does not exist")
            website.document_root = str(new_root)
        self.db.commit()
        self.stage_config(website)
        return website

    def set_status(self, website: Website, status: str) -> Website:
        if status not in {"active", "suspended"}:
            raise WebsiteError("Invalid website status")
        website.status = status
        self.db.commit()
        self.stage_config(website)
        return website

    def add_domain(self, website: Website, name: str, *, kind: str = "alias") -> Domain:
        domain_name = normalize_domain(name)
        if domain_name == website.primary_domain:
            raise WebsiteError("This is already the primary domain")
        self._ensure_unique_domain(domain_name, ignore_website_id=website.id)
        domain = Domain(website_id=website.id, name=domain_name, kind=kind if kind in {"alias", "subdomain"} else "alias")
        self.db.add(domain)
        self.db.commit()
        self.db.refresh(website)
        self.stage_config(website)
        return domain

    def remove_domain(self, website: Website, domain: Domain) -> None:
        if domain.kind == "primary":
            raise WebsiteError("Change the primary domain instead of deleting it")
        self.db.delete(domain)
        self.db.commit()
        self.db.refresh(website)
        self.stage_config(website)

    def delete(self, website: Website, *, remove_files: bool = True, remove_system_user: bool = True) -> None:
        root = self.site_root(website)
        sites_root = settings.sites_dir.resolve()
        if not root.is_relative_to(sites_root):
            raise WebsiteError("Refusing to delete a directory outside the panel sites directory")
        try:
            privileged.remove_nginx_site(website.slug)
        except privileged.PrivilegedError:
            # Staged config removal still happens below.
            pass
        staged = settings.nginx_dir / f"vpspanel-{website.slug}.conf"
        if staged.exists():
            staged.unlink()
        self.db.delete(website)
        self.db.commit()
        if remove_files and root.exists():
            shutil.rmtree(root)
        if remove_system_user and website.system_user:
            try:
                privileged.delete_system_user(website.system_user)
            except privileged.PrivilegedError:
                pass

    def log_tail(self, website: Website, kind: str = "error", lines: int = 200) -> list[str]:
        if kind not in {"access", "error"}:
            raise WebsiteError("Invalid log type")
        path = settings.logs_dir / f"site-{website.slug}.{kind}.log"
        return tail_file(path, lines)

    def counts(self) -> int:
        return int(self.db.scalar(select(func.count(Website.id))) or 0)


def tail_file(path: Path, lines: int = 200, max_bytes: int = 512_000) -> list[str]:
    if not path.exists() or not path.is_file():
        return []
    size = path.stat().st_size
    with path.open("rb") as handle:
        if size > max_bytes:
            handle.seek(size - max_bytes)
        data = handle.read()
    text = data.decode("utf-8", errors="replace")
    return text.splitlines()[-max(1, min(lines, 2000)):]


def website_for_user(db: Session, website_id: int, user: User) -> Website | None:
    website = db.get(Website, website_id)
    if website is None:
        return None
    if user.role in {"admin", "operator"}:
        return website
    if website.owner_id == user.id:
        return website
    return None
