#!/usr/bin/env bash
# Restore a panel backup created by backup-panel.sh.
# The service is stopped, current state is snapshotted, and the archive is
# extracted into a staging directory before any file is replaced.

set -Eeuo pipefail

PANEL_DIR="${PANEL_DIR:-/opt/vpspanel}"
DATA_DIR="${PANEL_DATA_DIR:-/var/lib/vpspanel}"
CONF_DIR="${PANEL_CONF_DIR:-/etc/vpspanel}"
ARCHIVE="${1:-}"
ASSUME_YES=0
[[ "${2:-}" == "--yes" ]] && ASSUME_YES=1
WORKDIR=""

log()  { printf '\033[1;34m[restore]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[fail]\033[0m %s\n' "$*" >&2; exit 1; }
cleanup() { [[ -n "$WORKDIR" && -d "$WORKDIR" ]] && rm -rf "$WORKDIR"; }
trap cleanup EXIT

[[ "${EUID}" -eq 0 ]] || die "Run as root"
[[ -n "$ARCHIVE" && -f "$ARCHIVE" ]] || die "Usage: $0 <archive.tar.gz> [--yes]"

if [[ -f "${ARCHIVE}.sha256" ]]; then
  log "Verifying checksum"
  ( cd "$(dirname "$ARCHIVE")" && sha256sum -c "$(basename "${ARCHIVE}.sha256")" ) || die "Checksum mismatch"
else
  log "No .sha256 file found; skipping checksum verification"
fi

WORKDIR="$(mktemp -d /tmp/vpspanel-restore.XXXXXX)"
log "Extracting archive"
tar -xzf "$ARCHIVE" -C "$WORKDIR"

if [[ ! -d "${WORKDIR}${DATA_DIR}" ]]; then
  die "Archive does not contain ${DATA_DIR}; refusing to continue"
fi

if [[ "$ASSUME_YES" -ne 1 ]]; then
  echo "This restores panel data, secrets, configurations and TLS material."
  read -r -p "Continue? [y/N] " answer
  [[ "$answer" =~ ^[Yy]$ ]] || { echo "Aborted"; exit 0; }
fi

SAFETY="/var/backups/vpspanel/pre-restore-$(date +%Y%m%d%H%M%S)"
mkdir -p "$SAFETY"
chmod 700 "$SAFETY"
log "Saving current state to ${SAFETY}"
[[ -d "$DATA_DIR" ]] && cp -a "$DATA_DIR" "$SAFETY/data"
[[ -d "$CONF_DIR" ]] && cp -a "$CONF_DIR" "$SAFETY/config"

log "Stopping panel"
systemctl stop vpspanel 2>/dev/null || true

log "Restoring data and configuration"
mkdir -p "$DATA_DIR" "$CONF_DIR"
rsync -a --delete "${WORKDIR}${DATA_DIR}/" "$DATA_DIR/"
if [[ -d "${WORKDIR}${CONF_DIR}" ]]; then
  rsync -a "${WORKDIR}${CONF_DIR}/" "$CONF_DIR/"
fi
chmod 700 "$DATA_DIR" "$DATA_DIR/secrets" 2>/dev/null || true
chmod 600 "$DATA_DIR"/secrets/*.key 2>/dev/null || true
chmod 600 "$CONF_DIR/panel.env" 2>/dev/null || true

if [[ -f "${WORKDIR}/etc/nginx/sites-available/vpspanel.conf" ]]; then
  install -m 0644 "${WORKDIR}/etc/nginx/sites-available/vpspanel.conf" /etc/nginx/sites-available/vpspanel.conf
fi
if [[ -f "${WORKDIR}/etc/systemd/system/vpspanel.service" ]]; then
  install -m 0644 "${WORKDIR}/etc/systemd/system/vpspanel.service" /etc/systemd/system/vpspanel.service
  systemctl daemon-reload
fi
nginx -t >/dev/null 2>&1 && systemctl reload nginx || log "Nginx config not reloaded; check nginx -t"

log "Starting panel"
systemctl start vpspanel
healthy=0
for _ in $(seq 1 30); do
  if curl -fsS --max-time 2 http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    healthy=1
    break
  fi
  sleep 1
done

if [[ "$healthy" -ne 1 ]]; then
  echo "[fail] Panel did not become healthy. Previous state: ${SAFETY}" >&2
  journalctl -u vpspanel -n 40 --no-pager >&2 || true
  exit 1
fi

echo "[restore] Completed successfully."
echo "Safety snapshot of previous state: ${SAFETY}"
echo "Encryption keys were restored with the data; backups remain readable."
