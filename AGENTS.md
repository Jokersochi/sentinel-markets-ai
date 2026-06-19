# AGENTS.md — Sentinel Markets AI

## Project

Telegram-first AI market intelligence SaaS monorepo. FastAPI API + aiogram bot + Next.js web dashboard.

## Stack

- **Python 3.12+**, package manager: `uv` (not in PATH on dev machine — use `py -m` instead)
- **FastAPI** (API), **aiogram 3** (bot), **Next.js 14** (web)
- **PostgreSQL 16** + **Redis 7** via Docker Compose
- **Ruff** (lint + format), **mypy** (strict, per-module overrides for 3rd-party stubs), **pytest + pytest-asyncio**
- Alembic for DB migrations, Structlog for JSON logging, Prometheus for metrics

## Workspace Layout

```
apps/api/              FastAPI — factory: apps/api/app/main.py → create_app(settings)
apps/bot/              Telegram bot — entrypoint: apps/bot/bot/main.py → main()
apps/web/              Next.js dashboard — rewrites /api/* → nginx → api
packages/agents/       sentinel_agents — agent orchestration
packages/data_providers/  sentinel_data — CoinGecko, TwelveData, Finnhub providers
packages/shared/       sentinel_shared — disclaimers, cross-cutting code
scripts/               run_api.py, run_bot.py, entrypoint-*.sh (Docker)
```

**Import roots** (from `pyproject.toml` `pythonpath`): `apps/api`, `apps/bot`, `packages/agents`, `packages/data_providers`, `packages/shared`. Tests live **inside** each app/package.

## Commands (dev machine — uv NOT in PATH)

Use `py -m` instead of `uv run` on Windows:

| What | Command |
| --- | --- |
| Run all tests | `py -m pytest` |
| Single test | `py -m pytest path/to/test.py::test_name -v` |
| Single suite | `py -m pytest packages/agents/sentinel_agents/tests/` |
| Lint check | `py -m ruff check .` |
| Format check | `py -m ruff format --check .` |
| Format files | `py -m ruff format .` |
| Type check | `py -m mypy apps/api apps/bot packages` |

Add `--no-cache` to ruff when running from OneDrive path (temp file issues). Mypy does NOT support `--no-cache` — use `--no-incremental` if needed.

**CI order** (`.github/workflows/ci.yml`): `ruff format --check .` → `ruff check .` → `mypy apps/api apps/bot packages` → `pytest`.

Also available: `make lint`, `make format`, `make typecheck`, `make test`, `pre-commit run --all-files`.

## Code Conventions

- Line length: **100**, Ruff rules: `B`, `E`/`F`, `I`, `SIM`, `UP`
- Mypy: **strict** mode. Overrides in `pyproject.toml` for untyped third-party libs (`structlog`, `prometheus_client`, `redis`, `aiogram` + `aiogram.*`)
- `auth.py` uses `HTTPBearer(auto_error=False)` — missing token returns **401**, not 403
- `auth.py` has per-file-ignore `B008` (`Depends()` in default arg is intentional FastAPI pattern)
- Do **not** install or import `slowapi` — replaced with custom `RateLimitMiddleware` (`app/core/rate_limit.py`). Auth routes get tighter limits (10 req/min).
- `app/db/session.py` auto-replaces `postgresql://` → `postgresql+asyncpg://` at runtime. Set `DATABASE_URL` without `+asyncpg`.
- Routes are registered at **both** `/api/v1/...` and `/...` (root) intentionally for backward compat
- Error responses use structured `ErrorEnvelope`/`ErrorPayload` schema via `app/core/errors.py` (handles 400, 405, 422, 500)
- All schemas live under `apps/api/app/schemas/` with `__all__` exports, re-exported from `__init__.py`
- Demo mode helper: `app.core.demo.is_demo_mode()` reads `DEMO_MODE` env var
- Pagination helper: `app.schemas.pagination.pagination_params()` provides `page`/`per_page` query params
- Structlog `BoundLogger` on v25.5.0 has no `.opt()` method — use `.bind()` or `.new()` for context
- `starlette` is pinned to `>=0.40.0,<0.48.0` in pyproject.toml (compat with fastapi 0.116.x)
- Bot messages: max 4000 chars, 5 headlines, 10 watchlist entries (truncated with "… and N more")

## Infrastructure

```
docker compose up -d postgres redis
# or for full production stack:
docker compose -f docker-compose.prod.yml up -d --build
```

Default credentials: user `sentinel`, db `sentinel_markets`, password `sentinel`. Ports: `5432`, `6379`.

Alembic migrations run automatically in Docker via `scripts/entrypoint-api.sh`. Manual: `cd apps/api && uv run alembic upgrade head`.

Docker images have HEALTHCHECK and OCI labels; `.dockerignore` speeds up builds. Nginx includes gzip, rate limiting, WS support, security headers. Pre-commit config at `.pre-commit-config.yaml` (ruff + mypy). Makefile available with `lint`, `format`, `typecheck`, `test` targets.

## Testing

- **86 tests** total — all pass, ruff + mypy clean
- **Docker NOT required** — `conftest.py` uses `sqlite+aiosqlite:///:memory:` for async test DB
- `pytest-asyncio` auto-mode is enabled — async tests work without decorators
- Existing tests use synchronous `TestClient` (fastapi.testclient) — do NOT convert them
- `conftest.py` provides `db_session`, `test_app`, `async_client` fixtures for new async tests
- Health/DB/Redis tests gracefully return 503 when infra is unavailable (not a failure)
- Middleware tests: `test_middleware.py` covers correlation ID, request size limit (413), rate limiting (429), request logging
- Auth tests: expired token → 401, invalid token → 401, missing token → 401
- Bot truncation tests: `test_messages.py` verifies list truncation and max length
- Deploy workflow uses external SSH (appleboy/ssh-action), not self-hosted runners

## Deployment

- Production: `docker-compose.prod.yml` with nginx, API, bot, web, Postgres, Redis
- Web dashboard `next.config.js` rewrites `/api/*` → `http://nginx` (Docker internal)
- Deploy: `./deploy.sh --build` or `docker compose -f docker-compose.prod.yml up -d --build`
- Staging: push to `develop`, Production: push to `main` with manual approval
- Copy `.env.prod` → `.env`, fill secrets, then deploy

## Environment

See `.env.example`. Key groups:
- **App**: `APP_ENV`, `APP_DEBUG`, `DEMO_MODE`
- **Infra**: `DATABASE_URL`, `REDIS_URL`
- **Bot**: `TELEGRAM_BOT_TOKEN`
- **LLMs**: `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`
- **Data**: Twelve Data, CoinGecko, Finnhub, FRED, Alpha Vantage keys
- **Payments**: `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY`
- **Secrets**: optional Vault via `VAULT_ADDR` + `VAULT_TOKEN`

## Legacy

- `src/` is legacy (`sentinel_markets_ai` package) — verify before importing from it
- `prompts/agents/` contains Cursor-specific prompt files (ignore unless adapting for OpenCode)
