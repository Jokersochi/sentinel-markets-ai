# AGENTS.md — Sentinel Markets AI

## Project

Telegram-first AI market intelligence SaaS monorepo. Early-stage backend with FastAPI API and Telegram bot. Web dashboard planned.

## Stack

- **Python 3.12+**, package manager: `uv`
- **FastAPI** (API), Telegram bot skeleton (bot)
- **PostgreSQL 16**, **Redis 7** via Docker Compose
- **Ruff** (lint + format), **mypy** (strict), **pytest**

## Workspace Layout

```
apps/api/              FastAPI app — entrypoint: apps/api/app/main.py → create_app()
apps/bot/              Telegram bot — entrypoint: apps/bot/bot/main.py
apps/web/              Placeholder — not implemented
packages/agents/       sentinel_agents — shared agent logic
packages/data_providers/  sentinel_data — data provider utilities
packages/shared/       sentinel_shared — disclaimers, cross-cutting code
src/                   sentinel_markets_ai — legacy package, verify before using
```

**Import roots** (from `pyproject.toml` `pythonpath`): `apps/api`, `apps/bot`, `packages/agents`, `packages/data_providers`, `packages/shared`. Tests live **inside** each app/package — root `tests/` is empty.

## Commands

| Command | What it does |
| --- | --- |
| `make sync` | `uv sync --dev --no-install-project` |
| `make test` | `uv run pytest` |
| `make lint` | `uv run ruff check .` |
| `make format` | `uv run ruff format .` |
| `make typecheck` | `uv run mypy apps/api apps/bot packages` |
| `make api` | Start dev server on `0.0.0.0:8000` |
| `make bot` | Run bot entrypoint |

**CI order** (`.github/workflows/ci.yml`): format check → lint → typecheck → test. Run in this order locally.

Single test: `uv run pytest path/to/test.py::test_name -v`
Single suite: `uv run pytest packages/agents/sentinel_agents/tests/`

## Infrastructure

```
docker compose up -d postgres redis
```

Default credentials: user `sentinel`, db `sentinel_markets`, password `sentinel`. Ports: `5432`, `6379`.

## Environment

Copy `.env.example` → `.env`. Key groups:
- **App**: `APP_ENV`, `APP_DEBUG`, `DEMO_MODE`
- **Infra**: `DATABASE_URL`, `REDIS_URL`
- **Bot**: `TELEGRAM_BOT_TOKEN`
- **LLMs**: `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`
- **Data**: Twelve Data, CoinGecko, Finnhub, FRED, Alpha Vantage keys
- **Payments**: `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY`

## Code Conventions

- Line length: **100**
- Ruff rules: `B` (bugbear), `E`/`F` (pycodestyle/pyflakes), `I` (isort), `SIM` (simplify), `UP` (pyupgrade)
- Mypy: **strict** mode, Python 3.12

## Cursor Agent Prompts

Eight manual prompts in `prompts/agents/` — architect, security, performance, qa, growth, dx, code-quality, innovation. Copy file contents → paste into Cursor chat to run.
