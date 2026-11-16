"""One-click application installers.

All downloads are verified against the publisher-published checksum before any
file is extracted.  Nothing is executed as root, and third-party package
managers (Composer/npm) require an explicit ``allow_third_party`` consent flag
because they install code that the panel cannot verify itself.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tarfile
import tempfile
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Website
from . import dbcore
from .databases import DatabaseServiceError, create_database, reveal_password
from .websites import WebsiteService

WORDPRESS_VERSION_API = "https://api.wordpress.org/core/version-check/1.7/"
WORDPRESS_PACKAGE = "https://wordpress.org/wordpress-{version}.tar.gz"
USER_AGENT = "VPSPanel/1.0 (+https://github.com/)"
MAX_DOWNLOAD = 150 * 1024 * 1024


class AppError(ValueError):
    pass


def app_catalog() -> list[dict]:
    composer = shutil.which("composer")
    php = shutil.which("php")
    mysql_ok, mysql_detail = dbcore.get_provider("mysql").available()
    return [
        {"id": "static", "name": "Static website", "description": "HTML/CSS landing page scaffold.", "available": True},
        {"id": "wordpress", "name": "WordPress", "description": "Latest verified WordPress release with generated database and secrets.",
         "available": bool(php and mysql_ok), "requires": "PHP and MySQL/MariaDB",
         "reason": None if (php and mysql_ok) else f"Requires PHP and MySQL ({mysql_detail})"},
        {"id": "laravel", "name": "Laravel", "description": "Composer-managed Laravel application scaffold.",
         "available": bool(composer and php and mysql_ok), "requires": "PHP, Composer and MySQL",
         "reason": None if (composer and php and mysql_ok) else "Requires PHP, Composer and MySQL"},
        {"id": "node", "name": "Node.js application", "description": "Dependency-free Node HTTP app bound to a local port.",
         "available": True},
        {"id": "python", "name": "Python application", "description": "Standard-library Python HTTP app bound to a local port.",
         "available": True},
    ]


def install(db: Session, website: Website, app: str, *, allow_third_party: bool = False) -> dict:
    app = (app or "").lower()
    if app == "static":
        return install_static(website)
    if app == "node":
        return install_node(website)
    if app == "python":
        return install_python(website)
    if app == "wordpress":
        return install_wordpress(db, website)
    if app == "laravel":
        if not allow_third_party:
            raise AppError(
                "Laravel installation downloads third-party Composer packages. "
                "Confirm explicitly that you want the panel to run Composer."
            )
        return install_laravel(db, website)
    raise AppError("Unknown application")


# --------------------------------------------------------------------- static


def _ensure_empty(root: Path) -> None:
    if not root.exists():
        root.mkdir(parents=True, exist_ok=True)
    for entry in root.iterdir():
        if entry.name in {".well-known", ".env.panel"}:
            continue
        if entry.name == "public" and entry.is_dir() and not any(entry.iterdir()):
            continue
        raise AppError("The document root is not empty; remove existing files before installing")


def install_static(website: Website) -> dict:
    root = Path(website.document_root)
    _ensure_empty(root)
    index = root / "index.html"
    index.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{website.primary_domain}</title>
  <style>
    body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
      font-family: system-ui, sans-serif; background: #0b1220; color: #e6edf7; }}
    main {{ text-align: center; padding: 2rem; }}
    h1 {{ font-size: clamp(1.6rem, 4vw, 2.6rem); margin: 0 0 .75rem; }}
    p {{ color: #9fb0c9; margin: 0; }}
  </style>
</head>
<body>
  <main>
    <h1>{website.primary_domain}</h1>
    <p>This site was created with VPS Panel. Replace public/index.html to publish your content.</p>
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )
    return {"app": "static", "path": "index.html", "message": "Static site scaffold created", "url": f"https://{website.primary_domain}"}


# ----------------------------------------------------------------- node/python


def install_node(website: Website) -> dict:
    if website.runtime != "node":
        raise AppError("Set the website runtime to Node.js before installing a Node application")
    root = Path(website.document_root).parent
    port = website.app_port or 3000
    _ensure_empty(root)
    (root / "public").mkdir(exist_ok=True)
    (root / "package.json").write_text(
        json.dumps({"name": website.slug, "version": "1.0.0", "private": True,
                    "description": f"{website.primary_domain} Node application",
                    "scripts": {"start": "node server.js"}}, indent=2) + "\n",
        encoding="utf-8",
    )
    (root / "server.js").write_text(
        f"""// Generated by VPS Panel. Runs with the Node.js runtime, no dependencies.
const http = require('http');
const fs = require('fs');
const path = require('path');
const PORT = Number(process.env.PORT || {port});

