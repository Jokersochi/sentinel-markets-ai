# Phase 2: API Modularization

## Goal

Prepare the backend for database-backed market intelligence features without adding business-specific market logic prematurely.

## Included

- Move the FastAPI app into `apps/api/`.
- Split routing, settings, schemas, and error handling into explicit modules.
- Keep root and versioned health endpoints: `/health` and `/api/v1/health`.
- Add demo-mode market endpoints: `/brief`, `/api/v1/brief`, `/analyze/{symbol}`, and `/api/v1/analyze/{symbol}`.
- Add placeholders for future database, models, services, and workers.

## Done Criteria

- `uv sync --dev --no-install-project` installs dependencies.
- `uv run pytest` passes for `apps/api/tests`.
- `uv run ruff check .` and `uv run ruff format --check .` pass.
- `uv run mypy apps/api apps/bot packages` passes.
- The app starts with `uv run uvicorn app.main:create_app --factory --app-dir apps/api`.
