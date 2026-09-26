"""Deterministic Europe/Moscow paper-pilot schedule."""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from worker.models import ScheduleDecision, SessionKind


def parse_time(value: str) -> time:
    """Parse an already validated HH:MM setting."""

    hour, minute = (int(part) for part in value.split(":"))
    return time(hour=hour, minute=minute)


class PilotSchedule:
    """Classify daily sessions using Moscow local time."""

    def __init__(
        self,
        *,
        timezone_name: str,
        window_start: str,
        target_time: str,
        window_end: str,
    ) -> None:
        self.timezone = ZoneInfo(timezone_name)
        self.window_start = parse_time(window_start)
        self.target_time = parse_time(target_time)
        self.window_end = parse_time(window_end)
        if not self.window_start <= self.target_time <= self.window_end:
            msg = "Pilot target must be inside the configured window."
            raise ValueError(msg)

    def evaluate(self, now: datetime) -> ScheduleDecision:
        """Return at most one eligible scheduled attempt per weekday."""

        if now.tzinfo is None:
            msg = "PilotSchedule requires a timezone-aware datetime."
            raise ValueError(msg)

        local_now = now.astimezone(self.timezone)
        if local_now.weekday() >= 5:
            return ScheduleDecision(False, "weekend", local_now)

        scheduled_for = datetime.combine(local_now.date(), self.target_time, tzinfo=self.timezone)
        if local_now.time() < self.target_time:
            return ScheduleDecision(False, "before_target", local_now, scheduled_for)

        if local_now.time() <= self.window_end:
            return ScheduleDecision(
                True,
                "inside_valid_window",
                local_now,
                scheduled_for,
                SessionKind.VALID_SCHEDULED,
            )

        return ScheduleDecision(
            True,
            "missed_valid_window",
            local_now,
            scheduled_for,
            SessionKind.OBSERVATION_ONLY,
        )
