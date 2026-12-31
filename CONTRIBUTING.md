# Contributing to Sentinel Markets AI

Thank you for contributing to `sentinel-markets-ai`.

## Monorepo Structure

```text
apps/
  api/          FastAPI backend (REST API, auth, paper trading runtime & reporting)
  bot/          Telegram bot (aiogram 3)
  worker/       Background paper pilot scheduler worker
  web/          Next.js web dashboard (App Router, React, TypeScript)
  mobile/       Android client shell (Kotlin / Gradle)
packages/
  agents/       sentinel_agents — strategy lab & agent orchestration
  data_providers/  sentinel_data — market data providers (CoinGecko, Twelve Data, Finnhub, Kraken)
  shared/       sentinel_shared — shared utilities & disclaimers
scripts/        Runners, Docker entrypoints, and boundary checks (check_client_boundary.py)
docs/           Canonical architecture docs and pre-registered research notes
```

## Non-Negotiable Invariant: PAPER-Only Execution

This repository is strictly **PAPER-only** (`real_orders_enabled` is always `false`).
- Do **not** add live broker/exchange order execution paths.
- Preserve fail-closed market data freshness/spread gates and payment `503` safeguards.
- Keep `apps/web/` and `apps/mobile/` strictly untrusted: no secrets, no direct external provider calls, and no dangerous DOM/eval sinks.

See [`docs/architecture/CANONICAL_ARCHITECTURE.md`](docs/architecture/CANONICAL_ARCHITECTURE.md) and [`SECURITY.md`](SECURITY.md) for details.

## Local Setup

### Backend / Python Workspace (Python 3.12+ & `uv`)
```bash
uv sync --dev --no-install-project
```

### Web Dashboard (Node.js 22+)
```bash
npm --prefix apps/web ci
```

## Quality Checks

Run the relevant checks locally before opening a pull request (matching `.github/workflows/ci.yml`):

### Backend & Shared Checks
```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy apps/api apps/bot apps/worker packages
uvx bandit -r apps packages -ll -x '**/tests/*'
python3 scripts/check_client_boundary.py
uv run pytest
```

### Web Checks
```bash
npm --prefix apps/web run typecheck
npm --prefix apps/web run test:unit
npm --prefix apps/web run build
```

### Android Checks (when modifying `apps/mobile/`)
```bash
gradle -p apps/mobile :app:testDebugUnitTest :app:assembleDebug --stacktrace
```

### Pre-commit Hooks (optional)
```bash
pre-commit install
pre-commit run --all-files
```

## Pull Request Expectations

1. **Branch from `main`**: Keep changes focused and reviewable; do not push directly to `main`.
2. **Add or update tests**: Every bug fix or behavioral change should include targeted regression tests.
3. **Preserve invariants**: Never relax `scripts/check_client_boundary.py`, `docs/architecture/canonical-boundaries.json`, fail-closed gates, or PAPER-only assertions without an explicit architectural review.
4. **No secrets or generated artifacts**: Do not commit `.env` files, credentials, or stale scan outputs.
5. **CI green**: Ensure formatting, linting, typing, Bandit, client boundary, unit tests, and builds pass.
