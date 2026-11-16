# Troubleshooting

Start with:

```bash
/opt/vpspanel/current/health-check.sh
journalctl -u vpspanel -n 100 --no-pager
tail -n 100 /var/log/vpspanel-install.log
```

## Installation

**"Unsupported distribution"** — the installer supports Debian/Ubuntu and
RHEL-family distributions only. Install manually on other systems, or open an
issue with the distribution details.

**"Cannot reach github.com"** — check DNS, proxy and egress. For air-gapped
hosts, download the release artifact and checksum, then run the installer with
`VPSPANEL_TARBALL=/path/to/vpspanel-1.0.0.tar.gz`.

**Checksum verification failed** — the artifact or checksum is corrupted or the
release is incomplete. Re-download both files from the release page. The
installer refuses unverified code by design.

**Python dependency install fails** — confirm `python3-dev`, a C compiler and
OpenSSL headers exist. On Debian: `apt install build-essential libssl-dev
libffi-dev python3-dev`. The optional extras failure falls back to core install;
database/S3/SFTP features may then report their library as missing.

**Nginx configuration test fails** — the previous panel config is backed up to
`/etc/nginx/sites-available/vpspanel.conf.bak.*`. Restore it, run `nginx -t`, and
inspect `/var/log/vpspanel-install.log`.

## Panel does not start

```bash
systemctl status vpspanel
journalctl -u vpspanel -n 100 --no-pager
```

Common causes:

- **Permission denied on `/var/lib/vpspanel`** — the service runs as root; check
  the directory exists and the secrets are readable:
  `chmod 700 /var/lib/vpspanel /var/lib/vpspanel/secrets`.
- **Database locked / corrupt SQLite** — stop the service, copy `panel.db` to a
  safe location, run `vpspanel upgrade` with the env file loaded. Restore the
  latest successful panel backup if needed.
- **Port already in use** — `ss -ltnp | grep 8000`. The backend must bind
  `127.0.0.1:8000`; stop the conflicting process or change `PANEL_PORT` and the
  Nginx proxy target.

## Login problems

- **Locked account** — wait 15 minutes, or reset:
  `set -a; . /etc/vpspanel/panel.env; set +a;
  /opt/vpspanel/venv/bin/vpspanel reset-password --username admin --generate`.
- **TOTP rejected** — ensure the server clock is synchronised
  (`timedatectl set-ntp true`). Disable MFA with the CLI if the device is lost:
  there is intentionally no unauthenticated reset endpoint. Set
  `totp_enabled = 0` in the panel database only as a documented break-glass
  procedure.
- **CSRF errors after an upgrade** — reload the page to obtain a fresh session
  and CSRF token; sessions survive upgrades but stale tabs may hold old tokens.

## Websites

- **Changes not live** — saving configuration only stages it. Use **Apply to
  Nginx** (runs `nginx -t`, backs up the previous file, reloads).
- **502 from Nginx for a Node/Python app** — the app process is not running on
  the configured port. Start it as the site user, for example:
  `sudo -u vp_<slug> node server.js` (use a systemd unit for production).
- **PHP downloads instead of executing** — the PHP-FPM pool or socket is
  missing. Check `systemctl status php8.2-fpm` (or your version), confirm
  `/etc/php/<ver>/fpm/pool.d/vpspanel-<slug>.conf` exists, and re-apply the
  website. The site's PHP version must match an installed pool version.
- **Permission denied writing files** — the panel runs as root and can write,
  but the web server needs read access. Typical modes: files 644, dirs 755,
  `wp-config.php` 600 (WordPress runs as the site user's PHP-FPM pool, which
  owns the files).

## SSL / Let's Encrypt

- **DNS prerequisites not met** — the domain must resolve to the server's public
  IP. Wait for propagation, check A/AAAA records, then use **Check DNS**.
- **HTTP-01 challenge fails** — port 80 must be reachable and must serve
  `/.well-known/acme-challenge/` from the site root. Test with
  `curl -I http://domain/.well-known/acme-challenge/test`.
- **Certbot missing or not root** — issuance requires Linux, root and the
  `certbot` binary. The panel reports this instead of failing silently; import a
  PEM pair as a fallback.
- **Wildcard certificate needed** — not supported in v1 (requires DNS-01).
  Issue individual hostnames or import a wildcard certificate manually.

## Databases

- **MySQL unavailable** — install `mariadb-server` and the client tools
  (`mysqldump`). The panel reports the exact connection error under **Databases**
  engine cards. For socket auth, set `PANEL_MYSQL_SOCKET` in
  `/etc/vpspanel/panel.env`.
- **PostgreSQL unavailable** — install the server, `pg_dump`/`pg_restore`, and
  the `psycopg[binary]` extra; configure `PANEL_POSTGRES_*` variables.
- **Import fails** — the dump must match the target engine. Check available disk
  space and database user grants; the error from the engine is shown in the UI.

## Backups

- **Backup status `failed`** — the error is stored on the record and shown in the
  table. Frequent causes: no disk space, missing `mysqldump`, website files not
  readable, remote upload misconfiguration (local copy should still verify).
- **Restore says checksum mismatch** — the archive was modified or truncated.
  Use another backup; never bypass verification.
- **Pruned backups** — retention removes older verified copies but always keeps
  the newest and at least one. Increase retention in **Backups → Settings**.
- **S3/B2 upload fails** — verify endpoint, bucket, region and keys. Backblaze B2
  uses `https://s3.<region>.backblazeb2.com`. Credentials are encrypted, so
  updating them in the UI is required after a panel key change.
- **Restore after server rebuild** — restore `backup.key` with the data;
  encrypted archives cannot be decrypted without it.

## Emails / DNS zones

Email management and authoritative DNS zones are **not implemented**. The UI
marks them unavailable; there is no hidden configuration. Use an external mail
provider and manage DNS at your provider.

## Performance

- CPU/RAM metrics are sampled every 5 seconds by one background thread.
  A single Uvicorn worker is intentional: multiple workers would duplicate the
  scheduler and split metric history.
- SQLite is fine for one server. For many concurrent panel users, switch the
  panel database to PostgreSQL.
- The dashboard polls every 10 seconds; the monitoring page every 15 seconds.
  For large installations, increase the interval in the frontend source.

## Getting help

Collect: panel version (`/api/health`), distribution, `health-check.sh` output,
relevant `journalctl` lines, and the failing action. Remove secrets (passwords,
tokens, private keys, database dumps) before posting publicly.
