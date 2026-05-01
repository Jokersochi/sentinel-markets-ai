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

- `uv sync --dev --no-install-project` installs runtime and development dependencies.
- `uv run pytest` runs tests.
- `uv run ruff check .` runs lint checks.
- `uv run ruff format --check .` verifies formatting.
- `uv run mypy src tests` runs type checks.

## Done Criteria

- Local tests pass.
- Lint and type checks pass.
- The app starts locally and responds on `/health`.
- GitHub Actions runs the same validation on pushes and pull requests.

## Initial API Contract

`GET /health` returns:

```json
{
  "status": "ok",
  "service": "Sentinel Markets AI",
  "environment": "local",
  "version": "0.1.0"
}
```

Errors use a consistent envelope:

```json
{
  "error": {
    "code": "not_found",
    "message": "Not Found",
    "detail": null
  }
}
```
