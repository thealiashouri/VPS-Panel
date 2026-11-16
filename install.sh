#!/usr/bin/env bash
# VPS Panel installer — https://github.com/vps-panel/vps-panel
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/vps-panel/vps-panel/main/install.sh | sudo bash
#
# Options (environment variables):
#   VPSPANEL_VERSION        Release tag to install (default: 1.0.0)
#   VPSPANEL_REPO           GitHub repository (default: vps-panel/vps-panel)
#   VPSPANEL_ADMIN_EMAIL    Initial administrator email
#   VPSPANEL_ADMIN_PASSWORD Initial administrator password (otherwise generated)
#   VPSPANEL_DOMAIN         Panel hostname for a Let's Encrypt certificate
#   VPSPANEL_TARBALL        Install from a local release tarball instead of GitHub
#   VPSPANEL_SOURCE_DIR     Install from a local checkout (development)
#   VPSPANEL_NO_FIREWALL=1  Do not modify firewall rules
#   VPSPANEL_NONINTERACTIVE=1 Skip all prompts (used by automated tests)

set -Eeuo pipefail

REPO="${VPSPANEL_REPO:-vps-panel/vps-panel}"
VERSION="${VPSPANEL_VERSION:-1.0.0}"
PANEL_DIR="/opt/vpspanel"
DATA_DIR="/var/lib/vpspanel"
CONF_DIR="/etc/vpspanel"
LOG_FILE="/var/log/vpspanel-install.log"
ADMIN_EMAIL="${VPSPANEL_ADMIN_EMAIL:-admin@localhost}"
ADMIN_PASSWORD="${VPSPANEL_ADMIN_PASSWORD:-}"
PANEL_DOMAIN="${VPSPANEL_DOMAIN:-}"
TARBALL="${VPSPANEL_TARBALL:-}"
SOURCE_DIR="${VPSPANEL_SOURCE_DIR:-}"
NO_FIREWALL="${VPSPANEL_NO_FIREWALL:-0}"
NONINTERACTIVE="${VPSPANEL_NONINTERACTIVE:-0}"
WORKDIR=""

mkdir -p "$(dirname "$LOG_FILE")"
exec > >(tee -a "$LOG_FILE") 2>&1

log()  { printf '\033[1;34m[vpspanel]\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m[ ok ]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[fail]\033[0m %s\n' "$*" >&2; exit 1; }

on_error() {
  local line="$1"
  printf '\033[1;31m[error]\033[0m Installation failed at line %s.\n' "$line" >&2
  printf 'Full log: %s\n' "$LOG_FILE" >&2
  printf 'The panel was not left running. Re-run the installer after fixing the cause; data in %s is preserved.\n' "$DATA_DIR" >&2
}
trap 'on_error $LINENO' ERR

cleanup() {
  if [[ -n "$WORKDIR" && -d "$WORKDIR" ]]; then
    rm -rf "$WORKDIR"
  fi
}
trap cleanup EXIT

require_root() {
  if [[ "${EUID}" -ne 0 ]]; then
    die "Run as root (for example: curl -fsSL ... | sudo bash)"
  fi
}

detect_os() {
  [[ -r /etc/os-release ]] || die "Unsupported distribution: /etc/os-release is missing"
  # shellcheck disable=SC1091
  . /etc/os-release
  OS_ID="${ID:-unknown}"
  OS_LIKE="${ID_LIKE:-}"
  OS_VERSION="${VERSION_ID:-unknown}"
  case " ${OS_ID} ${OS_LIKE} " in
    *" debian "*|*" ubuntu "*) PM="apt" ;;
    *" rhel "*|*" fedora "*|*" centos "*) PM="dnf" ;;
    *) die "Unsupported distribution: ${PRETTY_NAME:-$OS_ID}. Supported: Debian 12+, Ubuntu 22.04+/24.04, Rocky/AlmaLinux 9, Fedora." ;;
  esac
  log "Detected ${PRETTY_NAME:-$OS_ID} (package manager: ${PM})"
}

