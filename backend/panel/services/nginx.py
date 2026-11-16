"""Nginx configuration rendering.

The panel always renders a configuration file into its data directory.  Applying
it to the system Nginx is a separate privileged operation, so an operator can
review the generated configuration before it becomes live.
"""

from __future__ import annotations

import re

from ..config import settings
from ..models import Website

_DOMAIN_RE = re.compile(r"^[a-z0-9.-]+$")
_EXTRA_FORBIDDEN = re.compile(r"(include|load_module)\s+[^;\n]*", re.IGNORECASE)


def site_domains(website: Website) -> list[str]:
    names = {website.primary_domain.lower()}
    for domain in website.domains:
        names.add(domain.name.lower())
    return sorted(names)


def server_names(website: Website) -> list[str]:
    names: set[str] = set()
    redirects = {domain.name.lower(): domain.redirect_www for domain in website.domains}
    for name in site_domains(website):
        if not _DOMAIN_RE.match(name):
            continue
        names.add(name)
        if redirects.get(name, True) and not name.startswith("www.") and name.count(".") >= 1:
            names.add(f"www.{name}")
    return sorted(names)


def _php_socket(website: Website) -> str:
    version = (website.php_version or "8.3").replace("php", "")
    return f"unix:/run/php/php{version}-fpm-{website.slug}.sock"


def render_php_pool(website: Website) -> str:
    version = (website.php_version or "8.3").replace("php", "")
    user = website.system_user or f"vp_{website.slug.replace('-', '_')}"[:32]
    root = website.document_root.replace("\n", "")
    return f"""; Managed by {settings.app_name}
[{website.slug}]
user = {user}
group = {user}
listen = /run/php/php{version}-fpm-{website.slug}.sock
listen.owner = www-data
listen.group = www-data
listen.mode = 0660
pm = ondemand
pm.max_children = 10
pm.process_idle_timeout = 10s
pm.max_requests = 500
chdir = {root}
php_admin_value[open_basedir] = {root}:/tmp
php_admin_value[upload_max_filesize] = 256M
php_admin_value[post_max_size] = 256M
php_admin_value[expose_php] = Off
"""


def render(website: Website) -> str:
    names = " ".join(server_names(website)) or website.primary_domain
    root = website.document_root.replace('"', "")
    log_dir = settings.logs_dir.as_posix()
    force_https = website.ssl_enabled and any(
        domain.force_https for domain in website.domains
    ) if website.domains else website.ssl_enabled
    suspended = website.status != "active"
    lines: list[str] = [
        f"# Managed by {settings.app_name} - do not edit by hand (site: {website.slug})",
        "server {",
        "    listen 80;",
        "    listen [::]:80;",
        f"    server_name {names};",
        f"    access_log {log_dir}/site-{website.slug}.access.log;",
        f"    error_log {log_dir}/site-{website.slug}.error.log;",
        "",
    ]
    if force_https:
        lines += [
            "    location ^~ /.well-known/acme-challenge/ {",
            f"        root {root};",
            "        default_type text/plain;",
            "    }",
            "    location / {",
            "        return 301 https://$host$request_uri;",
            "    }",
            "}",
            "",
            "server {",
            "    listen 443 ssl;",
            "    listen [::]:443 ssl;",
            "    http2 on;",
            f"    server_name {names};",
            f"    root {root};",
        ]
        cert_dir = settings.ssl_dir / website.slug
        lines += [
            f"    ssl_certificate {cert_dir.as_posix()}/fullchain.pem;",
            f"    ssl_certificate_key {cert_dir.as_posix()}/privkey.pem;",
            "    ssl_protocols TLSv1.2 TLSv1.3;",
            "    ssl_prefer_server_ciphers off;",
            "    ssl_session_cache shared:SSL:10m;",
            "    ssl_session_timeout 1d;",
        ]
    else:
        lines += [f"    root {root};"]

    lines += [
        f"    access_log {log_dir}/site-{website.slug}.access.log;",
        f"    error_log {log_dir}/site-{website.slug}.error.log;",
        "    index index.html index.htm index.php;",
        "    client_max_body_size 512m;",
        "    add_header X-Content-Type-Options nosniff always;",
        "    add_header X-Frame-Options SAMEORIGIN always;",
        "    add_header Referrer-Policy strict-origin-when-cross-origin always;",
    ]
    if website.status == "suspended":
        lines += [
            "    location / {",
            "        default_type text/html;",
            "        return 503 \"<h1>Website suspended</h1>\";",
            "    }",
        ]
    elif website.runtime == "php":
        lines += [
            "    location / {",
            "        try_files $uri $uri/ /index.php?$query_string;",
            "    }",
            "    location ~ \\.php$ {",
            "        try_files $uri =404;",
            "        include snippets/fastcgi-php.conf;",
            f"        fastcgi_pass {_php_socket(website)};",
            "        fastcgi_read_timeout 300;",
            "    }",
            "    location ~ /\\.(?!well-known).* { deny all; }",
        ]
    elif website.runtime in {"node", "python"}:
        port = website.app_port or 3000
        lines += [
            "    location / {",
            f"        proxy_pass http://127.0.0.1:{port};",
            "        proxy_http_version 1.1;",
            "        proxy_set_header Host $host;",
            "        proxy_set_header X-Real-IP $remote_addr;",
            "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;",
            "        proxy_set_header X-Forwarded-Proto $scheme;",
            "        proxy_set_header Upgrade $http_upgrade;",
            "        proxy_set_header Connection \"upgrade\";",
            "    }",
        ]
    else:
        lines += [
            "    location / {",
            "        try_files $uri $uri/ =404;",
            "    }",
        ]

    extra = (website.nginx_extra or "").strip()
    if extra:
        # Custom directives are inserted verbatim inside the server block.  We
        # reject module loading and includes so a site config cannot pull in
        # arbitrary host files or native modules.
        extra = _EXTRA_FORBIDDEN.sub("# rejected: include/load_module not allowed", extra)
        lines += ["    # --- custom directives ---", extra]

    lines += ["}", ""]
    if website.status == "active" and website.ssl_enabled:
        pass
    return "\n".join(lines) + "\n"


def render_disabled_placeholder(website: Website) -> str:
    return (
        f"# Managed by {settings.app_name}\n"
        f"# Site {website.slug} is suspended and has no active server block.\n"
    )
