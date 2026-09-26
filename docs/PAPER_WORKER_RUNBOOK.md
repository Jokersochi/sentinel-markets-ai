# Paper Pilot Worker Runbook

The worker is an operations process, not a trading engine. It can only call the internal
paper-pilot API with `execution_mode=PAPER`. Risk checks, fills, ledger writes, reconciliation,
postmortems, and backups remain an atomic responsibility of the API application service.

## Schedule and session semantics

- Timezone: `Europe/Moscow`.
- Target: 19:05 MSK on weekdays.
- A successful call from 19:05 through 19:10 is `VALID_SCHEDULED` and may count toward pilot
  validation.
- The first successful call after 19:10 is `OBSERVATION_ONLY` and never counts.
- `--manual` creates `MANUAL_TEST` and never counts.
- Redis NX locks prevent concurrent workers; the API must also enforce the supplied
  `Idempotency-Key` because a process can fail after the HTTP request but before marking Redis.
- The scheduled idempotency key is stable for the Moscow date, including a retry that crosses
  the end of the valid window. This prevents an acknowledged-late retry from creating a second run.

## Required environment

```text
TRADING_MODE=paper
REDIS_URL=redis://localhost:6379/0
PILOT_API_BASE_URL=http://localhost:8000
PILOT_INTERNAL_TOKEN=<separate worker credential>
PILOT_TIMEZONE=Europe/Moscow
PILOT_WINDOW_START=18:30
PILOT_TARGET_TIME=19:05
PILOT_WINDOW_END=19:10
PILOT_POLL_INTERVAL_SECONDS=60
PILOT_HEARTBEAT_TTL_SECONDS=180
```

Run locally from the repository root:

```powershell
py scripts/run_worker.py
```

Run one explicitly non-counting integration check:

```powershell
py scripts/run_worker.py --manual
```

## API integration contract

The worker calls `POST /api/v1/pilot/run` with bearer authentication, actor
`PILOT_WORKER`, an idempotency header, and the following body:

```json
{
  "execution_mode": "PAPER",
  "session_kind": "VALID_SCHEDULED",
  "scheduled_for": "2026-08-12T19:05:00+03:00",
  "counts_toward_validation": true
}
```

The API must derive and verify `counts_toward_validation`; it must not trust the client field.
The response must include a non-empty `run_id` and the exact terminal status `COMPLETED`.
Every other status is rejected, is not marked complete in Redis, and is retried with the same idempotency
key. The API may therefore complete synchronously or use repeated idempotent POST calls as status
polls, but it must have a real path from `STARTED` to `COMPLETED`/`FAILED`. The same idempotency key
must return the original run instead of starting another execution.

## Readiness and recovery

Every tick writes the Redis hash `sentinel:paper-worker:heartbeat` with a TTL. It includes
`state`, `execution_mode`, `last_outcome`, `last_successful_run`, `last_error`, and `checked_at`.
API readiness should be degraded when the key is absent, expired, or older than the configured
heartbeat TTL. A failed paper API call is retried on the next tick with the same idempotency key.

For incidents:

1. Confirm the heartbeat key exists and `execution_mode` is `PAPER`.
2. Confirm Redis and the API are healthy.
3. Check structured worker logs for `paper_pilot_run_failed`.
4. Do not manually modify completion keys or database pilot rows.
5. Use `--manual` only for diagnostics; it cannot recover a missed valid session.
6. Never enable live execution while recovering the worker.
