#!/usr/bin/env bash
# Health check for a VPS Panel installation. Exit code 0 means healthy.

set -uo pipefail

PANEL_DIR="${PANEL_DIR:-/opt/vpspanel}"
DATA_DIR="${PANEL_DATA_DIR:-/var/lib/vpspanel}"
CONF_DIR="${PANEL_CONF_DIR:-/etc/vpspanel}"
FAILED=0

check() {
  local label="$1" status="$2" detail="${3:-}"
  if [[ "$status" -eq 0 ]]; then
    printf '  [ ok ] %-32s %s\n' "$label" "$detail"
  else
    printf '  [FAIL] %-32s %s\n' "$label" "$detail"
    FAILED=$((FAILED + 1))
  fi
}

echo "VPS Panel health check — $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo

systemctl is-active --quiet vpspanel
check "systemd service" $? "$(systemctl is-active vpspanel 2>/dev/null)"

systemctl is-enabled --quiet vpspanel
check "enabled at boot" $? "$(systemctl is-enabled vpspanel 2>/dev/null)"

if curl -fsS --max-time 3 http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
  check "API health endpoint" 0 "http://127.0.0.1:8000/api/health"
else
  check "API health endpoint" 1 "not responding"
fi

if curl -kfsS --max-time 5 https://127.0.0.1/api/health >/dev/null 2>&1; then
  check "Nginx HTTPS proxy" 0 "https://127.0.0.1/api/health"
else
  check "Nginx HTTPS proxy" 1 "check nginx -t and TLS certificate"
fi

nginx -t >/dev/null 2>&1
check "Nginx configuration" $? "$(nginx -t 2>&1 | tail -n1)"

[[ -f "$DATA_DIR/panel.db" || -n "${PANEL_DATABASE_URL:-}" ]]
check "panel database file" $? "$DATA_DIR/panel.db"

if [[ -x "$PANEL_DIR/venv/bin/vpspanel" ]]; then
  set -a
  # shellcheck disable=SC1091
  [[ -f "$CONF_DIR/panel.env" ]] && . "$CONF_DIR/panel.env"
  set +a
  report="$("$PANEL_DIR/venv/bin/vpspanel" health 2>/dev/null)"
  code=$?
  check "panel self-report" "$code" "$(echo "$report" | tr -d '\n' | cut -c1-120)"
else
  check "panel CLI" 1 "missing $PANEL_DIR/venv/bin/vpspanel"
fi

free_mb="$(df -Pm "$DATA_DIR" | awk 'NR==2 {print $4}')"
if [[ "${free_mb:-0}" -gt 1024 ]]; then
  check "free disk space" 0 "${free_mb} MB available"
else
  check "free disk space" 1 "only ${free_mb:-0} MB available"
fi

for key in "$DATA_DIR/secrets/panel.key" "$DATA_DIR/secrets/backup.key"; do
  if [[ -f "$key" ]]; then
    mode="$(stat -c '%a' "$key")"
    [[ "$mode" == "600" ]]
    check "key permissions: $(basename "$key")" $? "mode $mode"
  else
    check "key permissions: $(basename "$key")" 1 "missing"
  fi
done

if command -v ufw >/dev/null; then
  ufw status | grep -q "Status: active"
  check "firewall active" $? "$(ufw status | head -n1)"
fi

echo
if [[ "$FAILED" -eq 0 ]]; then
  echo "Result: healthy"
  exit 0
fi
echo "Result: ${FAILED} check(s) failed. See TROUBLESHOOTING.md and journalctl -u vpspanel."
exit 1
