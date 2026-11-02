"""Worker orchestration tests without Redis or HTTP."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from worker.models import PilotRunRequest, PilotRunResult, SessionKind, TickStatus
from worker.runtime import PilotWorker
from worker.schedule import PilotSchedule

MOSCOW = ZoneInfo("Europe/Moscow")


class FakeCoordinator:
    def __init__(self) -> None:
        self.completed: dict[str, str] = {}
        self.locked = False
        self.heartbeats: list[dict[str, str]] = []
        self.closed = False

    async def acquire(self, key: str, token: str, ttl_seconds: int) -> bool:
        del key, token, ttl_seconds
        if self.locked:
            return False
        self.locked = True
        return True

    async def release(self, key: str, token: str) -> None:
        del key, token
        self.locked = False

    async def is_completed(self, key: str) -> bool:
        return key in self.completed

    async def mark_completed(self, key: str, value: str) -> None:
        self.completed[key] = value

    async def heartbeat(self, payload: dict[str, str], ttl_seconds: int) -> None:
        del ttl_seconds
        self.heartbeats.append(payload)

    async def close(self) -> None:
        self.closed = True


class FakeService:
    def __init__(self, *, fail: bool = False) -> None:
        self.requests: list[PilotRunRequest] = []
        self.fail = fail

    async def run(self, request: PilotRunRequest) -> PilotRunResult:
        self.requests.append(request)
        if self.fail:
            raise RuntimeError("temporary API failure")
        return PilotRunResult(run_id=f"run-{len(self.requests)}", status="completed")


def build_worker(
    *, coordinator: FakeCoordinator | None = None, service: FakeService | None = None
) -> tuple[PilotWorker, FakeCoordinator, FakeService]:
    selected_coordinator = coordinator or FakeCoordinator()
    selected_service = service or FakeService()
    worker = PilotWorker(
        schedule=PilotSchedule(
            timezone_name="Europe/Moscow",
            window_start="18:30",
            target_time="19:05",
            window_end="19:10",
        ),
        coordinator=selected_coordinator,
        service=selected_service,
        poll_interval_seconds=60,
        lock_ttl_seconds=120,
        heartbeat_ttl_seconds=180,
    )
    return worker, selected_coordinator, selected_service


async def test_valid_session_executes_once_and_counts() -> None:
    worker, coordinator, service = build_worker()
    now = datetime(2026, 8, 12, 19, 5, tzinfo=MOSCOW)

    first = await worker.tick(now)
    second = await worker.tick(now)

    assert first.status is TickStatus.SUCCEEDED
    assert second.status is TickStatus.ALREADY_COMPLETED
    assert len(service.requests) == 1
    assert service.requests[0].session_kind is SessionKind.VALID_SCHEDULED
    assert service.requests[0].counts_toward_validation is True
    assert service.requests[0].idempotency_key == "paper-pilot:2026-08-12"
    assert coordinator.heartbeats[-1]["state"] == "ready"


async def test_late_session_is_non_counting_observation() -> None:
    worker, _, service = build_worker()

    result = await worker.tick(datetime(2026, 8, 12, 23, 30, tzinfo=MOSCOW))

    assert result.status is TickStatus.SUCCEEDED
    assert service.requests[0].session_kind is SessionKind.OBSERVATION_ONLY
    assert service.requests[0].counts_toward_validation is False


async def test_failed_api_call_is_retried_on_next_tick() -> None:
    service = FakeService(fail=True)
    worker, coordinator, _ = build_worker(service=service)

    failed = await worker.tick(datetime(2026, 8, 12, 19, 10, tzinfo=MOSCOW))
    service.fail = False
    retried = await worker.tick(datetime(2026, 8, 12, 19, 11, tzinfo=MOSCOW))

    assert failed.status is TickStatus.FAILED
    assert retried.status is TickStatus.SUCCEEDED
    assert len(service.requests) == 2
    assert service.requests[0].session_kind is SessionKind.VALID_SCHEDULED
    assert service.requests[1].session_kind is SessionKind.OBSERVATION_ONLY
    assert service.requests[0].idempotency_key == service.requests[1].idempotency_key
    assert coordinator.heartbeats[0]["state"] == "degraded"


async def test_existing_lock_prevents_duplicate_api_call() -> None:
    coordinator = FakeCoordinator()
    coordinator.locked = True
    worker, _, service = build_worker(coordinator=coordinator)

    result = await worker.tick(datetime(2026, 8, 12, 19, 5, tzinfo=MOSCOW))

    assert result.status is TickStatus.LOCKED
    assert service.requests == []


async def test_manual_run_never_counts_toward_validation() -> None:
    worker, _, service = build_worker()

    result = await worker.run_manual(datetime(2026, 8, 12, 12, 0, tzinfo=MOSCOW))

    assert result.status is TickStatus.SUCCEEDED
    assert service.requests[0].session_kind is SessionKind.MANUAL_TEST
    assert service.requests[0].counts_toward_validation is False
    assert service.requests[0].idempotency_key.startswith("paper-pilot:manual:")
