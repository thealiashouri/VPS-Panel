# Changelog

All notable changes to VPS Panel are documented here. This project follows
[Semantic Versioning](https://semver.org/) and keeps a human-readable changelog.

## [1.0.0] — 2026-11-16

First production release. Scope was deliberately limited to modules that could
be implemented, exercised by tests, and operated safely.

### Added

- FastAPI backend with Argon2id passwords, TOTP MFA, session cookies with CSRF
  protection, login throttling and lockout, RBAC (admin/operator/user/viewer),
  scoped API tokens and full audit logging.
- React + TypeScript + Tailwind panel with dashboard, websites, domains, file
  manager, databases, SSL, backups, applications, security center, users,
  monitoring, settings and system logs.
- Website lifecycle with isolated Linux system users, staged Nginx
  configuration, per-site PHP-FPM pools, suspend/activate, document roots,
  environment variables and log viewing.
- Nginx apply flow with `nginx -t`, automatic backup and rollback on failure.
- Jailed file manager: traversal/symlink protection, streaming uploads, editor,
  zip/tar creation and safe extraction (zip-slip guarded), chmod.
- MySQL/MariaDB and PostgreSQL database management with encrypted credentials,
  export/import, password reset, plus a development SQLite adapter.
- Let's Encrypt issuance through certbot with DNS prerequisite checks, manual
  PEM import with key/certificate matching, revocation and renewal.
- Encrypted (AES-256-GCM streaming), compressed, verified backups for websites,
  databases and panel metadata; retention rules that never remove the newest
  verified copy; local/S3/SFTP storage adapters; restore with safety snapshot.
- Monitoring and service control from an allowlisted systemd unit set, system
  logs, update checks, cron management with command validation.
- One-click installers for static, Node.js, Python, WordPress (checksum
  verified) and Laravel (explicit third-party consent).
- One-command installer with OS detection, resource checks, checksum-verified
  release download, systemd and Nginx configuration, firewall rules, generated
  secrets and administrator credentials.
- Uninstall, update (with rollback), panel backup, restore and health-check
  scripts.
- 60+ automated backend tests, frontend typecheck/build, CI and release
  workflows, and operational documentation.

### Known limitations

- Email/mailbox management is not implemented and is marked unavailable in the
  UI.
- Authoritative DNS zone management requires a provider integration; only
  domain mapping and DNS verification are available.
- Wildcard certificates require a DNS-01 provider module and are not supported.
- Staging environments and reseller/multi-server features are future modules.
- The panel service runs as root (required for system administration) and must
  be published through Nginx with TLS; it binds to loopback only.
