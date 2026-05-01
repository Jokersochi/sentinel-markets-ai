# Sentinel Markets AI

Sentinel Markets AI is an early-stage backend project for market intelligence, risk signals, and AI-assisted monitoring workflows.

## Current Phase

- **Phase 0:** repository skeleton, documentation baseline, and agent prompts.
- **Phase 1:** FastAPI backend foundation with settings, healthcheck, tests, and CI.

## Repository Layout

```text
docs/                  Project phase notes and implementation plans
prompts/agents/         Manual Cursor agent prompts
src/sentinel_markets_ai/ Python package source
tests/                 Test suite
```

## Development

This project uses Python 3.12+ and `uv`.

```powershell
uv sync
uv run pytest
```

Phase 1 will add the application entrypoint, linting, type checking, and CI workflow.
