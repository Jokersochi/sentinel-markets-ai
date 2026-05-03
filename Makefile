.PHONY: sync test lint format typecheck api bot

sync:
	uv sync --dev --no-install-project

test:
	uv run pytest

lint:
	uv run ruff check .

format:
	uv run ruff format .

typecheck:
	uv run mypy apps/api apps/bot packages

api:
	uv run python scripts/run_api.py

bot:
	PYTHONPATH=apps/bot uv run python apps/bot/bot/main.py
