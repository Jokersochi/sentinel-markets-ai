"""Side-effectful runtime for the standalone paper-pilot worker."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import structlog

from worker.coordination import WorkerCoordinator
from worker.models import PilotRunRequest, SessionKind, TickResult, TickStatus
from worker.schedule import PilotSchedule
from worker.service import PilotApplicationService

logger = structlog.get_logger(__name__)


class PilotWorker:
    """Poll a deterministic schedule and delegate paper execution to the API."""

    def __init__(
        self,
        *,
        schedule: PilotSchedule,
        coordinator: WorkerCoordinator,
        service: PilotApplicationService,
        poll_interval_seconds: float,
        lock_ttl_seconds: int,
        heartbeat_ttl_seconds: int,
    ) -> None:
        self._schedule = schedule
        self._coordinator = coordinator
        self._service = service
        self._poll_interval_seconds = poll_interval_seconds
        self._lock_ttl_seconds = lock_ttl_seconds
        self._heartbeat_ttl_seconds = heartbeat_ttl_seconds
        self._last_successful_run = ""

    async def tick(self, now: datetime | None = None) -> TickResult:
        """Evaluate and, when eligible, execute one idempotent scheduled run."""

        current_time = now or datetime.now(UTC)
        decision = self._schedule.evaluate(current_time)
        if not decision.should_run:
            result = TickResult(TickStatus.WAITING, decision.reason)
            await self._publish_heartbeat(result)
            return result

        if decision.session_kind is None or decision.scheduled_for is None:
            msg = "Runnable schedule decision is incomplete."
            raise RuntimeError(msg)

        date_key = decision.local_now.date().isoformat()
        completion_key = f"sentinel:paper-pilot:completed:{date_key}"
        if await self._coordinator.is_completed(completion_key):
            result = TickResult(
                TickStatus.ALREADY_COMPLETED,
                "daily_session_already_completed",
                decision.session_kind,
            )
            await self._publish_heartbeat(result)
            return result

        lock_key = f"sentinel:paper-pilot:lock:{date_key}"
        lock_token = uuid4().hex
        if not await self._coordinator.acquire(lock_key, lock_token, self._lock_ttl_seconds):
            result = TickResult(
                TickStatus.LOCKED, "another_worker_owns_lock", decision.session_kind
            )
            await self._publish_heartbeat(result)
            return result

        request = PilotRunRequest(
            session_kind=decision.session_kind,
            scheduled_for=decision.scheduled_for,
            idempotency_key=f"paper-pilot:{date_key}",
        )
        try:
            run_result = await self._service.run(request)
            await self._coordinator.mark_completed(
                completion_key, f"{decision.session_kind.value}:{run_result.run_id}"
            )
            self._last_successful_run = run_result.run_id
            result = TickResult(
                TickStatus.SUCCEEDED,
                "paper_pilot_completed",
                decision.session_kind,
                run_result.run_id,
            )
            await self._publish_heartbeat(result)
            return result
        except Exception as exc:
            result = TickResult(TickStatus.FAILED, type(exc).__name__, decision.session_kind)
            await self._publish_heartbeat(result, error=str(exc))
            logger.exception(
                "paper_pilot_run_failed",
                session_kind=decision.session_kind.value,
                scheduled_for=decision.scheduled_for.isoformat(),
            )
            return result
        finally:
            await self._coordinator.release(lock_key, lock_token)

    async def run_manual(self, now: datetime | None = None) -> TickResult:
        """Run a non-counting manual test through the same paper-only API."""

        current_time = (now or datetime.now(UTC)).astimezone(self._schedule.timezone)
        request = PilotRunRequest(
            session_kind=SessionKind.MANUAL_TEST,
            scheduled_for=current_time,
            idempotency_key=f"paper-pilot:manual:{uuid4().hex}",
        )
        try:
            run_result = await self._service.run(request)
        except Exception as exc:
            result = TickResult(TickStatus.FAILED, type(exc).__name__, SessionKind.MANUAL_TEST)
            await self._publish_heartbeat(result, error=str(exc))
            return result
        self._last_successful_run = run_result.run_id
        result = TickResult(
            TickStatus.SUCCEEDED,
            "manual_paper_test_completed",
            SessionKind.MANUAL_TEST,
            run_result.run_id,
        )
        await self._publish_heartbeat(result)
        return result

    async def run_forever(self) -> None:
        """Poll forever, keeping transient infrastructure failures recoverable."""

        logger.info("paper_worker_started", execution_mode="PAPER")
        while True:
            try:
                result = await self.tick()
                logger.info(
                    "paper_worker_tick",
                    status=result.status.value,
                    reason=result.reason,
                    session_kind=result.session_kind.value if result.session_kind else None,
                    run_id=result.run_id,
                )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("paper_worker_tick_failed")
            await asyncio.sleep(self._poll_interval_seconds)

    async def close(self) -> None:
        """Close external resources."""

        await self._coordinator.close()

    async def _publish_heartbeat(self, result: TickResult, *, error: str = "") -> None:
        payload = {
            "state": "ready" if result.status is not TickStatus.FAILED else "degraded",
            "execution_mode": "PAPER",
            "last_outcome": result.status.value,
            "last_successful_run": self._last_successful_run,
            "last_error": error[:500],
        }
        await self._coordinator.heartbeat(payload, self._heartbeat_ttl_seconds)
