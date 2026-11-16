# REST API

Interactive OpenAPI documentation is served at:

- `https://your-panel/api/docs` (Swagger UI)
- `https://your-panel/api/openapi.json` (schema)

All endpoints are under `/api`. Responses are JSON. Timestamps are ISO-8601
naive UTC. The panel never returns secrets except database credentials on
explicit request and newly created API tokens.

## Authentication

### Session (browser)

1. `POST /api/auth/login` with username/email, password and optional TOTP.
2. The response sets an HttpOnly, SameSite=Lax cookie and returns a CSRF token.
3. Send `X-CSRF-Token: <token>` on every non-GET request.

### API token (automation)

Create a token in **Settings → API tokens** or with the CLI:

```bash
vpspanel create-token --username admin --name deploy --scopes read,write --days 30
```

Use it as a bearer token:

```bash
curl -H "Authorization: Bearer vpsp_..." https://panel.example.com/api/websites
```

Tokens are stored as SHA-256 hashes, can be scoped `read` or `read,write`,
expire optionally, and can be revoked. Write tokens inherit the owner's role;
viewer-owned write tokens cannot mutate anything.

## Errors

```json
{ "detail": "Path traversal is not allowed" }
```

| Status | Meaning |
| --- | --- |
| 400 | Validation/domain error (message is safe to show) |
| 401 | Missing/expired session or token |
| 403 | Role, ownership, CSRF or scope failure |
| 404 | Resource not found or not visible to caller |
| 409 | Conflict (duplicate domain, locked file) |
| 422 | Pydantic validation failure (`detail` is a list) |
| 423 | Account temporarily locked |
| 429 | Rate limited |

## Endpoint summary

### Authentication and account

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/setup` | First-run admin creation (setup token, once only) |
| POST | `/api/auth/login` | Password (+TOTP) login |
| POST | `/api/auth/logout` | End session |
| GET | `/api/auth/me` | Current user, CSRF token, capabilities |
| POST | `/api/auth/password` | Change own password |
| POST | `/api/auth/totp/setup` | Generate TOTP secret |
| POST | `/api/auth/totp/enable` | Confirm TOTP |
| POST | `/api/auth/totp/disable` | Remove TOTP (password required) |
| GET/DELETE | `/api/auth/sessions[/{id}]` | List/revoke own sessions |
| GET | `/api/auth/audit` | Own audit entries |

### Users (admin)

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/api/users` | List/create accounts |
| PATCH/DELETE | `/api/users/{id}` | Update role/status, delete |
| POST | `/api/users/{id}/password` | Reset password |
| GET | `/api/users/{id}/sessions` | List that user's sessions |

### Tokens

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/api/tokens` | List/create own tokens |
| DELETE | `/api/tokens/{id}` | Revoke |

### Websites and domains

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/api/websites` | List (scoped by ownership) / create |
| GET/PATCH/DELETE | `/api/websites/{id}` | Read/update/delete (`?confirm=<slug>`) |
| POST | `/api/websites/{id}/status` | `{"status":"active|suspended"}` |
| GET | `/api/websites/{id}/config` | Generated Nginx + PHP-FPM config |
| POST | `/api/websites/{id}/apply` | Validate and apply to Nginx |
| GET | `/api/websites/{id}/logs` | `?kind=access|error&lines=200` |
| GET | `/api/websites/{id}/usage` | Disk usage of document root |
| POST | `/api/websites/{id}/domains` | Attach domain/subdomain |
| DELETE | `/api/websites/{id}/domains/{domainId}` | Remove mapping |
| GET | `/api/domains` | List visible mappings |
| PATCH | `/api/domains/{id}` | www/HTTPS redirect flags |
| POST | `/api/domains/{id}/dns-check` | Resolve and compare to server IP |
| GET | `/api/dns/check?name=` | Validate a name before adding |

### Files (jailed to the site root)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/websites/{id}/files?path=` | List directory |
| GET | `/api/websites/{id}/files/read?path=` | Read text file |
| PUT | `/api/websites/{id}/files/content` | Write text file |
| POST | `/api/websites/{id}/files/upload` | Multipart `file`, `path` |
| GET | `/api/websites/{id}/files/download?path=` | Download |
| POST | `/api/websites/{id}/files/mkdir` | Create directory |
| POST | `/api/websites/{id}/files/rename` | Rename |
| POST | `/api/websites/{id}/files/delete` | Delete (`recursive` for dirs) |
| POST | `/api/websites/{id}/files/copy` / `move` | Copy/move |
| POST | `/api/websites/{id}/files/chmod` | Octal mode 000–777 |
| POST | `/api/websites/{id}/files/zip` | Create ZIP |
| POST | `/api/websites/{id}/files/extract` | Safe ZIP/TAR extraction |
| GET | `/api/websites/{id}/files/search?q=` | Filename search |