http.createServer((req, res) => {{
  const file = path.join(__dirname, 'public', 'index.html');
  fs.readFile(file, (err, data) => {{
    res.writeHead(err ? 500 : 200, {{ 'Content-Type': 'text/html; charset=utf-8' }});
    res.end(err ? 'Application is running. Add public/index.html.' : data);
  }});
}}).listen(PORT, '127.0.0.1', () => console.log(`listening on ${{PORT}}`));
""",
        encoding="utf-8",
    )
    (root / "public" / "index.html").write_text(
        "<!doctype html><title>Node app</title><h1>Node.js application is ready</h1>\n", encoding="utf-8"
    )
    (root / "README.md").write_text(
        f"# {website.primary_domain}\n\nStart with `node server.js` (or a systemd unit). "
        f"The site is reverse-proxied to 127.0.0.1:{port}.\n", encoding="utf-8"
    )
    return {"app": "node", "path": str(root), "port": port,
            "message": "Node application scaffold created. Start it with `node server.js` as the site user."}


def install_python(website: Website) -> dict:
    if website.runtime != "python":
        raise AppError("Set the website runtime to Python before installing a Python application")
    root = Path(website.document_root).parent
    port = website.app_port or 8000
    _ensure_empty(root)
    (root / "app.py").write_text(
        f"""#!/usr/bin/env python3
# Generated by VPS Panel. Standard library only.
import http.server
import os

PORT = int(os.environ.get("PORT", {port}))

class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"<h1>Python application is ready</h1>")

if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
""",
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        f"# {website.primary_domain}\n\nRun `python3 app.py` as the site user. "
        f"Nginx proxies to 127.0.0.1:{port}.\n", encoding="utf-8"
    )
    return {"app": "python", "path": str(root), "port": port,
            "message": "Python application scaffold created. Start it with `python3 app.py` as the site user."}


# ------------------------------------------------------------------- wordpress


def _http_get(url: str) -> httpx.Response:
    with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        return client.get(url)


def latest_wordpress_version() -> str:
    try:
        response = _http_get(WORDPRESS_VERSION_API)
        response.raise_for_status()
        data = response.json()
        version = data["offers"][0]["current"]
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise AppError(f"Could not determine the latest WordPress release: {exc}") from exc
    if not re.match(r"^\d+\.\d+(\.\d+)?$", version):
        raise AppError("WordPress returned an unexpected version string")
    return version


def download_verified(url: str, checksum: str, destination: Path) -> None:
    digest = hashlib.sha256()
    size = 0
    expected = checksum.strip().lower()
    with httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        with client.stream("GET", url) as response:
            response.raise_for_status()
            with destination.open("wb") as handle:
                for chunk in response.iter_bytes(256 * 1024):
                    size += len(chunk)
                    if size > MAX_DOWNLOAD:
                        raise AppError("Download exceeds the 150 MB package limit")
                    digest.update(chunk)
                    handle.write(chunk)
    actual = digest.hexdigest()
    if len(expected) == 40:
        # WordPress publishes SHA-1 for its packages; accept it as the publisher checksum.
        actual = hashlib.sha1(destination.read_bytes()).hexdigest()
    if actual != expected:
        destination.unlink(missing_ok=True)
        raise AppError("Download checksum verification failed; the package was discarded")


def _extract_package(package: Path, target: Path) -> None:
    with tarfile.open(package) as tar:
        for member in tar.getmembers():
            name = member.name
            if name.startswith("/") or ".." in name.split("/") or member.issym() or member.islnk():
                raise AppError("Package contains unsafe archive members")
        tar.extractall(target, filter="data")


def wordpress_config(website: Website, db_name: str, db_user: str, db_password: str) -> str:
    import secrets

    def salt() -> str:
        alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()-_[]{}<>~`+=,.;:/?|"
        return "".join(secrets.choice(alphabet) for _ in range(64))

    keys = ["AUTH_KEY", "SECURE_AUTH_KEY", "LOGGED_IN_KEY", "NONCE_KEY",
            "AUTH_SALT", "SECURE_AUTH_SALT", "LOGGED_IN_SALT", "NONCE_SALT"]
    salts = "\n".join(f"define( '{key}', '{salt()}' );" for key in keys)
    return f"""<?php
// Generated by VPS Panel - keep this file private.
define( 'DB_NAME', '{db_name}' );
define( 'DB_USER', '{db_user}' );
define( 'DB_PASSWORD', '{db_password}' );
define( 'DB_HOST', 'localhost' );
define( 'DB_CHARSET', 'utf8mb4' );
define( 'DB_COLLATE', '' );

{salts}

$table_prefix = 'wp_{secrets.token_hex(3)}';

define( 'WP_DEBUG', false );
define( 'DISALLOW_FILE_EDIT', true );
define( 'FORCE_SSL_ADMIN', true );

