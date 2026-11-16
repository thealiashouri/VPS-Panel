# Upgrading

## Before you upgrade

1. Read the release notes / [CHANGELOG.md](CHANGELOG.md).
2. Ensure a recent panel backup exists:

   ```bash
   /opt/vpspanel/current/backup-panel.sh
   ```

3. Confirm the health check is green:

   ```bash
   /opt/vpspanel/current/health-check.sh
   ```

4. Check that you have at least the recommended free disk space (the upgrade
   keeps the previous release and a pre-update safety copy).

## Supported upgrade path

`update.sh` upgrades to any newer tagged release and runs database migrations.
Downgrades are not supported by the updater; use the rollback procedure below.

```bash
/opt/vpspanel/current/update.sh 1.1.0
```

The updater:

1. snapshots the panel database and configuration;
2. downloads `vpspanel-1.1.0.tar.gz` and verifies its published SHA-256;
3. installs the new release into `/opt/vpspanel/releases/v1.1.0`;
4. installs Python dependencies and applies Alembic migrations;
5. updates the systemd unit if it changed, then restarts the service;
6. runs health checks and **automatically rolls back** the symlink, database and
   service if the new release fails to start.

Artifacts live under `/opt/vpspanel/releases/`; `/opt/vpspanel/current` is a
symlink, so rollback is a symlink swap.

## Manual upgrade

```bash
# 1. Download and verify the release
curl -fLO https://github.com/vps-panel/vps-panel/releases/download/v1.1.0/vpspanel-1.1.0.tar.gz
curl -fLO https://github.com/vps-panel/vps-panel/releases/download/v1.1.0/vpspanel-1.1.0.tar.gz.sha256
sha256sum -c vpspanel-1.1.0.tar.gz.sha256

# 2. Extract into a new release directory
sudo mkdir -p /opt/vpspanel/releases/v1.1.0
sudo tar -xzf vpspanel-1.1.0.tar.gz -C /tmp
sudo rsync -a /tmp/vpspanel/ /opt/vpspanel/releases/v1.1.0/

# 3. Install dependencies and migrate
sudo /opt/vpspanel/venv/bin/pip install "/opt/vpspanel/releases/v1.1.0/backend[mysql,postgres,s3,sftp]"
sudo ln -sfn /opt/vpspanel/releases/v1.1.0 /opt/vpspanel/current
set -a; sudo . /etc/vpspanel/panel.env; set +a
sudo -E /opt/vpspanel/venv/bin/vpspanel upgrade

# 4. Update units/nginx if changed, then restart
sudo install -m 644 /opt/vpspanel/current/deploy/systemd/vpspanel.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl restart vpspanel
sudo nginx -t && sudo systemctl reload nginx

# 5. Verify
/opt/vpspanel/current/health-check.sh
```

## Rollback

If a release is unhealthy:

```bash
sudo ln -sfn /opt/vpspanel/releases/v0.9.0 /opt/vpspanel/current   # previous release directory
sudo systemctl restart vpspanel
/opt/vpspanel/current/health-check.sh
```

Restore the pre-update database snapshot if migrations changed the schema in a
non-backwards-compatible way:

```bash
sudo systemctl stop vpspanel
sudo cp /var/backups/vpspanel/pre-update-*/panel.db /var/lib/vpspanel/panel.db
sudo systemctl start vpspanel
```

`update.sh` prints the exact safety-copy path; it is never deleted
automatically.

## Database migrations

Alembic migrations live in `backend/migrations/versions`. The panel CLI applies
them:

```bash
set -a; sudo . /etc/vpspanel/panel.env; set +a
sudo -E /opt/vpspanel/venv/bin/vpspanel upgrade
```

The layout is created from the ORM models on first start for new installs;
migrations are authoritative for existing installations.

## Versioning policy

- **Major** — breaking API/configuration changes, manual action required.
- **Minor** — new modules/features, automatic migrations.
- **Patch** — fixes and security patches, automatic migrations.

Release artifacts include the built frontend, backend, scripts, migrations and
deployment units. The repository's `main` branch is never installed directly by
the installer.
