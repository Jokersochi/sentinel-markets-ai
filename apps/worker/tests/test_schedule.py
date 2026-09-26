"""Focused tests for Moscow session classification."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from worker.models import SessionKind
from worker.schedule import PilotSchedule

MOSCOW = ZoneInfo("Europe/Moscow")


@pytest.fixture
def schedule() -> PilotSchedule:
    return PilotSchedule(
        timezone_name="Europe/Moscow",
        window_start="18:30",
        target_time="19:05",
        window_end="19:10",
    )


def test_waits_before_target(schedule: PilotSchedule) -> None:
    decision = schedule.evaluate(datetime(2026, 8, 12, 19, 4, tzinfo=MOSCOW))

    assert decision.should_run is False
    assert decision.reason == "before_target"


@pytest.mark.parametrize("minute", [5, 10])
def test_target_through_window_end_is_valid(schedule: PilotSchedule, minute: int) -> None:
    decision = schedule.evaluate(datetime(2026, 8, 12, 19, minute, tzinfo=MOSCOW))

    assert decision.should_run is True
    assert decision.session_kind is SessionKind.VALID_SCHEDULED
    assert decision.scheduled_for == datetime(2026, 8, 12, 19, 5, tzinfo=MOSCOW)


def test_late_weekday_is_observation_only(schedule: PilotSchedule) -> None:
    decision = schedule.evaluate(datetime(2026, 8, 12, 19, 11, tzinfo=MOSCOW))

    assert decision.should_run is True
    assert decision.session_kind is SessionKind.OBSERVATION_ONLY


def test_weekend_never_runs(schedule: PilotSchedule) -> None:
    decision = schedule.evaluate(datetime(2026, 8, 15, 20, 0, tzinfo=MOSCOW))

    assert decision.should_run is False
    assert decision.reason == "weekend"


def test_utc_input_is_converted_to_moscow(schedule: PilotSchedule) -> None:
    decision = schedule.evaluate(datetime(2026, 8, 12, 16, 5, tzinfo=UTC))

    assert decision.session_kind is SessionKind.VALID_SCHEDULED
    assert decision.local_now.hour == 19


def test_naive_datetime_is_rejected(schedule: PilotSchedule) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        schedule.evaluate(datetime(2026, 8, 12, 19, 5))


def test_invalid_direct_schedule_is_rejected() -> None:
    with pytest.raises(ValueError, match="inside the configured window"):
        PilotSchedule(
            timezone_name="Europe/Moscow",
            window_start="18:30",
            target_time="20:00",
            window_end="19:10",
        )
