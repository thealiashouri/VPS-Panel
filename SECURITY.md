# Security

VPS Panel is a root-level control surface for a Linux server. Treat access to it
as equivalent to root SSH access. This document describes the model, what is
implemented, and the hardening expected from operators.

## Reporting a vulnerability

Do **not** open a public issue for security problems. Email the maintainers
listed in the repository profile with:

- affected version and commit,
- reproduction steps or a proof of concept,
- impact assessment,
- whether you want public credit.

We aim to acknowledge reports within 72 hours and provide a remediation
timeline. Please allow time for a coordinated disclosure.

## Threat model (summary)

| Threat | Mitigation |
| --- | --- |
| Stolen password | Argon2id hashing, TOTP MFA, per-account failure lockout, login rate limiting |
| Session theft via XSS | HttpOnly + SameSite=Lax cookies, strict CSP with no inline scripts, React escaping |
| CSRF | Double-submit `X-CSRF-Token` required for every cookie-authenticated mutation; token is bound to the server-side session |
| Privilege escalation via panel | RBAC on every endpoint, website ownership checks, viewer read-only, last-admin protection |
| Arbitrary command execution | No `shell=True`, no generic command endpoint. Named privileged operations validate arguments against allowlists (systemd units, domains, slugs, octal modes) |
| Directory traversal / symlink escape | Paths resolved and checked with `Path.is_relative_to(root)` after `resolve()`; absolute paths and `..` rejected; archive members validated (zip-slip) |
| Malicious archive / upload | ZIP/TAR member checks, link members refused, streaming upload limits, editor size limits, binary detection |
| SQL injection | SQLAlchemy ORM and parameterized queries; database identifiers are regex-validated and quoted per engine |
| Credential exposure | Database passwords and TOTP secrets encrypted with the panel key; API tokens stored as SHA-256 digests; secrets never in URLs or logs |
| Backup data exposure | AES-256-GCM streaming encryption; key stored in `/var/lib/vpspanel/secrets/backup.key` outside the backup tree, mode 600 |
| Tampered backups | Every archive is decrypted, SHA-256 compared and structurally validated before `verified`; restores re-verify |
| Brute force / scanning | Login throttling, lockout, Fail2ban availability surfaced, firewall rules for 22/80/443 |
| Compromised site code | Per-site system users, per-site PHP-FPM pools with `open_basedir`, no root execution of site code |
| Malicious Nginx configuration | Generated configs, `nginx -t` before reload, rollback of previous file, `include`/`load_module` rejected in custom directives |
| Untrusted application downloads | WordPress package checksum fetched from wordpress.org and verified before extraction; Composer installs require explicit consent |
| Panel exposed directly | Backend binds `127.0.0.1`; Nginx terminates TLS; HSTS and security headers applied |

## Authentication and authorization

- Roles, highest to lowest: `admin` → `operator` → `user` → `viewer`.
- `admin`: users, settings, service control, everything.
- `operator`: websites, files, databases, SSL, backups, monitoring, security
  center; cannot manage users or panel settings.
- `user`: only websites they own (and databases/backups attached to them).
- `viewer`: read-only; mutations are rejected in both dependencies and the
  middleware.
- API tokens can be `read` or `read+write`; write tokens are refused mutation
  access when the owner is a viewer. Tokens can expire and can be revoked.

Account lockout: five failed passwords lock the account for 15 minutes.
Independent rate limits apply per IP (20 login attempts / 5 min) and per
account+IP (8 / 5 min).

TOTP uses a ±30-second window. Enrollment requires the current password and a
valid code; disabling MFA also requires the password.

## Privileged operations

`backend/panel/privileged.py` is the only module that touches the system. It:

- executes argv arrays with `shell=False`;
- allowlists systemd units and service actions;
- validates domains, slugs, usernames, PHP versions and absolute paths;
- writes Nginx/PHP-FPM configs only inside expected directories, keeps a
  timestamped backup, validates with `nginx -t`/`php-fpm -t`, and restores the
  backup on failure;
- refuses certificate revocation outside `/etc/letsencrypt`;
- installs cron files only under `/etc/cron.d` with validated schedules and
  commands (no shell operators, quoting or `sh -c`);
- reports `UnsupportedPlatform` on non-Linux hosts instead of pretending.

There is no endpoint that accepts a command string and runs it, and no web
terminal. Cron commands are the only operator-authored command strings, and they
are strictly validated before being written.

## Deployment hardening checklist

- [ ] Publish the panel only through Nginx with a valid certificate.
- [ ] Keep the backend bound to `127.0.0.1` (`PANEL_HOST`).
- [ ] Replace the self-signed certificate with Let's Encrypt for a real hostname.
- [ ] Enable TOTP for every account, especially administrators.
- [ ] Keep `/etc/vpspanel/panel.env` and `/var/lib/vpspanel/secrets/*` at mode 600.
- [ ] Restrict SSH to key authentication and consider changing the port.
- [ ] Keep Fail2ban enabled for SSH and Nginx.
- [ ] Store backup archives encrypted and off-server; remember the panel backup
      archive contains the encryption keys.
- [ ] Verify a restore before depending on backups.
- [ ] Apply OS updates and review `/api/security/overview` recommendations.
- [ ] Do not expose port 8000 publicly; the installer never does.

## Known limitations

- The panel service runs as **root**. This is required for user creation, Nginx,
  systemd and certificate management. Isolation is achieved by binding to
  loopback, running as a single service, and exposing only the web UI. A future
  release may split privileged helpers into a separate socket service.
- Multi-tenant reseller isolation is not implemented.
- Shared MariaDB/PostgreSQL instances mean database isolation relies on
  per-database grants; a hosting user with panel access cannot read other
  databases through the panel, but engine-level superuser access is not
  delegated.
- Email is not configured, by design, to avoid insecure default MTAs.
- The application does not implement WebAuthn/hardware keys yet.

## Dependency and supply-chain controls

- Pinned release artifacts with published checksums; the installer refuses
  unverified code.
- CI runs unit/integration tests, frontend typecheck/build, shell syntax checks
  and a secret scan (gitleaks).
- Dependencies are installed from PyPI/npm; optional extras (`pymysql`,
  `psycopg`, `boto3`, `paramiko`) are only needed for their respective features.
- WordPress downloads are verified against the publisher checksum. Composer
  installs are gated behind explicit consent because their packages cannot be
  verified by the panel.