### Databases

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/databases` | List visible databases |
| GET | `/api/databases/engines` | Engine availability and reasons |
| POST | `/api/databases` | Create database + user |
| DELETE | `/api/databases/{id}` | Drop database and user |
| GET | `/api/databases/{id}/credentials` | Reveal credentials (no-store) |
| POST | `/api/databases/{id}/password` | Reset password (returns once) |
| GET | `/api/databases/{id}/export` | Download dump |
| POST | `/api/databases/{id}/import` | Multipart dump import |

### Certificates

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/certificates` | List visible certificates |
| GET | `/api/websites/{id}/ssl/prerequisites` | DNS/certbot checks |
| POST | `/api/websites/{id}/ssl/issue` | Let's Encrypt (HTTP-01) |
| POST | `/api/websites/{id}/ssl/manual` | Import PEM pair |
| POST | `/api/certificates/{id}/refresh` | Re-read expiry/status |
| POST | `/api/certificates/{id}/revoke` | Revoke and disable HTTPS |

### Backups

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/api/backups` | List/create (`kind`: site, database, panel) |
| POST | `/api/backups/{id}/verify` | Decrypt + checksum + manifest |
| POST | `/api/backups/{id}/restore` | Verified restore with safety copy |
| GET | `/api/backups/{id}/download` | Encrypted archive |
| DELETE | `/api/backups/{id}` | Delete archive and record |
| GET/PUT | `/api/backups/settings/schedule` | Schedule and retention |
| GET/PUT | `/api/backups/settings/storage` | Local/S3/SFTP credentials |

### Applications

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/apps` | Catalog with availability |
| POST | `/api/websites/{id}/apps/install` | `{"app":"wordpress","allow_third_party":false}` |

### Monitoring and server

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/monitoring/overview` | Host, CPU, memory, disk, network |
| GET | `/api/monitoring/history?limit=` | Metric samples |
| GET | `/api/monitoring/processes` | Top processes (operator+) |
| GET | `/api/monitoring/services` | Allowlisted systemd states |
| POST | `/api/monitoring/services/{unit}/{action}` | start/stop/restart/reload |
| GET | `/api/monitoring/logs` | journalctl / panel log |
| GET | `/api/monitoring/updates` | Pending package updates |
| GET/POST | `/api/monitoring/cron` | Panel-managed cron entries |
| POST | `/api/monitoring/cron/apply` | Install `/etc/cron.d/vpspanel-cron` |
| DELETE | `/api/monitoring/cron/{id}` | Delete entry |

### Dashboard, security, logs, settings

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/dashboard` | Aggregated dashboard payload |
| GET | `/api/security/overview` | Posture, Fail2ban/UFW/SSH, sessions |
| GET | `/api/logs/audit` | Audit trail (`q`, `action`, paging) |
| GET | `/api/logs/events` | System events |
| GET/PUT | `/api/settings` | Panel settings |
| GET | `/api/health` | Public health/version |

## Examples

Create a website and deploy a static scaffold:

```bash
TOKEN="vpsp_..."
H=(-H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json")

SITE=$(curl -s "${H[@]}" -d '{"name":"Docs","domain":"docs.example.com","runtime":"static"}' \
  https://panel.example.com/api/websites)
ID=$(echo "$SITE" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')

curl -s "${H[@]}" -d '{"app":"static"}' \
  https://panel.example.com/api/websites/$ID/apps/install

curl -s "${H[@]}" -X POST https://panel.example.com/api/websites/$ID/apply
```

Create and verify a backup:

```bash
B=$(curl -s "${H[@]}" -d "{\"kind\":\"site\",\"target_id\":$ID}" \
  https://panel.example.com/api/backups)
BID=$(echo "$B" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
curl -s "${H[@]}" -X POST https://panel.example.com/api/backups/$BID/verify
```

## Notes and limitations

- Domain mappings are not authoritative DNS. Use your DNS provider for A/AAAA/
  CNAME/MX/TXT/CAA records; the API validates resolution only.
- Email endpoints do not exist in v1.
- Panel metadata backups cannot be restored over HTTP; use `restore-panel.sh`.
- File and database operations are synchronous; large dumps/uploads are bounded
  by configured limits (512 MB upload default).
