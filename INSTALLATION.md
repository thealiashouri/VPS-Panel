# Installation

## Supported operating systems

| Distribution | Versions | Package manager | Status |
| --- | --- | --- | --- |
| Debian | 12 (Bookworm), 13 (Trixie) | apt | Supported |
| Ubuntu | 22.04 LTS, 24.04 LTS | apt | Supported |
| Rocky Linux | 9 | dnf | Supported |
| AlmaLinux | 9 | dnf | Supported |
| Fedora | 40+ | dnf | Supported |
| Other Linux | — | — | Unsupported; the installer exits instead of guessing |

The backend also runs on Windows/macOS for development, but privileged features
(Nginx apply, service control, certificates, site users) are intentionally
unavailable there and are reported as such.

## Minimum requirements

| Resource | Minimum | Recommended |
| --- | --- | --- |
| CPU | 1 vCPU | 2+ vCPU |
| RAM | 1 GB | 2–4 GB |
| Disk | 5 GB free | 20 GB+ |
| Network | Outbound HTTPS, inbound 22/80/443 | Public IPv4 + domain |
| Access | root | root + SSH keys |

Opening **22 (SSH), 80 (HTTP) and 443 (HTTPS)** is required. The installer adds
these rules before enabling UFW/firewalld and never disables SSH.

## One-command install

```bash
curl -fsSL https://raw.githubusercontent.com/vps-panel/vps-panel/main/install.sh | sudo bash
```

By default this installs release **1.0.0** from `vps-panel/vps-panel`, verifies
the published SHA-256 checksum, and refuses to continue if the checksum is
missing or wrong.

### Options

Environment variables (prefix the command or export them):

| Variable | Description |
| --- | --- |
| `VPSPANEL_VERSION` | Release tag to install (default `1.0.0`) |
| `VPSPANEL_REPO` | GitHub repository (`owner/name`) |
| `VPSPANEL_DOMAIN` | Panel hostname; requests a Let's Encrypt certificate |
| `VPSPANEL_ADMIN_EMAIL` | ACME and administrator email |
| `VPSPANEL_ADMIN_PASSWORD` | Fixed admin password (omit for a generated one) |
| `VPSPANEL_TARBALL` | Install a local, already built release artifact |
| `VPSPANEL_SOURCE_DIR` | Install from a local checkout (development only) |
| `VPSPANEL_NO_FIREWALL=1` | Do not touch firewall rules |
| `VPSPANEL_NONINTERACTIVE=1` | Do not prompt |

Example with a domain:

```bash
export VPSPANEL_DOMAIN=panel.example.com
export VPSPANEL_ADMIN_EMAIL=ops@example.com
curl -fsSL https://raw.githubusercontent.com/vps-panel/vps-panel/main/install.sh | sudo bash
```

### What the installer changes

| Path | Purpose |
| --- | --- |
| `/opt/vpspanel` | Code, releases, virtualenv, `current` symlink |
| `/var/lib/vpspanel` | Panel database, websites, backups, encrypted secrets |
| `/etc/vpspanel` | `panel.env`, TLS material |
| `/etc/systemd/system/vpspanel.service` | Panel service (enabled at boot) |
| `/etc/nginx/sites-available/vpspanel.conf` | TLS reverse proxy (existing file is backed up) |
| `/var/log/vpspanel-install.log` | Full installer log |
| `/root/vpspanel-credentials.txt` | Initial password (mode 600) |

Existing Nginx panel configuration is copied to a timestamped backup before it
is replaced. An existing panel database is copied to `panel.db.pre-upgrade.*`.
Re-running the installer keeps `/etc/vpspanel/panel.env`, secrets and data, and
does not create a second administrator.

If installation fails, the panel is left stopped, the log path is printed, and
data directories are preserved. Fix the reported cause and re-run the installer.

## Post-install steps

1. Open `https://<server-ip>/` (accept the self-signed certificate warning until
   you set a real domain and certificate).
2. Sign in as `admin` with the password from `/root/vpspanel-credentials.txt`.
3. Enable TOTP under **Security → Multi-factor authentication**.
4. Set the panel hostname and, if needed, request a Let's Encrypt certificate:

   ```bash
   # DNS must already point at the server
   certbot --nginx -d panel.example.com
   ```

   Then update the Nginx certificate paths or re-run the installer with
   `VPSPANEL_DOMAIN` set. Restart Nginx after verifying `nginx -t`.
5. Configure **Backups → Settings**: schedule, retention, optional S3/B2/SFTP.
6. Create a website and point its domain's A/AAAA records at the server.
7. Run a test backup, restore it to a staging site, and confirm the content.

## Manual installation (without the installer)

```bash
sudo apt install nginx mariadb-server python3 python3-venv certbot
sudo useradd --system --home /var/lib/vpspanel --shell /usr/sbin/nologin vpspanel || true
sudo mkdir -p /opt/vpspanel /var/lib/vpspanel /etc/vpspanel
sudo rsync -a ./ /opt/vpspanel/current/
cd /opt/vpspanel/current
sudo python3 -m venv /opt/vpspanel/venv
sudo /opt/vpspanel/venv/bin/pip install "./backend[mysql,postgres,s3,sftp]"
sudo cp deploy/systemd/vpspanel.service /etc/systemd/system/
sudo install -m 600 /dev/null /etc/vpspanel/panel.env
# edit panel.env: PANEL_DATA_DIR, cookies, MySQL socket, etc.
sudo -E /opt/vpspanel/venv/bin/vpspanel init-db
sudo -E /opt/vpspanel/venv/bin/vpspanel create-admin --username admin --email you@example.com --generate
sudo systemctl daemon-reload && sudo systemctl enable --now vpspanel
```

Copy `deploy/nginx/vpspanel.conf.example` to
`/etc/nginx/sites-available/vpspanel.conf`, adjust names/certificates, enable it
and run `sudo nginx -t && sudo systemctl reload nginx`.

## Database backend

SQLite is used by default (`/var/lib/vpspanel/panel.db`) with WAL journaling —
appropriate for a single-server panel. PostgreSQL is supported:

```bash
psql -c "CREATE USER vpspanel LOGIN PASSWORD '...';"
psql -c "CREATE DATABASE vpspanel OWNER vpspanel;"
echo 'PANEL_DATABASE_URL=postgresql+psycopg://vpspanel:...@127.0.0.1/vpspanel' \
  | sudo tee -a /etc/vpspanel/panel.env
sudo /opt/vpspanel/venv/bin/pip install 'psycopg[binary]'
sudo systemctl restart vpspanel
```

Then apply migrations with `/opt/vpspanel/venv/bin/vpspanel upgrade` (with the
environment file loaded). Site databases are separate from the panel database.

## MySQL/MariaDB management

The panel connects as the MariaDB `root` OS account via the Unix socket
(`PANEL_MYSQL_SOCKET=/run/mysqld/mysqld.sock`), matching the default
`unix_socket` authentication on Debian/Ubuntu. If your server uses a password
for root, set `PANEL_MYSQL_ADMIN_PASSWORD` in `/etc/vpspanel/panel.env` (mode
600) and restart the service. The panel never writes these credentials to the
frontend or logs.

## Uninstall

```bash
/opt/vpspanel/current/uninstall.sh           # keep data
/opt/vpspanel/current/uninstall.sh --purge   # delete data after typing PURGE
```

Uninstalling does not drop hosting databases created inside MariaDB or
PostgreSQL; remove those manually if required.
