# Architecture

This document is the design reference for VPS Panel v1. It includes the system
architecture, repository layout, data model, module dependencies, threat model,
supported platforms, phased delivery status and the deliberately limited MVP
scope.

## 1. System architecture

```
                         ┌──────────────────────────────────────────────┐
                         │                Browser (SPA)                 │
                         │  React + TypeScript + Tailwind, no mock data │
                         └───────────────────────┬──────────────────────┘
                                                 │ HTTPS, HttpOnly cookie
                                                 │ + X-CSRF-Token
                         ┌───────────────────────▼──────────────────────┐
                         │  Nginx (TLS, HSTS, reverse proxy, 512 MB)    │
                         └───────────────────────┬──────────────────────┘
                                                 │ 127.0.0.1:8000
┌────────────────────────────────────────────────▼───────────────────────┐
│ FastAPI (single worker)                                                │
│   middleware: security headers, CSRF/scope enforcement, rate limits   │
│   deps: session/API-token auth, RBAC, ownership checks                │
│   routers: auth, users, tokens, dashboard, websites, files, databases,│
│            ssl, backups, apps, monitoring, security, logs, settings   │
│                                                                        │
│   services: websites/nginx, dns, files, dbcore/databases, ssl,        │
│             backups/crypto_stream/storage, apps, monitoring,          │
│             scheduler                                                    │
│                                                                        │
│   privileged.py: named, validated system operations (no shell)        │
│   SQLAlchemy 2.0 ──> SQLite (default) / PostgreSQL                    │
└───────────┬───────────────────────┬───────────────────────┬───────────┘
            │                       │                       │
      nginx -t / reload      systemctl / useradd       certbot, mysqldump,
      PHP-FPM pools          cron.d, journalctl        pg_dump, wordpress.org
```

Design decisions:

- **Single worker.** Metrics history and the scheduler are in-process. Multiple
  workers would duplicate backups and split charts. Horizontal scaling is not a
  goal for a single-server panel.
- **Root service, loopback only.** System administration needs root. The backend
  never binds publicly; Nginx terminates TLS. This mirrors aaPanel/CloudPanel and
  is documented as a hardening requirement.
- **Staged configuration.** Website/domain changes always write a reviewable
  config under the data directory; applying to the system is explicit and
  validated with rollback.
- **SQLite first.** One server, one panel database. PostgreSQL is supported via
  `PANEL_DATABASE_URL` for larger deployments; hosting databases are separate.
- **No Celery.** A 60-second scheduler thread is enough for single-server
  backups and certificate checks; fewer moving parts means simpler recovery.

## 2. Repository tree

```
.
├── install.sh                 one-command verified installer
├── uninstall.sh               safe removal (data preserved unless --purge)
├── update.sh                  verified upgrade with rollback
├── backup-panel.sh            panel self-backup (data + secrets + config)
├── restore-panel.sh           panel restore with safety snapshot
├── health-check.sh            operational health report
├── backend
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── migrations/            Alembic env + initial migration
│   ├── panel
│   │   ├── main.py            app factory, middleware, SPA serving
│   │   ├── config.py          PANEL_* settings, data directories
│   │   ├── db.py              engine/session, schema init, Alembic config
│   │   ├── models.py          SQLAlchemy models
│   │   ├── schemas.py         request validation
│   │   ├── security.py        Argon2id, TOTP, tokens, encryption, limits
│   │   ├── deps.py            authentication, RBAC, CSRF
│   │   ├── audit.py           audit + system event helpers
│   │   ├── privileged.py      allowlisted system operations
│   │   ├── cli.py             admin/health/migration/token CLI
│   │   ├── services/
│   │   │   ├── websites.py    site lifecycle, system users, config staging
│   │   │   ├── nginx.py       server block + PHP-FPM pool rendering
│   │   │   ├── dns.py         resolution verification
│   │   │   ├── files.py       jailed file manager
│   │   │   ├── dbcore.py      MySQL/PostgreSQL/SQLite adapters
│   │   │   ├── databases.py   panel-level database service
│   │   │   ├── ssl.py         certbot + manual certificates
│   │   │   ├── crypto_stream.py  streaming AES-256-GCM
│   │   │   ├── storage.py     local/S3/SFTP backup targets
│   │   │   ├── backups.py     create/verify/restore/retention
│   │   │   ├── apps.py        WordPress/Laravel/static/Node/Python
│   │   │   ├── monitoring.py  psutil metrics, logs
│   │   │   └── scheduler.py   backup + certificate ticks
│   │   └── api/               routers + serializers
│   └── tests/                 pytest suite (API, security, backup, files…)
├── frontend
│   ├── src
│   │   ├── App.tsx            session bootstrap + routes
│   │   ├── components/        layout, UI primitives, charts, dialogs
│   │   ├── lib/               API client, formatting
│   │   └── pages/             14 module pages
│   ├── index.html
│   ├── vite.config.ts
│   └── tailwind.config.js
├── deploy
│   ├── nginx/vpspanel.conf.example
│   └── systemd/vpspanel.service
├── docs
│   ├── ARCHITECTURE.md
│   └── API.md
├── .github/workflows          CI + tagged release
├── README.md, INSTALLATION.md, UPGRADE.md, SECURITY.md,
├── BACKUP-RESTORE.md, TROUBLESHOOTING.md, CONTRIBUTING.md, CHANGELOG.md
└── LICENSE
```

