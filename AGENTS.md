# AGENTS.md — Sentinel Markets AI

## Project

Telegram-first AI market intelligence SaaS monorepo. FastAPI API + aiogram bot + PAPER worker + Next.js web dashboard + Android client.

## Stack

- **Python 3.12+**, package manager: `uv` (use `uv run` on Linux/CI; `py -m` fallback on Windows when `uv` is not in `PATH`)
- **FastAPI** (`>=0.141.1,<1.0`) + **Starlette** (`>=1.6.0,<2.0`) (API), **aiogram 3** (bot)
- **Next.js 16** (`next ^16.4.5`, **React `^19.2.8`**) (web — uses native `fetch` in `apps/web/lib/api-client.ts`, **not** `axios`)
- **PostgreSQL 16** + **Redis 7** via Docker Compose
- **Ruff** (lint + format), **mypy** (strict, per-module overrides for 3rd-party stubs), **pytest + pytest-asyncio**, **Bandit**, **node --test**
- Alembic for DB migrations, Structlog for JSON logging, Prometheus for metrics

## Workspace Layout

```
apps/api/                 FastAPI — factory: apps/api/app/main.py → create_app(settings)
apps/bot/                 Telegram bot — entrypoint: apps/bot/bot/main.py → main()
apps/worker/              Background PAPER worker — Docker image sentinel-worker
apps/web/                 Next.js 16 dashboard — rewrites /api/* → INTERNAL_API_URL
apps/mobile/              Android client (enforced by check_client_boundary.py and android CI job)
packages/agents/          sentinel_agents — agent orchestration & paper lab
packages/data_providers/  sentinel_data — CoinGecko, TwelveData, Finnhub, Alpaca snapshot providers
packages/shared/          sentinel_shared — disclaimers, cross-cutting code
scripts/                  run_api.py, run_bot.py, entrypoint-*.sh (Docker), check_client_boundary.py
```

**Import roots** (from `pyproject.toml` `pythonpath`): `apps/api`, `apps/bot`, `packages/agents`, `packages/data_providers`, `packages/shared`. Tests live **inside** each app/package.

## Canonical Invariants

See `docs/architecture/CANONICAL_ARCHITECTURE.md`:
- **PAPER-only execution:** `real_orders_enabled` is always `false`; no live broker or exchange order routing in the paper runtime.
- **Fail-closed market data:** stale, missing, future-dated, or wide-spread quotes strictly block entries (`ConfiguredPaperQuoteProvider` must propagate real upstream timestamps, never fabricated `received_at`).
- **Fail-closed payments:** `/payments/webhook` and `/payments/create` return HTTP `503`.
- **Untrusted client boundary:** run `python3 scripts/check_client_boundary.py` (scans **both** mobile `.kt/.kts/.java/.swift` and `apps/web/` `.ts/.tsx/.js/.jsx` production files).

## Commands

Linux / CI (preferred when `uv` is available):

| What | Command |
| --- | --- |
| Install Python deps | `uv sync --dev --no-install-project` |
| Install Web deps | `npm --prefix apps/web ci` |
| Format check | `uv run ruff format --check .` |
| Lint check | `uv run ruff check .` |
| Client boundary | `python3 scripts/check_client_boundary.py` |
| Security scan | `uvx bandit -r apps packages -ll -x '**/tests/*'` |
| Type check | `uv run mypy apps/api apps/bot apps/worker packages` |
| Python tests | `uv run pytest -q` |
| Web typecheck | `npm --prefix apps/web run typecheck` |
| Web unit tests | `npm --prefix apps/web run test:unit` |
| Web build | `npm --prefix apps/web run build` |

On Windows where `uv` is not in `PATH`, substitute `py -m` for `uv run` (add `--no-cache` to ruff on OneDrive paths and `--no-incremental` to mypy if needed).

**CI order** (`.github/workflows/ci.yml`):
- `Backend`: `ruff format --check .` → `ruff check .` → `check_client_boundary.py` → `bandit -ll` → `mypy apps/api apps/bot apps/worker packages` → `pytest`
- `Web`: `npm ci` → `npm run typecheck` → `npm run test:unit` → `npm run build`
- `Android`: `gradle -p apps/mobile :app:testDebugUnitTest :app:assembleDebug`

Also available: `make lint`, `make format`, `make typecheck`, `make test`, `pre-commit run --all-files`.

## Code Conventions & Gotchas

