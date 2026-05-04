# Sentinel Markets AI

Sentinel Markets AI is an early-stage backend project for market intelligence, risk signals, and AI-assisted monitoring workflows.

## Current Phase

- **Phase 0:** repository skeleton, documentation baseline, and agent prompts.
- **Phase 1:** FastAPI backend foundation with settings, healthcheck, tests, and CI.
- **Phase 2:** modular API layout under `apps/api/` for routing, settings, schemas, and future services.
- **Phase 3:** deterministic demo market data and analysis endpoints.
- **Phase 4:** Telegram MVP with aiogram polling commands backed by the API.

## Repository Layout

```text
apps/api/              FastAPI backend application
apps/bot/              Telegram bot runtime and commands
apps/web/              Future web dashboard placeholder
docs/                  Project phase notes and implementation plans
packages/              Shared agents, data providers, and utilities
prompts/agents/         Manual Cursor agent prompts
```

## Development

This project uses Python 3.12+ and `uv`.

```powershell
uv sync --dev --no-install-project
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy apps/api apps/bot packages
```

## Run The API

```powershell
uv run python scripts/run_api.py --host 0.0.0.0 --port 8000
```

Healthcheck:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Demo market endpoints:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/brief
Invoke-RestMethod http://127.0.0.1:8000/analyze/BTC
```

## Run The Telegram Bot

Start the API first, then set `TELEGRAM_BOT_TOKEN` and run:

```powershell
uv run python scripts/run_bot.py
```

## Local Infrastructure

```powershell
docker compose up -d postgres redis
```
