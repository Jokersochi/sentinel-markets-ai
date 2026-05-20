# TEST_STRATEGY

## Tests Executed

- `uv run pytest`

## Current Result

- `40 passed, 1 failed` before the QA fix.
- Failure was in `apps/api/tests/test_integration.py::test_auth_me_with_valid_token`.
- Root cause: `/api/v1/auth/me` returned the raw decoded JWT payload including `exp`, while the test and API contract expected only user-facing claims.
- Status after fix: endpoint now returns only `sub` and `role`.

## Covered Flows

- API health and dependency readiness endpoints.
- Demo market brief, price lookup, and symbol analysis flows.
- Bot message, config, handler, and API client behaviors.
- Shared agent and data provider package tests.
- Auth guard flow for `/api/v1/auth/me` with and without token.

## Risks Covered

- Auth response shape regression for Telegram/API consumers.
- Basic API availability regressions across health and market routes.
- Bot integration regressions in outbound API calls and message formatting.

## Gaps

- No coverage report is generated in the current local command set.
- No browser or end-to-end Telegram flow automation yet.
- Dependency-backed integration checks still allow degraded `503` states.

## Verification Commands

- `uv sync --dev --no-install-project`
- `uv run pytest`
- `uv run ruff check .`
- `uv run mypy apps/api apps/bot packages`