- Line length: **100**, Ruff rules: `B`, `E`/`F`, `I`, `SIM`, `UP`
- Mypy: **strict** mode. Overrides in `pyproject.toml` for untyped third-party libs (`structlog`, `prometheus_client`, `redis`, `aiogram` + `aiogram.*`)
- `auth.py` uses `HTTPBearer(auto_error=False)` — missing token returns **401**, not 403; has per-file-ignore `B008` for `Depends()`
- Password hashing in `apps/api/app/api/v1/auth.py` uses `bcrypt` directly (wrapped in `asyncio.to_thread` to avoid blocking the event loop) — do **not** rely on `passlib`
- Do **not** install or import `slowapi` — replaced with custom `RateLimitMiddleware` (`app/core/rate_limit.py`). Auth routes get tighter limits (10 req/min). Behind nginx, set `TRUSTED_PROXY_CIDRS` (JSON array or comma-separated CIDRs) so `X-Real-IP` preserves per-client quotas.
- **Starlette middleware LIFO order:** register `CORSMiddleware`, `CorrelationIdMiddleware`, `RequestLoggingMiddleware`, and `SecurityHeadersMiddleware` *after* `RateLimitMiddleware` and `RequestSizeLimitMiddleware` in `apps/api/app/main.py` so `413`/`429` responses retain CORS/security/correlation headers and request logging.
- `app/db/session.py` auto-replaces `postgresql://` → `postgresql+asyncpg://` at runtime. Set `DATABASE_URL` without `+asyncpg`.
- Routes are registered at **both** `/api/v1/...` and `/...` (root) intentionally for backward compat
- Error responses use structured `ErrorEnvelope`/`ErrorPayload` schema via `app/core/errors.py` (handles 400, 405, 422, 500; logs unhandled 500 via structlog)
- All schemas live under `apps/api/app/schemas/` with `__all__` exports, re-exported from `__init__.py`
- Demo mode helper: `app.core.demo.is_demo_mode()` reads `DEMO_MODE` env var
- Pagination helper: `app.schemas.pagination.pagination_params()` provides `page`/`per_page` query params
- Structlog `BoundLogger` on v25.5.0 has no `.opt()` method — use `.bind()` or `.new()` for context
- Bot messages: max 4000 chars, 5 headlines, 10 watchlist entries (truncated with "… and N more")

## Infrastructure & Nginx

```bash
docker compose up -d postgres redis
# or for full production stack:
docker compose -f docker-compose.prod.yml up -d --build
```

Default local credentials: user `sentinel`, db `sentinel_markets`, password `sentinel`. Ports: `5432`, `6379`. Production Compose requires explicit secrets (`:?`).

- **Nginx `add_header` inheritance:** declaring any `add_header` inside `server {}` or `location {}` clears inherited `http {}` headers — always repeat the full security header set where needed.
- **Internal Docker API URL:** use `INTERNAL_API_URL=http://api:8000` (not `http://nginx`, which issues an unconditional `308` redirect to HTTPS on port 80).
- Alembic migrations run automatically in Docker via `scripts/entrypoint-api.sh`. Manual: `cd apps/api && uv run alembic upgrade head`.
- Docker images use multi-stage non-root builds with HEALTHCHECK and OCI labels; entrypoints use Python socket checks instead of `nc -z`.

## Testing

- **485 Python tests** (baseline was `452` before M1 hardening + Codex regressions + PR #91 + Wave 2) + **21 web unit tests** (`npm --prefix apps/web run test:unit`)
- **Docker NOT required** — `conftest.py` uses `sqlite+aiosqlite:///:memory:` for async test DB
- `pytest-asyncio` auto-mode is enabled — async tests work without decorators
- Existing tests use synchronous `TestClient` (fastapi.testclient) — do NOT convert them
- `conftest.py` provides `db_session`, `test_app`, `async_client` fixtures for new async tests
- Health endpoints (`/health/db`, `/health/redis`, `/health/ready`) return HTTP **503** (sanitized, without leaking raw exception text) when infra is unavailable or misconfigured
- Middleware tests: `test_middleware.py` covers correlation ID, request size limit (413), rate limiting (429), request logging
- Auth tests: expired token → 401, invalid token → 401, missing token → 401
- Bot truncation tests: `test_messages.py` verifies list truncation and max length
- Deploy workflow uses external SSH (`appleboy/ssh-action`), not self-hosted runners

## Deployment

- Production: `docker-compose.prod.yml` with nginx, API, paper-worker, bot, worker, web, Postgres, Redis
- Web dashboard `next.config.js` rewrites `/api/*` → `INTERNAL_API_URL` (`http://api:8000` in Compose) and skips `output: 'standalone'` when `process.env.VERCEL` is set
- Vercel previews skip orphan PAPER branches (`vercel.json` / `apps/web/vercel.json`) and backend-only changes (`apps/web/scripts/vercel-ignore-build.sh`)
- Deploy: `./deploy.sh --build` or `docker compose -f docker-compose.prod.yml up -d --build`
- Staging: push to `develop`, Production: push to `main` with manual approval

## Environment

See `.env.example`. Key groups:
- **App**: `APP_ENV`, `APP_DEBUG`, `DEMO_MODE`, `TRUSTED_PROXY_CIDRS`, `CORS_ORIGINS`
- **Infra**: `DATABASE_URL`, `REDIS_URL`
- **Bot**: `TELEGRAM_BOT_TOKEN`
- **LLMs**: `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`
- **Data**: Twelve Data, CoinGecko, Finnhub, FRED, Alpha Vantage keys
- **Payments**: `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY`
- **Secrets**: optional Vault via `VAULT_ADDR` + `VAULT_TOKEN`

## Legacy

- `prompts/agents/` contains Cursor-specific prompt files (ignore unless adapting for OpenCode)
