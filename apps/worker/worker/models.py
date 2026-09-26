"""Shared value objects for scheduling and executing paper-pilot sessions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class SessionKind(StrEnum):
    """Auditable pilot session classifications."""

    VALID_SCHEDULED = "VALID_SCHEDULED"
    MANUAL_TEST = "MANUAL_TEST"
    OBSERVATION_ONLY = "OBSERVATION_ONLY"


class TickStatus(StrEnum):
    """Observable outcome of one scheduler tick."""

    WAITING = "WAITING"
    ALREADY_COMPLETED = "ALREADY_COMPLETED"
    LOCKED = "LOCKED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class ScheduleDecision:
    """Decision produced without any external side effects."""

    should_run: bool
    reason: str
    local_now: datetime
    scheduled_for: datetime | None = None
    session_kind: SessionKind | None = None


@dataclass(frozen=True, slots=True)
class PilotRunRequest:
    """Contract sent to the API-owned paper-pilot application service."""

    session_kind: SessionKind
    scheduled_for: datetime
    idempotency_key: str

    @property
    def counts_toward_validation(self) -> bool:
        """Only an in-window scheduled session advances pilot progress."""

        return self.session_kind is SessionKind.VALID_SCHEDULED


@dataclass(frozen=True, slots=True)
class PilotRunResult:
    """Minimal result required by the worker."""

    run_id: str
    status: str


@dataclass(frozen=True, slots=True)
class TickResult:
    """Result exposed to logs and focused scheduler tests."""

    status: TickStatus
    reason: str
    session_kind: SessionKind | None = None
    run_id: str | None = None
