"""Fail-closed worker configuration tests."""

import pytest
from pydantic import ValidationError
from worker.config import WorkerSettings


def test_internal_token_is_required_at_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PILOT_INTERNAL_TOKEN", "")

    with pytest.raises(RuntimeError, match="PILOT_INTERNAL_TOKEN"):
        WorkerSettings().require_internal_token()


def test_target_must_be_inside_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PILOT_WINDOW_START", "18:30")
    monkeypatch.setenv("PILOT_TARGET_TIME", "20:00")
    monkeypatch.setenv("PILOT_WINDOW_END", "19:10")

    with pytest.raises(ValidationError, match="inside the configured pilot window"):
        WorkerSettings()


def test_only_moscow_timezone_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PILOT_TIMEZONE", "UTC")

    with pytest.raises(ValidationError):
        WorkerSettings()


def test_non_paper_trading_mode_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRADING_MODE", "live")

    with pytest.raises(ValidationError):
        WorkerSettings()
