"""Readiness contract tests for the API health integration."""

from datetime import UTC, datetime, timedelta

from worker.coordination import heartbeat_is_ready


def test_recent_ready_heartbeat_is_healthy() -> None:
    now = datetime(2026, 8, 12, 12, 0, tzinfo=UTC)
    payload = {"state": "ready", "checked_at": (now - timedelta(seconds=60)).isoformat()}

    assert heartbeat_is_ready(payload, now=now, maximum_age_seconds=180) is True


def test_stale_or_degraded_heartbeat_is_unhealthy() -> None:
    now = datetime(2026, 8, 12, 12, 0, tzinfo=UTC)
    stale = {"state": "ready", "checked_at": (now - timedelta(seconds=181)).isoformat()}
    degraded = {"state": "degraded", "checked_at": now.isoformat()}

    assert heartbeat_is_ready(stale, now=now, maximum_age_seconds=180) is False
    assert heartbeat_is_ready(degraded, now=now, maximum_age_seconds=180) is False


def test_malformed_heartbeat_is_unhealthy() -> None:
    now = datetime(2026, 8, 12, 12, 0, tzinfo=UTC)

    assert heartbeat_is_ready(None, now=now, maximum_age_seconds=180) is False
    assert (
        heartbeat_is_ready(
            {"state": "ready", "checked_at": "invalid"}, now=now, maximum_age_seconds=180
        )
        is False
    )
