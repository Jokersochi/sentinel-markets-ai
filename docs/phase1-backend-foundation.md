# Phase 1: Backend Foundation

## Goal

Build the first runnable backend foundation for Sentinel Markets AI using FastAPI.

## Backend Capabilities

- Application factory for tests and runtime entrypoints.
- Typed settings loaded from environment variables.
- `/health` endpoint for service readiness checks.
- Consistent JSON error response shape.
- OpenAPI metadata aligned with the project name and phase.

## Developer Experience

- `uv sync` installs runtime and development dependencies.
- `uv run pytest` runs tests.
- `uv run ruff check .` runs lint checks.
- `uv run ruff format --check .` verifies formatting.
- `uv run mypy src tests` runs type checks.

## Done Criteria

- Local tests pass.
- Lint and type checks pass.
- The app starts locally and responds on `/health`.
- GitHub Actions runs the same validation on pushes and pull requests.
