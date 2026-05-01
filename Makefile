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
	uv run uvicorn app.main:create_app --factory --app-dir apps/api --host 0.0.0.0 --port 8000

bot:
	PYTHONPATH=apps/bot uv run python apps/bot/bot/main.py