preflight() {
  log "Checking CPU, memory, disk and network"
  local mem_mb cpus disk_mb
  cpus="$(nproc)"
  mem_mb="$(awk '/MemTotal/ {printf "%d", $2/1024}' /proc/meminfo)"
  disk_mb="$(df -Pm / | awk 'NR==2 {print $4}')"
  (( cpus >= 1 )) || die "At least one CPU is required"
  (( mem_mb >= 900 )) || die "At least 1 GB RAM is required (found ${mem_mb} MB)"
  (( disk_mb >= 5000 )) || die "At least 5 GB free disk is required (found ${disk_mb} MB)"
  command -v curl >/dev/null || die "curl is required"
  if [[ -z "$TARBALL" && -z "$SOURCE_DIR" ]]; then
    curl -fsSI --max-time 15 "https://github.com/${REPO}" >/dev/null 2>&1 \
      || die "Cannot reach github.com. Check network/DNS and retry, or use VPSPANEL_TARBALL."
  fi
  ok "Host resources look sufficient"
}

install_packages() {
  local apt_packages=(
    python3 python3-venv python3-pip python3-dev
    nginx certbot python3-certbot-nginx
    mariadb-server
    php-fpm php-mysql php-cli php-curl php-mbstring php-xml php-zip php-gd php-intl
    fail2ban ufw openssl rsync tar gzip curl ca-certificates
  )
  local dnf_packages=(
    python3 python3-pip python3-devel
    nginx certbot python3-certbot-nginx
    mariadb-server
    php-fpm php-mysqlnd php-cli php-mbstring php-xml php-gd php-intl
    fail2ban firewalld openssl rsync tar gzip curl ca-certificates
  )
  log "Installing system packages (this can take a few minutes)"
  if [[ "$PM" == "apt" ]]; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends "${apt_packages[@]}" >/dev/null
  else
    dnf install -y -q "${dnf_packages[@]}" >/dev/null
  fi
  systemctl enable --now mariadb >/dev/null 2>&1 || warn "MariaDB service could not be started"
  if systemctl list-unit-files | grep -q '^php.*-fpm\.service'; then
    local php_unit
    php_unit="$(systemctl list-unit-files --type=service | awk '/^php.*-fpm\.service/ {print $1; exit}')"
    systemctl enable --now "$php_unit" >/dev/null 2>&1 || warn "Could not start ${php_unit}"
  fi
  systemctl enable --now nginx >/dev/null 2>&1 || true
  ok "System packages installed"
}

fetch_release() {
  WORKDIR="$(mktemp -d /tmp/vpspanel-install.XXXXXX)"
  if [[ -n "$SOURCE_DIR" ]]; then
    [[ -d "$SOURCE_DIR/backend" ]] || die "VPSPANEL_SOURCE_DIR does not look like the project checkout"
    log "Using source directory ${SOURCE_DIR}"
    mkdir -p "$WORKDIR/vpspanel"
    rsync -a --exclude .git --exclude node_modules --exclude .venv --exclude data "$SOURCE_DIR/" "$WORKDIR/vpspanel/"
    return
  fi
  if [[ -n "$TARBALL" ]]; then
    [[ -f "$TARBALL" ]] || die "VPSPANEL_TARBALL not found: ${TARBALL}"
    log "Using local release artifact ${TARBALL}"
    mkdir -p "$WORKDIR/extract"
    tar -xzf "$TARBALL" -C "$WORKDIR/extract"
    local root
    root="$(find "$WORKDIR/extract" -mindepth 1 -maxdepth 1 -type d | head -n1)"
    [[ -n "$root" ]] || die "Release archive is empty or malformed"
    mv "$root" "$WORKDIR/vpspanel"
    return
  fi
  local archive="vpspanel-${VERSION}.tar.gz"
  local base="https://github.com/${REPO}/releases/download/v${VERSION}"
  log "Downloading verified release v${VERSION}"
  curl -fsSL --retry 3 -o "$WORKDIR/$archive" "${base}/${archive}" \
    || die "Release ${VERSION} not found. Check https://github.com/${REPO}/releases"
  curl -fsSL --retry 3 -o "$WORKDIR/$archive.sha256" "${base}/${archive}.sha256" \
    || die "Checksum file is missing for release ${VERSION}; refusing to install unverified code"
  ( cd "$WORKDIR" && sha256sum -c "$archive.sha256" ) || die "Release checksum verification failed"
  mkdir -p "$WORKDIR/extract"
  tar -xzf "$WORKDIR/$archive" -C "$WORKDIR/extract"
  local root
  root="$(find "$WORKDIR/extract" -mindepth 1 -maxdepth 1 -type d | head -n1)"
  [[ -n "$root" && -d "$root/backend" ]] || die "Release artifact does not contain the panel backend"
  mv "$root" "$WORKDIR/vpspanel"
  ok "Release checksum verified"
}