## 3. Data model

SQLite/PostgreSQL via SQLAlchemy 2.0. All timestamps are naive UTC.

| Table | Key fields | Purpose |
| --- | --- | --- |
| `users` | username, email, password_hash (Argon2id), role, is_active, totp_secret (encrypted), failed_logins, locked_until | Panel accounts |
| `sessions` | token_hash, csrf_token, ip, user_agent, expires_at | Server-side sessions |
| `api_tokens` | token_hash, prefix, scopes, expires_at, revoked_at | Automation |
| `websites` | slug, primary_domain, document_root, runtime, php_version, app_port, status, system_user, env_vars, nginx_extra, ssl_enabled | Hosting sites |
| `domains` | website_id, name, kind, redirect_www, force_https, dns_status | Domain mappings |
| `databases` | name, engine, db_user, password_enc, website_id | Hosting databases |
| `certificates` | website_id, domains, provider, status, paths, expires_at | TLS inventory |
| `backups` | kind, target_id, status, path, sha256, size, remote, verified_at | Backup history |
| `audit_logs` | user, action, target, detail, ip, success | Administrative trail |
| `system_events` | level, source, message | Operational events |
| `cron_entries` | name, schedule, command, enabled, website_id | Cron management |
| `settings` | key, value | Schedule, retention, panel options, encrypted remote storage |

Relationships: user → websites (owner); website → domains, certificates,
databases (optional). Foreign keys cascade for domains/certificates; websites
keep databases with `SET NULL` on delete.

## 4. Module dependency map

```
api/auth ──────────────> security, models, audit
api/users ─────────────> security, deps
api/websites ──────────> services/websites ─> privileged, services/nginx
                                   │
api/domains ───────────> services/dns ─> monitoring.sampler (public IP)
api/files ─────────────> services/files (no system dependencies)
api/databases ─────────> services/databases ─> services/dbcore ─> privileged
api/ssl ───────────────> services/ssl ─> privileged, dns, nginx, websites
api/backups ───────────> services/backups ─> crypto_stream, storage,
                                             databases, websites
api/apps ──────────────> services/apps ─> databases, websites, httpx
api/monitoring ────────> services/monitoring, privileged
api/security ──────────> privileged
frontend ──────────────> REST API only (no privileged logic in the browser)
```

No service imports FastAPI routers. `privileged.py` is the only module allowed
to execute system binaries.

## 5. Request and security flow

1. Nginx terminates TLS and forwards to `127.0.0.1:8000`.
2. Security middleware adds CSP/HSTS/nosniff/frame/referrer headers and
   `Cache-Control: no-store` for API responses.
3. For mutations, the middleware authenticates the request and enforces CSRF
   (cookie sessions) or the `write` scope (API tokens), then clears the cached
   context so the endpoint's own DB session owns its writes.
4. Router dependencies enforce authentication, role rank and ownership.
5. Services validate all inputs and either perform local work or call a named
   privileged operation.
6. Every mutation writes an `audit_logs` row with actor, target, IP and result.

