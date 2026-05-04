# Phase 4: Telegram MVP

## Goal

Turn the Telegram bot skeleton into a runnable polling bot that talks to the FastAPI market API.

## Included

- aiogram v3 polling runtime.
- Bot settings for `TELEGRAM_BOT_TOKEN`, `API_BASE_URL`, and request timeout.
- `/start`, `/help`, `/brief`, and `/analyze <symbol>` commands.
- HTTP client for `GET /api/v1/brief` and `GET /api/v1/analyze/{symbol}`.
- Telegram HTML message formatting with escaped API content.
- User-facing handling for unknown symbols and temporary API failures.
- Windows-friendly `scripts/run_bot.py` runner and `make bot` target.

## Done Criteria

- Bot commands are covered by unit tests for config, API client behavior, and message formatting.
- The bot can run locally after the API is started and `TELEGRAM_BOT_TOKEN` is set.
- CI checks pass: format check, lint, mypy, and pytest.

## Local Run

Start the API first:

```powershell
uv run python scripts/run_api.py --host 127.0.0.1 --port 8000
```

Start the bot in another terminal:

```powershell
$env:TELEGRAM_BOT_TOKEN="<token>"
uv run python scripts/run_bot.py
```
