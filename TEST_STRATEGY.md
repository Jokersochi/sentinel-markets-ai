# Sentinel Markets AI — test strategy

## Release gate

Run from the repository root on Windows:

```powershell
py -m ruff format --check --no-cache .
py -m ruff check --no-cache .
py -m mypy apps/api apps/bot apps/worker packages --no-incremental
py -m pytest
py -m pip_audit .
```

Run from `apps/web` while the local API and dashboard are available:

```powershell
npm run lint
npm run build
$env:E2E_OWNER_EMAIL='owner@localhost'
$env:E2E_OWNER_PASSWORD='<local owner password>'
npm run test:e2e
npm audit --audit-level=high
```

## Verified baseline — 2026-08-12

- Python: **176 passed**; Ruff and strict mypy clean.
- Web: strict TypeScript and Next.js production build pass.
- Browser: desktop Chrome and Pixel 7 owner-login/dashboard/axe flow pass; desktop warm-load
  performance budget is below 5 seconds.
- Dependency audit: pip-audit and npm audit report zero known vulnerabilities.
- Paper coverage: execution 93% lines / 80.56% branches; risk 100% / 100%; ledger 95% / 100%.

## Critical behavior covered

- Exact `$99.99/$100` daily-stop and `$149.99/$150` drawdown boundaries.
- `$200` position allowed, `$200.01` and fourth position rejected.
- Reduce-only SELL after stops; no short, leverage or non-PAPER execution mode.
- Server quote validation, stale/unavailable data rejection and order idempotency conflicts.
- Atomic order/fill/FIFO/ledger/reconciliation and rollback on ledger failure.
- Winning, losing and zero-cost FIFO round trips, virtual commission and slippage.
- Owner JWT 401/403 behavior, internal pilot token and worker idempotency.
- Fail-closed Price/News/Macro/Risk/Synthesis evidence: missing, demo or stale data is HOLD.
- PostgreSQL/SQLite Alembic upgrade/downgrade smoke and immutable audit triggers.
- Desktop/mobile WCAG axe scan, keyboard-accessible responsive position table and PAPER-only UI.

Docker image builds remain an environment gate when Docker Desktop is unavailable. Compose parsing
is still checked, but a successful `docker compose config` is not a substitute for image/runtime
verification.