## 6. Threat model

Full detail is in [SECURITY.md](../SECURITY.md). Summary of trust boundaries:

| Boundary | Assumption | Control |
| --- | --- | --- |
| Browser → API | Untrusted input | Pydantic validation, server-side path/domain/identifier checks, React escaping |
| Panel → OS | Fully trusted process | Narrow allowlist, argv execution, backups, rollback |
| Site code → OS | Untrusted | Per-site system user, PHP-FPM pool, open_basedir, no root |
| Backup files → disk | Confidential | AES-256-GCM, key outside backup tree, 0600 |
| Remote storage | Semi-trusted | Optional, credentials encrypted, verification is local first |
| Third-party packages | Untrusted | Checksums for WordPress; explicit consent for Composer; no silent installs |

Residual risks and known limitations are listed explicitly in SECURITY.md.

## 7. Supported OS matrix

| OS | Installer | Tested in CI | Hosting stack |
| --- | --- | --- | --- |
| Debian 12/13 | apt path | Script syntax only* | Nginx, PHP-FPM, MariaDB, certbot |
| Ubuntu 22.04/24.04 | apt path | Script syntax only* | Same |
| Rocky/AlmaLinux 9 | dnf path | Script syntax only* | Nginx, PHP-FPM, MariaDB, certbot |
| Fedora 40+ | dnf path | Script syntax only* | Same |
| Windows/macOS | Development only | Backend tests run on Windows dev | Privileged features report unavailable |

\* The installer cannot provision a full VM inside GitHub Actions; CI validates
syntax and installer invariants. Production provisioning requires a real VPS.

Minimum: 1 vCPU, 1 GB RAM, 5 GB disk. Ports: 22, 80, 443.

## 8. Phased implementation status

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Architecture, repository, security model, OS matrix | Complete |
| 2 | Backend, database, auth, RBAC, audit | Complete and tested |
| 3 | Frontend dashboard and navigation | Complete; production build verified |
| 4 | Websites, domains, Nginx, PHP, SSL | Complete (wildcard/DNS-01 excluded) |
| 5 | File manager, database management | Complete, security tests included |
| 6 | Backup, remote storage, restore | Complete, encryption/verification tested |
| 7 | Security center, monitoring, app installer | Complete (email excluded) |
| 8 | Installer, updater, uninstaller, recovery | Implemented; syntax/invariants tested, not executed on a live VPS in this build environment |
| 9 | Testing, docs, CI/CD, release | Complete; release requires a GitHub repository and tag |

## 9. MVP scope

Included and testable:

- Login/setup, MFA, roles, API tokens, audit.
- Website lifecycle, staging config, backups, files, databases.
- Certificate import; Let's Encrypt path implemented and prerequisite-checked
  but requires a real Linux host + public DNS to exercise end-to-end.
- Backup creation, verification, restore, retention and encryption tests.
- Monitoring with real host metrics.

Excluded from v1 (documented, shown as unavailable):

- Email/MTA/Dovecot management.
- Authoritative DNS zones and DNS-01 wildcard certificates.
- Staging environments with database cloning.
- Reseller/multi-server orchestration.
- Container-based site isolation (system users + PHP-FPM pools are used).
- WebAuthn/hardware security keys.

## 10. Email module (planned)

Running mail requires PTR/RDNS, port 25 egress, SPF/DKIM/DMARC, abuse handling
and TLS. The module will ship only with explicit consent gates, DNS prerequisite
checks and reverse-DNS validation. Until then, the UI states that it is
unavailable instead of exposing nonfunctional controls.

## 11. Testing strategy

- Unit tests for crypto streaming, file jail, archive safety, checksum download.
- API tests for auth, CSRF, RBAC, ownership isolation, rate limiting, last-admin
  protection, service allowlists, cron validation, SSL import, backups/restore.
- Failure scenarios: tampered archives, zip-slip, symlink escape, wrong keys,
  expired certificates, invalid domains, duplicate databases, weak passwords.
- Frontend: TypeScript strict check + production build in CI.
- Shell: syntax + invariant checks; shellcheck advisory.
- Installer: syntax and safety invariants; live provisioning must be validated on
  a disposable VPS before a production release (documented limitation).