if ( ! defined( 'ABSPATH' ) ) {{
    define( 'ABSPATH', __DIR__ . '/' );
}}
require_once ABSPATH . 'wp-settings.php';
"""


def install_wordpress(db: Session, website: Website) -> dict:
    if website.runtime != "php":
        raise AppError("WordPress requires the website runtime to be PHP")
    mysql_ok, detail = dbcore.get_provider("mysql").available()
    if not mysql_ok:
        raise AppError(f"WordPress requires MySQL/MariaDB: {detail}")
    version = latest_wordpress_version()
    package_url = WORDPRESS_PACKAGE.format(version=version)
    checksum_response = _http_get(package_url + ".sha1")
    if checksum_response.status_code != 200:
        raise AppError("Could not fetch the WordPress package checksum")
    checksum = checksum_response.text.strip()

    workdir = Path(tempfile.mkdtemp(prefix="wordpress-", dir=settings.staging_dir))
    try:
        package = workdir / "wordpress.tar.gz"
        download_verified(package_url, checksum, package)
        extracted = workdir / "extracted"
        extracted.mkdir()
        _extract_package(package, extracted)
        source = extracted / "wordpress"
        if not (source / "wp-load.php").exists():
            raise AppError("Verified package did not contain a WordPress installation")
        root = Path(website.document_root)
        _ensure_empty(root)
        for entry in source.iterdir():
            target = root / entry.name
            if entry.is_dir():
                shutil.copytree(entry, target)
            else:
                shutil.copy2(entry, target)

        db_name = dbcore.validate_identifier(f"wp_{website.slug.replace('-', '_')}"[:40])
        record = create_database(db, name=db_name, engine="mysql", website_id=website.id)
        password = reveal_password(record)
        config = wordpress_config(website, record.name, record.db_user, password)
        (root / "wp-config.php").write_text(config, encoding="utf-8")
        (root / "wp-config.php").chmod(0o600)
        for current, dirs, files in __import__("os").walk(root):
            __import__("os").chmod(current, 0o755)
            for name in files:
                __import__("os").chmod(Path(current) / name, 0o644)
        (root / "wp-config.php").chmod(0o600)
        return {
            "app": "wordpress",
            "version": version,
            "database": record.name,
            "database_user": record.db_user,
            "database_password": password,
            "message": "WordPress files and wp-config.php installed. Finish the setup wizard at /wp-admin/install.php.",
            "setup_url": f"https://{website.primary_domain}/wp-admin/install.php",
            "verified_checksum": checksum,
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# --------------------------------------------------------------------- laravel


def install_laravel(db: Session, website: Website) -> dict:
    if website.runtime != "php":
        raise AppError("Laravel requires the website runtime to be PHP")
    if not shutil.which("composer"):
        raise AppError("Composer is not installed on this server")
    mysql_ok, detail = dbcore.get_provider("mysql").available()
    if not mysql_ok:
        raise AppError(f"Laravel requires MySQL/MariaDB: {detail}")
    root = Path(website.document_root).parent
    _ensure_empty(root)
    db_name = dbcore.validate_identifier(f"lv_{website.slug.replace('-', '_')}"[:40])
    record = create_database(db, name=db_name, engine="mysql", website_id=website.id)
    password = reveal_password(record)
    import subprocess

    workdir = Path(tempfile.mkdtemp(prefix="laravel-", dir=settings.staging_dir))
    try:
        result = subprocess.run(
            ["composer", "create-project", "--no-interaction", "--prefer-dist", "laravel/laravel", str(workdir / "app")],
            capture_output=True, text=True, timeout=900, shell=False, check=False,
        )
        if result.returncode != 0:
            raise AppError(f"Composer failed: {result.stderr[-2000:]}")
        for entry in (workdir / "app").iterdir():
            target = root / entry.name
            if entry.is_dir():
                shutil.copytree(entry, target)
            else:
                shutil.copy2(entry, target)
        env_example = root / ".env.example"
        if env_example.exists():
            content = env_example.read_text(encoding="utf-8")
            content = re.sub(r"^DB_DATABASE=.*$", f"DB_DATABASE={record.name}", content, flags=re.M)
            content = re.sub(r"^DB_USERNAME=.*$", f"DB_USERNAME={record.db_user}", content, flags=re.M)
            content = re.sub(r"^DB_PASSWORD=.*$", f"DB_PASSWORD={password}", content, flags=re.M)
            (root / ".env").write_text(content, encoding="utf-8")
            (root / ".env").chmod(0o600)
        keygen = subprocess.run(
            ["php", "artisan", "key:generate", "--force"],
            cwd=root, capture_output=True, text=True, timeout=120, shell=False, check=False,
        )
        return {
            "app": "laravel",
            "database": record.name,
            "database_user": record.db_user,
            "database_password": password,
            "message": "Laravel installed. Run migrations as the site user (php artisan migrate).",
            "key_generated": keygen.returncode == 0,
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
