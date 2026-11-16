# Contributing

Thanks for helping build VPS Panel. This project values correctness, security and
honest scope over feature volume.

## Ground rules

1. **No placeholder functionality.** If a feature is not implemented, it must be
   marked unavailable in the UI and documented. No decorative buttons.
2. **No arbitrary command execution.** System changes go through
   `backend/panel/privileged.py` as named, validated operations.
3. **Validate on the server.** Never trust paths, names, domains, ports or modes
   from the browser.
4. **Tests accompany behavior.** Security-sensitive changes require failure-path
   tests (traversal, CSRF, permissions, tampering, rollback).
5. **Never commit secrets**, production configs, keys, database dumps or backups.
6. Prefer editing existing modules over new dependencies.

## Development setup

```bash
git clone https://github.com/vps-panel/vps-panel
cd vps-panel

python -m venv .venv
.venv/bin/pip install -e "backend[dev]"
cd backend
PANEL_ENVIRONMENT=development PANEL_DATA_DIR=./data ../.venv/bin/vpspanel init-db
PANEL_ENVIRONMENT=development PANEL_DATA_DIR=./data ../.venv/bin/vpspanel create-admin \
  --username admin --email admin@example.com --password 'CorrectHorseBattery9!'
PANEL_DISABLE_SCHEDULER=1 PANEL_ENVIRONMENT=development PANEL_DATA_DIR=./data \
  ../.venv/bin/uvicorn panel.main:app --reload --port 8000
```

Frontend:

```bash
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173 (proxies /api to :8000)
npm run build      # typecheck + production build
```

## Checks before opening a pull request

```bash
cd backend && ../.venv/bin/python -m pytest -q
cd frontend && npm run build
for s in install.sh uninstall.sh update.sh backup-panel.sh restore-panel.sh health-check.sh; do bash -n "$s"; done
ruff check backend --select E9,F63,F7,F82
```

CI runs the same checks plus a secret scan.

## Backend conventions

- Python 3.12, full type hints, FastAPI dependencies for auth.
- Services in `panel/services/` should not import FastAPI routers.
- Every mutation writes an audit entry with actor, target, IP and outcome.
- Raise domain errors (`WebsiteError`, `BackupError`, …) and translate them to
  HTTP errors in the router.
- Timestamps are naive UTC (`models.utcnow`).
- Secrets at rest use `security.encrypt_secret`; API tokens and sessions are
  stored as SHA-256 digests.
- Keep `print` out of request paths; use logging.

## Frontend conventions

- TypeScript strict; no `any` unless unavoidable and commented.
- API access goes through `src/lib/api.ts` (adds CSRF header, handles 401).
- Destructive actions use `useConfirm`; feedback uses `useToast`.
- Keep components responsive and keyboard accessible; do not hide focus styles.
- Dark and light modes must both be checked for new UI. Do not use hardcoded
  colors that ignore the theme.
- No fake data: dashboards and tables must render API values or explicit empty
  states.

## Adding a module

1. Add models + Alembic migration.
2. Implement a service with validation and explicit errors.
3. Add router endpoints with role dependencies and audit logging.
4. Add tests (success + failure paths).
5. Add UI page, navigation entry, types and API calls.
6. Document behavior and limitations.
7. Mark it unavailable if it cannot be completed safely — do not mock it.

## Security changes

Explain the threat being mitigated, the attack path before/after, and include a
test that fails on the old behavior. Do not weaken CSP, CSRF, cookie flags,
path jails or validation for convenience.

## Commit and PR style

- Small, focused commits with imperative subjects.
- PR description: problem, approach, tests run, screenshots for UI changes,
  known limitations.
- Do not bump versions or edit the changelog unless releasing.

## License

By contributing you agree that your work is licensed under the MIT license.
