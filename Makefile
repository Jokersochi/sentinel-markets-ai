.PHONY: install lint format typecheck test dev-api dev-bot docker-up docker-down clean

install:
	uv sync

lint:
	py -m ruff check --no-cache .

format-check:
	py -m ruff format --check --no-cache .

format:
	py -m ruff format --no-cache .

typecheck:
	py -m mypy apps/api apps/bot apps/worker packages

test:
	py -m pytest -q

test-all:
	py -m pytest

dev-api:
	py -m uvicorn app.main:create_app --reload

dev-bot:
	py -m bot.main

docker-up:
	docker compose -f docker-compose.prod.yml up -d --build

docker-down:
	docker compose -f docker-compose.prod.yml down

clean:
	rm -rf .ruff_cache .mypy_cache .pytest_cache __pycache__
	find . -name "*.pyc" -delete