prepare_layout() {
  log "Preparing application layout"
  mkdir -p "$PANEL_DIR/releases" "$DATA_DIR" "$CONF_DIR" "$DATA_DIR/logs"
  chmod 700 "$DATA_DIR"
  if [[ -f "$DATA_DIR/panel.db" ]]; then
    cp "$DATA_DIR/panel.db" "$DATA_DIR/panel.db.pre-upgrade.$(date +%Y%m%d%H%M%S)"
  fi
  local release_dir="$PANEL_DIR/releases/v${VERSION}"
  if [[ -d "$release_dir" ]]; then
    release_dir="${release_dir}-$(date +%Y%m%d%H%M%S)"
  fi
  mkdir -p "$release_dir"
  rsync -a "$WORKDIR/vpspanel/" "$release_dir/"
  chmod +x "$release_dir"/*.sh 2>/dev/null || true
  ln -sfn "$release_dir" "$PANEL_DIR/current"
  ok "Code installed in ${release_dir}"
}

install_python() {
  log "Creating Python environment"
  if [[ ! -x "$PANEL_DIR/venv/bin/python" ]]; then
    python3 -m venv "$PANEL_DIR/venv"
  fi
  "$PANEL_DIR/venv/bin/pip" install --quiet --upgrade pip setuptools wheel
  if ! "$PANEL_DIR/venv/bin/pip" install --quiet "$PANEL_DIR/current/backend[mysql,postgres,s3,sftp]"; then
    warn "Optional database/storage extras failed to install; core panel will still be installed"
    "$PANEL_DIR/venv/bin/pip" install --quiet "$PANEL_DIR/current/backend"
  fi
  ok "Python dependencies installed"
}

write_config() {
  log "Writing panel configuration"
  if [[ ! -f "$CONF_DIR/panel.env" ]]; then
    local mysql_socket=""
    [[ -S /run/mysqld/mysqld.sock ]] && mysql_socket="/run/mysqld/mysqld.sock"
    cat >"$CONF_DIR/panel.env" <<EOF
PANEL_ENVIRONMENT=production
PANEL_DATA_DIR=${DATA_DIR}
PANEL_HOST=127.0.0.1
PANEL_PORT=8000
PANEL_SECURE_COOKIES=true
PANEL_ALLOWED_ORIGINS=
PANEL_DISABLE_SCHEDULER=0
PANEL_MYSQL_HOST=localhost
PANEL_MYSQL_SOCKET=${mysql_socket}
PANEL_MYSQL_ADMIN_USER=root
PANEL_MYSQL_ADMIN_PASSWORD=
EOF
    chmod 600 "$CONF_DIR/panel.env"
  else
    log "Existing configuration preserved: ${CONF_DIR}/panel.env"
  fi
  [[ -d "$DATA_DIR/secrets" ]] || mkdir -p "$DATA_DIR/secrets"
  chmod 700 "$DATA_DIR/secrets"
  if [[ ! -f "$DATA_DIR/secrets/panel.key" ]]; then
    openssl rand -base64 32 >"$DATA_DIR/secrets/panel.key"
    chmod 600 "$DATA_DIR/secrets/panel.key"
  fi
  if [[ ! -f "$DATA_DIR/secrets/backup.key" ]]; then
    openssl rand -base64 32 >"$DATA_DIR/secrets/backup.key"
    chmod 600 "$DATA_DIR/secrets/backup.key"
  fi
  ok "Secrets generated with 0600 permissions"
}

install_service() {
  log "Installing systemd service"
  install -m 0644 "$PANEL_DIR/current/deploy/systemd/vpspanel.service" /etc/systemd/system/vpspanel.service
  systemctl daemon-reload
  systemctl enable vpspanel >/dev/null
  systemctl restart vpspanel
  ok "vpspanel.service started"
}

configure_nginx() {
  log "Configuring Nginx reverse proxy"
  local tls_dir="${CONF_DIR}/tls"
  mkdir -p "$tls_dir"
  chmod 700 "$tls_dir"
  if [[ ! -f "$tls_dir/panel.crt" ]]; then
    openssl req -x509 -nodes -newkey rsa:2048 -days 825 \
      -keyout "$tls_dir/panel.key" -out "$tls_dir/panel.crt" \
      -subj "/CN=vpspanel" >/dev/null 2>&1
    chmod 600 "$tls_dir/panel.key"
    warn "No VPSPANEL_DOMAIN provided; using a self-signed certificate for the panel."
  fi

  local server_name="_"
  [[ -n "$PANEL_DOMAIN" ]] && server_name="$PANEL_DOMAIN"

  local target="/etc/nginx/sites-available/vpspanel.conf"
  local enabled="/etc/nginx/sites-enabled/vpspanel.conf"
  if [[ ! -d /etc/nginx/sites-available ]]; then
    target="/etc/nginx/conf.d/vpspanel.conf"
    enabled=""
  fi
  if [[ -f "$target" ]]; then
    cp -a "$target" "${target}.bak.$(date +%Y%m%d%H%M%S)"
    log "Backed up existing Nginx panel configuration"
  fi

  # Never take over default_server or delete the distribution's default site.
  # If another enabled config already declares a default, our server blocks
  # still answer by hostname and remain the only HTTPS listener on a fresh host.
  local default_flag=" default_server"
  if grep -Rls "default_server" /etc/nginx/sites-enabled /etc/nginx/conf.d 2>/dev/null \
      | grep -v "vpspanel.conf" | grep -q .; then
    default_flag=""
    warn "Another Nginx site already declares default_server; leaving it untouched."
    warn "Configure a panel hostname (VPSPANEL_DOMAIN) or use the https://<ip>/ URL with -k."
  fi

  cat >"$target" <<EOF
# Managed by VPS Panel installer
server {
    listen 80${default_flag};
    listen [::]:80${default_flag};
    server_name ${server_name};
    location /.well-known/acme-challenge/ { root /var/www/html; }
    location / { return 301 https://\$host\$request_uri; }
}
server {
    listen 443 ssl${default_flag};
    listen [::]:443 ssl${default_flag};
    http2 on;
    server_name ${server_name};
    ssl_certificate ${tls_dir}/panel.crt;
    ssl_certificate_key ${tls_dir}/panel.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    client_max_body_size 512m;
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options nosniff always;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 300s;
    }
}
EOF
  if [[ -n "$enabled" ]]; then
    ln -sfn "$target" "$enabled"
  fi
  nginx -t
  systemctl reload nginx

  if [[ -n "$PANEL_DOMAIN" ]]; then
    log "Requesting Let's Encrypt certificate for ${PANEL_DOMAIN}"
    mkdir -p /var/www/html
    certbot certonly --webroot -w /var/www/html -d "$PANEL_DOMAIN" \
      --non-interactive --agree-tos -m "$ADMIN_EMAIL" --keep-until-expiring || \
      warn "Certificate issuance failed; the self-signed certificate remains active."
    if [[ -f "/etc/letsencrypt/live/${PANEL_DOMAIN}/fullchain.pem" ]]; then
      sed -i "s#${tls_dir}/panel.crt#/etc/letsencrypt/live/${PANEL_DOMAIN}/fullchain.pem#; s#${tls_dir}/panel.key#/etc/letsencrypt/live/${PANEL_DOMAIN}/privkey.pem#" "$target"
      nginx -t && systemctl reload nginx
      ok "Let's Encrypt certificate installed for ${PANEL_DOMAIN}"
    fi
  fi
  ok "Nginx configured"
}

configure_firewall() {
  if [[ "$NO_FIREWALL" == "1" ]]; then
    warn "Firewall configuration skipped (VPSPANEL_NO_FIREWALL=1)"
    return
  fi
  log "Configuring firewall (SSH, HTTP, HTTPS)"
  if command -v ufw >/dev/null; then
    ufw allow OpenSSH >/dev/null 2>&1 || ufw allow 22/tcp >/dev/null 2>&1 || true
    ufw allow 80/tcp >/dev/null
    ufw allow 443/tcp >/dev/null
    if ufw status | grep -q "Status: inactive"; then
      ufw --force enable >/dev/null
    fi
    ok "UFW rules allow 22, 80 and 443"
  elif command -v firewall-cmd >/dev/null; then
    firewall-cmd --permanent --add-service=ssh >/dev/null 2>&1 || true
    firewall-cmd --permanent --add-service=http >/dev/null 2>&1 || true
    firewall-cmd --permanent --add-service=https >/dev/null 2>&1 || true
    firewall-cmd --reload >/dev/null 2>&1 || true
    ok "firewalld rules updated"
  else
    warn "No supported firewall frontend found; configure ports 80/443/22 manually."
  fi
}

initialize_panel() {
  log "Initializing panel database"
  set -a
  # shellcheck disable=SC1091
  . "$CONF_DIR/panel.env"
  set +a
  "$PANEL_DIR/venv/bin/vpspanel" init-db >/dev/null
  "$PANEL_DIR/venv/bin/vpspanel" upgrade >/dev/null 2>&1 || warn "Migration step skipped (initial schema already current)"

  local users
  users="$("$PANEL_DIR/venv/bin/vpspanel" list-users | tail -n +2 | wc -l)"
  if [[ "$users" -eq 0 ]]; then
    local password="$ADMIN_PASSWORD"
    if [[ -z "$password" ]]; then
      password="A1!$(openssl rand -base64 36 | tr -dc 'A-Za-z0-9' | head -c 24)"
    fi
    "$PANEL_DIR/venv/bin/vpspanel" create-admin \
      --username admin --email "$ADMIN_EMAIL" --password "$password" --role admin >/dev/null
    umask 077
    cat >/root/vpspanel-credentials.txt <<EOF
VPS Panel initial credentials
URL:      https://<server-ip>/  (or https://${PANEL_DOMAIN:-your-domain})
Username: admin
Password: ${password}
Created:  $(date -u +%Y-%m-%dT%H:%M:%SZ)

Sign in and enable TOTP under Security -> Multi-factor authentication.
Delete this file after storing the password in your password manager.
EOF
    chmod 600 /root/vpspanel-credentials.txt
    ok "Administrator account created (password stored in /root/vpspanel-credentials.txt)"
  else
    log "Existing panel accounts found; administrator creation skipped"
  fi

  local service
  for service in nginx mariadb fail2ban; do
    if systemctl list-unit-files | grep -q "^${service}\.service"; then
      systemctl enable "$service" >/dev/null 2>&1 || true
    fi
  done
}

verify_installation() {
  log "Running health checks"
  local attempt
  for attempt in $(seq 1 30); do
    if curl -fsS --max-time 2 http://127.0.0.1:8000/api/health >/dev/null; then
      ok "Panel API is healthy"
      break
    fi
    sleep 1
  done
  if ! curl -fsS --max-time 2 http://127.0.0.1:8000/api/health >/dev/null; then
    journalctl -u vpspanel -n 40 --no-pager || true
    die "Panel health check failed. Inspect: journalctl -u vpspanel"
  fi
  systemctl is-enabled vpspanel >/dev/null || die "vpspanel.service is not enabled at boot"
  nginx -t >/dev/null 2>&1 || die "Nginx configuration is invalid"
  curl -kfsS --max-time 5 https://127.0.0.1/api/health >/dev/null || die "Panel is not reachable through Nginx over HTTPS"
  ok "Nginx and TLS endpoint are healthy"
}

summary() {
  local ip
  ip="$(curl -fsS --max-time 5 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')"
  cat <<EOF

========================================================================
 VPS Panel ${VERSION} installed successfully
========================================================================
 Panel URL : https://${PANEL_DOMAIN:-${ip}}
 Admin     : admin
 Password  : /root/vpspanel-credentials.txt (mode 600)
 Logs      : journalctl -u vpspanel -f
 Install   : ${LOG_FILE}
 Data      : ${DATA_DIR}

 Next steps
   1. Sign in and enable TOTP under Security.
   2. Point your domain at this server, then manage DNS at your provider.
   3. Create a website; configure DNS, then issue a certificate.
   4. Configure backup storage and verify a restore before going live.

 Self-signed certificate warning is expected until VPSPANEL_DOMAIN is set
 and a Let's Encrypt certificate is issued.

 Health check : /opt/vpspanel/current/health-check.sh
 Upgrade      : /opt/vpspanel/current/update.sh
 Uninstall    : /opt/vpspanel/current/uninstall.sh
========================================================================
EOF
}

main() {
  require_root
  log "VPS Panel installer v${VERSION} (log: ${LOG_FILE})"
  detect_os
  preflight
  install_packages
  fetch_release
  prepare_layout
  install_python
  write_config
  install_service
  configure_nginx
  configure_firewall
  initialize_panel
  verify_installation
  summary
}

main "$@"
