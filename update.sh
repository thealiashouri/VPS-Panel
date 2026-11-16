#!/usr/bin/env bash
# Safely upgrade VPS Panel to a verified release, with automatic rollback.

set -Eeuo pipefail

REPO="${VPSPANEL_REPO:-vps-panel/vps-panel}"
VERSION="${1:-${VPSPANEL_VERSION:-}}"
PANEL_DIR="/opt/vpspanel"
DATA_DIR="/var/lib/vpspanel"
CONF_DIR="/etc/vpspanel"
LOG_FILE="/var/log/vpspanel-update.log"
WORKDIR=""

log()  { printf '\033[1;34m[update]\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m[ open ]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[fail]\033[0m %s\n' "$*" >&2; exit 1; }

cleanup() { [[ -n "$WORKDIR" && -d "$WORKDIR" ]] && rm -rf "$WORKDIR"; }
trap cleanup EXIT
mkdir -p "$(dirname "$LOG_FILE")"
exec > >(tee -a "$LOG_FILE") 2>&1

[[ "${EUID}" -eq 0 ]] || die "Run as root"
[[ -n "$VERSION" ]] || die "Usage: $0 <version>   (for example: $0 1.1.0)"
[[ -L "$PANEL_DIR/current" ]] || die "VPS Panel is not installed at ${PANEL_DIR}"

CURRENT_RELEASE="$(readlink -f "$PANEL_DIR/current")"
log "Current release: ${CURRENT_RELEASE}"
log "Target version: v${VERSION}"

backup_state() {
  local dir="/var/backups/vpspanel/pre-update-$(date +%Y%m%d%H%M%S)"
  mkdir -p "$dir"
  chmod 700 "$dir"
  log "Creating pre-update safety backup in ${dir}"
  if [[ -f "$DATA_DIR/panel.db" ]]; then
    cp "$DATA_DIR/panel.db" "$dir/panel.db"
  fi
  cp -a "$CONF_DIR" "$dir/config" 2>/dev/null || true
  echo "$dir"
}

SAFETY_DIR="$(backup_state)"

WORKDIR="$(mktemp -d /tmp/vpspanel-update.XXXXXX)"
ARCHIVE="vpspanel-${VERSION}.tar.gz"
BASE="https://github.com/${REPO}/releases/download/v${VERSION}"
log "Downloading release artifact and checksum"
curl -fsSL --retry 3 -o "$WORKDIR/$ARCHIVE" "${BASE}/${ARCHIVE}" || die "Release v${VERSION} not found"
curl -fsSL --retry 3 -o "$WORKDIR/$ARCHIVE.sha256" "${BASE}/${ARCHIVE}.sha256" || die "Checksum missing; refusing unverified code"
( cd "$WORKDIR" && sha256sum -c "$ARCHIVE.sha256" ) || die "Checksum verification failed"
mkdir -p "$WORKDIR/extract"
tar -xzf "$WORKDIR/$ARCHIVE" -C "$WORKDIR/extract"
SRC="$(find "$WORKDIR/extract" -mindepth 1 -maxdepth 1 -type d | head -n1)"
[[ -n "$SRC" && -d "$SRC/backend" ]] || die "Malformed release artifact"

NEW_RELEASE="${PANEL_DIR}/releases/v${VERSION}"
[[ -e "$NEW_RELEASE" ]] && NEW_RELEASE="${NEW_RELEASE}-$(date +%Y%m%d%H%M%S)"
mkdir -p "$NEW_RELEASE"
rsync -a "$SRC/" "$NEW_RELEASE/"
chmod +x "$NEW_RELEASE"/*.sh 2>/dev/null || true

rollback() {
  printf '\033[1;31m[fail]\033[0m Upgrade failed. Rolling back to %s\n' "$CURRENT_RELEASE" >&2
  ln -sfn "$CURRENT_RELEASE" "$PANEL_DIR/current"
  if [[ -f "$SAFETY_DIR/panel.db" && -f "$DATA_DIR/panel.db" ]]; then
    cp "$DATA_DIR/panel.db" "$SAFETY_DIR/panel.db.failed-upgrade" 2>/dev/null || true
    cp "$SAFETY_DIR/panel.db" "$DATA_DIR/panel.db"
  fi
  systemctl restart vpspanel || true
  printf 'Rolled back. Safety copy: %s\n' "$SAFETY_DIR" >&2
  exit 1
}
trap rollback ERR

log "Installing Python dependencies for v${VERSION}"
"$PANEL_DIR/venv/bin/pip" install --quiet "$NEW_RELEASE/backend[mysql,postgres,s3,sftp]" || \
  "$PANEL_DIR/venv/bin/pip" install --quiet "$NEW_RELEASE/backend"

log "Applying database migrations"
ln -sfn "$NEW_RELEASE" "$PANEL_DIR/current"
set -a
# shellcheck disable=SC1091
. "$CONF_DIR/panel.env"
set +a
"$PANEL_DIR/venv/bin/vpspanel" upgrade

if [[ -f "$NEW_RELEASE/deploy/systemd/vpspanel.service" ]]; then
  install -m 0644 "$NEW_RELEASE/deploy/systemd/vpspanel.service" /etc/systemd/system/vpspanel.service
  systemctl daemon-reload
fi

log "Restarting the panel"
systemctl restart vpspanel
healthy=0
for _ in $(seq 1 30); do
  if curl -fsS --max-time 2 http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    healthy=1
    break
  fi
  sleep 1
done
[[ "$healthy" -eq 1 ]] || rollback
systemctl is-active --quiet vpspanel || rollback

trap - ERR
ok "Upgraded to v${VERSION}"
printf 'Release directory : %s\n' "$NEW_RELEASE"
printf 'Pre-update backup : %s\n' "$SAFETY_DIR"
printf 'Update log        : %s\n' "$LOG_FILE"
