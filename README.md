# VPS Panel

A self-hosted Linux hosting control panel: websites, domains, TLS, databases,
files, verified backups, monitoring, security and users — from one auditable web
interface, installable with a single command.

![status](https://img.shields.io/badge/status-v1.0.0-4661f2)
![license](https://img.shields.io/badge/license-MIT-10b981)
![python](https://img.shields.io/badge/python-3.12%2B-3776ab)
![react](https://img.shields.io/badge/react-18-61dafb)

VPS Panel is not a mockup. Every screen is backed by a FastAPI endpoint that
performs a real system action, validated server-side and recorded in the audit
trail. Features that are not implemented are shown as unavailable instead of
being simulated.

## One-command installation

On a fresh supported server (Debian 12+, Ubuntu 22.04+, Rocky/AlmaLinux 9):

```bash
curl -fsSL https://raw.githubusercontent.com/vps-panel/vps-panel/main/install.sh | sudo bash
```

The installer:

1. verifies root, CPU, RAM, disk and network reachability;
2. detects the distribution and installs Nginx, Python, MariaDB, PHP-FPM,
   Certbot, Fail2ban and a firewall frontend;
3. downloads the pinned, **checksum-verified** release artifact (never `main`);
4. installs the backend into a virtualenv and the prebuilt frontend;
5. generates the panel encryption keys and writes a root-only environment file;
6. creates the systemd service, Nginx TLS reverse proxy and firewall rules;
7. initializes the database and creates the administrator with a generated
   password in `/root/vpspanel-credentials.txt`;
8. enables services at boot and refuses to finish until the panel answers
   health checks over both loopback and HTTPS.

Set `VPSPANEL_DOMAIN=panel.example.com` before running to request a Let's
Encrypt certificate; otherwise a self-signed certificate is used until you
configure a domain. See [INSTALLATION.md](INSTALLATION.md).

## Features

| Module | Implemented | Notes |
| --- | --- | --- |
| Dashboard | Yes | Real CPU/RAM/disk/network data from psutil, live charts, services, events |
| Websites | Yes | Static, PHP, Node.js, Python; isolated system users; per-site PHP-FPM pools; suspend, document root, env vars, logs |
| Domains | Yes | Domain/subdomain mapping, www + HTTPS redirects, DNS verification |
| Authoritative DNS zones | No | Requires a DNS provider integration (planned) |
| File manager | Yes | Browse, upload/download, edit, search, zip/tar, extract, chmod, jailed paths |
| Databases | Yes | MySQL/MariaDB and PostgreSQL with encrypted credentials, export/import; SQLite dev adapter |
| SSL | Yes | Let's Encrypt via certbot, prerequisite checks, renewal, revocation, manual PEM import |
| Wildcard certificates | No | Needs a DNS-01 provider module |
| Backups | Yes | Encrypted + verified site/database/panel archives, retention, local/S3/SFTP, restore |
| Applications | Yes | WordPress (checksum-verified), Laravel (consent-gated), static, Node, Python |
| Email | No | Marked unavailable; see [Email module notes](docs/ARCHITECTURE.md#10-email-module-planned) |
| Security center | Yes | Argon2id, TOTP MFA, sessions, CSRF, throttling, audit log, Fail2ban/UFW/SSH posture |
| Users & RBAC | Yes | Admin, operator, user, viewer; ownership; suspension; password reset |
| Monitoring | Yes | Metrics history, processes, service control, logs, updates, cron |
| API | Yes | Bearer tokens with scopes/expiry, OpenAPI at `/api/docs` |
| Staging sites | No | Planned module |
| Reseller / multi-server | No | Extension points documented, not implemented |

## Architecture at a glance

```
Browser ──HTTPS──> Nginx ──proxy──> FastAPI (127.0.0.1:8000)
                                      ├── SQLAlchemy ──> SQLite (default) / PostgreSQL
                                      ├── Services ──> website, DNS, files, database,
                                      │                 certificates, backups, apps
                                      └── Privileged ──> allowlisted system operations
                                                         (nginx -t, systemctl, useradd,
                                                          certbot, php-fpm pools)
```

- **No web shell.** Request handlers cannot execute arbitrary commands. A single
  module exposes named operations with validated arguments, managed unit/domain
  allowlists and audit logging.
- **Website isolation.** Each site gets a system user, its own PHP-FPM pool and
  Nginx server block. Application code never runs as root.
- **Verified backups.** Archives are compressed, encrypted with AES-256-GCM using
  a key stored outside the backup directory, then decrypted and hash-checked
  before a record becomes `verified`.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the data model, module
dependency map, threat model, OS matrix, phases and honest scope.

## Requirements

- Linux: Debian 12/13, Ubuntu 22.04/24.04, Rocky Linux 9, AlmaLinux 9, Fedora 40+
- 1 vCPU, 1 GB RAM, 5 GB free disk (2 GB+ RAM recommended with databases)
- Root access (the installer requires it; the panel service runs as root by
  design and binds to loopback only)
- Public IPv4 for Let's Encrypt HTTP-01; ports 22, 80, 443 open

## Local development

```bash
# backend
python -m venv .venv
.venv/bin/pip install -e "backend[dev]"
cd backend
PANEL_ENVIRONMENT=development PANEL_DATA_DIR=./data ../.venv/bin/vpspanel init-db
PANEL_ENVIRONMENT=development PANEL_DATA_DIR=./data ../.venv/bin/vpspanel create-admin \
  --username admin --email admin@example.com --password 'CorrectHorseBattery9!'
PANEL_ENVIRONMENT=development PANEL_DATA_DIR=./data ../.venv/bin/uvicorn panel.main:app --reload

# frontend (separate terminal)
cd frontend && npm install && npm run dev   # http://127.0.0.1:5173, proxies /api
```

Tests and build:

```bash
cd backend && ../.venv/bin/python -m pytest -q
cd frontend && npm run build
```

## Operations

| Task | Command |
| --- | --- |
| Health check | `/opt/vpspanel/current/health-check.sh` |
| Upgrade | `/opt/vpspanel/current/update.sh 1.1.0` |
| Panel backup | `/opt/vpspanel/current/backup-panel.sh` |
| Panel restore | `/opt/vpspanel/current/restore-panel.sh <archive> --yes` |
| Uninstall (keep data) | `/opt/vpspanel/current/uninstall.sh` |
| Uninstall + purge data | `/opt/vpspanel/current/uninstall.sh --purge` |

## Documentation

- [INSTALLATION.md](INSTALLATION.md) — one-command and manual installation
- [UPGRADE.md](UPGRADE.md) — releases, migrations, rollback
- [SECURITY.md](SECURITY.md) — threat model, controls, hardening, disclosure
- [BACKUP-RESTORE.md](BACKUP-RESTORE.md) — backup design and disaster recovery
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) — common failures and recovery
- [CONTRIBUTING.md](CONTRIBUTING.md) — development workflow and standards
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — system design and scope
- [docs/API.md](docs/API.md) — REST API guide
- Interactive API: `https://your-panel/api/docs`

## License

MIT — see [LICENSE](LICENSE).
