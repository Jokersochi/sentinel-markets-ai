# AGENTS.md — Sentinel Markets AI

## Project

Telegram-first AI market intelligence SaaS monorepo. FastAPI API + aiogram bot + Next.js web dashboard.

## Stack

- **Python 3.12+**, package manager: `uv`
- **FastAPI** (API), **aiogram 3** (bot), **Next.js 14** (web)
- **PostgreSQL 16** + **Redis 7** via Docker Compose
- **Ruff** (lint + format), **mypy** (strict), **pytest + pytest-asyncio**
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

## Commands

| Command | What it does |
| --- | --- |
| `make sync` | `uv sync --dev --no-install-project` |
| `make test` | `uv run pytest` |
| `make lint` | `uv run ruff check .` |
| `make format` | `uv run ruff format .` |
| `make typecheck` | `uv run mypy apps/api apps/bot packages` |
| `make api` | `uv run python scripts/run_api.py` |
| `make bot` | `uv run python scripts/run_bot.py` |

**CI order** (`.github/workflows/ci.yml`): `ruff format --check .` → `ruff check .` → `mypy apps/api apps/bot packages` → `pytest`.

Single test: `uv run pytest path/to/test.py::test_name -v`
Single suite: `uv run pytest packages/agents/sentinel_agents/tests/`

## Code Conventions

- Line length: **100**, Ruff rules: `B`, `E`/`F`, `I`, `SIM`, `UP`
- Mypy: **strict** mode, Python 3.12
- `apps/api/app/api/v1/auth.py` has per-file-ignore `B008` (`Depends()` in default arg is intentional FastAPI pattern)
- Do **not** install or import `slowapi` — replaced with custom `RateLimitMiddleware` (`app/core/rate_limit.py`)
- `session.py` auto-replaces `postgresql://` → `postgresql+asyncpg://` at runtime. Set `DATABASE_URL` without `+asyncpg`.
- Routes are registered at **both** `/api/v1/...` and `/...` (root) intentionally for backward compat

## Infrastructure

```
docker compose up -d postgres redis
# or for full production stack:
docker compose -f docker-compose.prod.yml up -d --build
```

Default credentials: user `sentinel`, db `sentinel_markets`, password `sentinel`. Ports: `5432`, `6379`.

Alembic migrations run automatically in Docker via `scripts/entrypoint-api.sh`. Manual: `cd apps/api && uv run alembic upgrade head`.

## Testing

- **Docker NOT required** — `conftest.py` uses `sqlite+aiosqlite:///:memory:` for async test DB
- `pytest-asyncio` auto-mode is enabled — async tests work without decorators
- Existing tests use synchronous `TestClient` (fastapi.testclient) — do NOT convert them
- `conftest.py` provides `db_session`, `test_app`, `async_client` fixtures for new async tests
- Health/DB/Redis tests gracefully return 503 when infra is unavailable (not a failure)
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
