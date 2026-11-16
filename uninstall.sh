#!/usr/bin/env bash
# VPS Panel uninstaller.
# Default: stops and removes the panel service and code, keeping /var/lib/vpspanel.
# --purge: additionally removes all panel data, secrets and backups (requires typing PURGE).

set -Eeuo pipefail

PANEL_DIR="/opt/vpspanel"
DATA_DIR="/var/lib/vpspanel"
CONF_DIR="/etc/vpspanel"
PURGE=0
ASSUME_YES=0

for arg in "$@"; do
  case "$arg" in
    --purge) PURGE=1 ;;
    --yes) ASSUME_YES=1 ;;
    -h|--help)
      echo "Usage: $0 [--purge] [--yes]"
      echo "  --purge  Also delete ${DATA_DIR} (websites, databases, backups and secrets)"
      exit 0
      ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

[[ "${EUID}" -eq 0 ]] || { echo "Run as root" >&2; exit 1; }

if [[ "$ASSUME_YES" -ne 1 ]]; then
  read -r -p "Stop and remove VPS Panel? [y/N] " answer
  [[ "$answer" =~ ^[Yy]$ ]] || { echo "Aborted"; exit 0; }
fi

echo "[vpspanel] Stopping service"
systemctl disable --now vpspanel 2>/dev/null || true
rm -f /etc/systemd/system/vpspanel.service
systemctl daemon-reload

echo "[vpspanel] Removing Nginx panel configuration (backup kept)"
for conf in /etc/nginx/sites-available/vpspanel.conf /etc/nginx/sites-enabled/vpspanel.conf /etc/nginx/conf.d/vpspanel.conf; do
  if [[ -f "$conf" || -L "$conf" ]]; then
    cp -a "$conf" "${conf}.removed.$(date +%Y%m%d%H%M%S)" 2>/dev/null || true
    rm -f "$conf"
  fi
done
nginx -t >/dev/null 2>&1 && systemctl reload nginx || echo "[warn] Nginx not reloaded (configuration may be missing)"

echo "[vpspanel] Removing application code and Python environment"
rm -rf "$PANEL_DIR"

if [[ "$PURGE" -eq 1 ]]; then
  echo
  echo "This permanently deletes:"
  echo "  - all panel data and the panel database (${DATA_DIR})"
  echo "  - every website document root"
  echo "  - panel-managed databases (MariaDB/PostgreSQL data is NOT dropped)"
  echo "  - encrypted backups and the encryption keys needed to read them"
  echo "  - configuration and TLS material (${CONF_DIR})"
  echo
  if [[ "$ASSUME_YES" -ne 1 ]]; then
    read -r -p "Type PURGE to confirm: " confirm
    [[ "$confirm" == "PURGE" ]] || { echo "Purge cancelled; data kept."; exit 0; }
  fi
  rm -rf "$DATA_DIR" "$CONF_DIR"
  rm -f /root/vpspanel-credentials.txt
  echo "[vpspanel] Data purged."
else
  echo "[vpspanel] Data preserved in ${DATA_DIR} and ${CONF_DIR}."
  echo "Run '$0 --purge' to delete it as well."
fi
