#!/usr/bin/env bash
# Back up the panel itself: data directory (database, websites, backups, keys),
# configuration, Nginx panel config and systemd unit.
#
# The archive contains the panel encryption keys. It is therefore created with
# mode 0600 and should be stored on encrypted, access-controlled media.

set -Eeuo pipefail

PANEL_DIR="${PANEL_DIR:-/opt/vpspanel}"
DATA_DIR="${PANEL_DATA_DIR:-/var/lib/vpspanel}"
CONF_DIR="${PANEL_CONF_DIR:-/etc/vpspanel}"
OUT_DIR="${PANEL_BACKUP_DIR:-/var/backups/vpspanel}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
ARCHIVE="${OUT_DIR}/vpspanel-${STAMP}.tar.gz"

[[ "${EUID}" -eq 0 ]] || { echo "Run as root" >&2; exit 1; }
[[ -d "$DATA_DIR" ]] || { echo "Data directory not found: $DATA_DIR" >&2; exit 1; }

mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"

echo "[backup] Creating ${ARCHIVE}"
tar --create --gzip --absolute-names --file "$ARCHIVE" \
  --warning=no-file-changed \
  --exclude="${DATA_DIR}/staging" \
  --exclude="${DATA_DIR}/tmp" \
  --exclude="${DATA_DIR}/panel.db-wal" \
  --exclude="${DATA_DIR}/panel.db-shm" \
  "$DATA_DIR" \
  "$CONF_DIR" \
  /etc/nginx/sites-available/vpspanel.conf \
  /etc/nginx/sites-enabled/vpspanel.conf \
  /etc/systemd/system/vpspanel.service \
  "$PANEL_DIR/current/backend/pyproject.toml" \
  2>/dev/null || true

chmod 600 "$ARCHIVE"
sha256sum "$ARCHIVE" > "${ARCHIVE}.sha256"
echo "[backup] Checksum: $(cut -d' ' -f1 "${ARCHIVE}.sha256")"

# Retention: keep the 14 most recent panel backups.
mapfile -t old < <(ls -1t "${OUT_DIR}"/vpspanel-*.tar.gz 2>/dev/null | tail -n +15 || true)
if [[ "${#old[@]}" -gt 0 ]]; then
  printf '[backup] Removing %s old panel archive(s)\n' "${#old[@]}"
  printf '%s\n' "${old[@]}" | xargs -r rm -f
fi

echo "[backup] Done."
echo "Restore with: $PANEL_DIR/current/restore-panel.sh ${ARCHIVE}"
echo "IMPORTANT: this archive contains encryption keys. Store it encrypted and offline."
