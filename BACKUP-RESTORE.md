# Backup and restore

There are two independent backup layers. Use both.

| Layer | What it protects | Tool |
| --- | --- | --- |
| **Panel backups** (web UI) | Website files + Nginx config, database dumps, panel metadata | Backups module / scheduler |
| **Panel self-backup** | The panel itself: database, secrets, configuration, TLS, systemd/nginx config | `backup-panel.sh` |

A website backup is not a substitute for a panel backup: it does not contain the
panel database, user accounts, encryption keys or certificate material.

## Web UI backups

Create from **Backups → Create backup**:

- **Website** — document root, staging metadata, Nginx configuration and
  environment variables.
- **Database** — engine-native dump (`mysqldump`/`pg_dump`) or a SQLite copy.
- **Panel metadata** — panel database copy and a JSON export of settings,
  domains and websites. Panel metadata is restored with `restore-panel.sh`, not
  over HTTP, because replacing the live panel database mid-request is unsafe.

### Guarantees

1. Archives are `tar.gz`, then encrypted with **AES-256-GCM** in 1 MB chunks.
2. The encryption key is `/var/lib/vpspanel/secrets/backup.key` (mode 600),
   **outside** `/var/lib/vpspanel/backups`.
3. A backup becomes `verified` only after the archive is decrypted, its SHA-256
   compared with the recorded digest, and the manifest parsed successfully.
4. Verification is repeated before every restore.
5. Retention (default 7 per target) never deletes the newest verified archive or
   the last remaining verified copy. Pruned records keep their audit entry with
   status `pruned`.
6. Restores take a safety snapshot of the current state first and return its
   backup id.

### Schedules

The scheduler runs inside the panel process (single-server design, no Celery).
Every minute it checks:

- `backup_schedule` — `off`, `daily`, `weekly`, `monthly`;
- whether the interval has elapsed since `backup_last_run`.

A scheduled run backs up every website, every panel-managed database and panel
metadata. Configure retention in **Backups → Settings**.

### Remote storage

| Adapter | Requirements |
| --- | --- |
| Local | Default; `/var/lib/vpspanel/backups/remote` |
| S3-compatible | `boto3`; bucket, endpoint (for Backblaze B2/MinIO), region, keys |
| SFTP | `paramiko`; host, port, user, password or key path |

Credentials are encrypted with the panel key. Remote upload happens after local
verification; the local archive remains the authoritative copy. A failed upload
is recorded on the backup record and does not mark the backup failed.

## Panel self-backup

```bash
sudo /opt/vpspanel/current/backup-panel.sh
```

Produces `/var/backups/vpspanel/vpspanel-<UTC timestamp>.tar.gz` plus `.sha256`,
mode 600, retaining the 14 most recent archives. It includes:

- `/var/lib/vpspanel` (panel DB, websites, backups, **encryption keys**),
- `/etc/vpspanel` (environment file, TLS material),
- Nginx panel config and systemd unit.

> **This archive contains the keys that decrypt your backups.** Store it on
> encrypted media with access control, ideally off the server. Losing the keys
> makes encrypted backups unrecoverable.

## Restore a panel backup

```bash
sudo /opt/vpspanel/current/restore-panel.sh /var/backups/vpspanel/vpspanel-YYYY....tar.gz
```

The script verifies the checksum, extracts to staging, snapshots current state
to `/var/backups/vpspanel/pre-restore-*`, stops the service, restores data and
configuration, restarts, and checks the health endpoint. On failure it prints
the safety snapshot path and recent service logs.

## Restore a website or database from the UI

1. Select a `verified` backup.
2. Choose **Restore** and confirm.
3. The panel verifies the archive again, snapshots the target, restores, and
   reports the safety backup id.
4. Website restores re-stage the Nginx config. Open the website and use
   **Apply to Nginx** to activate it; this runs `nginx -t` and rolls back on
   failure.

Database restores apply the dump to the **existing** database. If the database
was dropped, recreate it first (same engine and name) and then restore.

## Disaster recovery runbook

Full server loss:

1. Provision a supported OS with the same or newer VPS Panel release.
2. Restore the **panel self-backup** (`restore-panel.sh`). If it is unavailable,
   install fresh and restore website/database backups individually.
3. Recreate system users and PHP-FPM pools by applying each website
   configuration (**Websites → Apply to Nginx**). Site users are recreated when
   sites are created; a manual restore of document roots needs
   `chown -R <site-user>:<site-user> <root>`.
4. Restore site databases from the panel backups (or your external dumps).
5. Verify DNS, then certificates. Let's Encrypt certificates under
   `/etc/letsencrypt` are included in the panel self-backup; otherwise reissue
   them from **SSL Certificates**.
6. Run `health-check.sh`, sign in, enable MFA, and verify a test restore.

Key recovery:

- `backups/*.enc` without `secrets/backup.key` are unrecoverable by design.
- Keep the key in a separate, access-controlled escrow. Rotating the key makes
  older archives unreadable unless you retain the previous key.

## What backups do not cover

- MariaDB/PostgreSQL **server** configuration and binaries.
- Firewall rules, SSH configuration, Fail2ban jails.
- DNS zones at external providers.
- The OS itself (use provider snapshots for full-machine recovery).

Document your provider snapshot policy alongside the panel backups.
