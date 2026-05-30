"""Tests for demo mode helper."""

from app.core.config import get_settings
from app.core.demo import is_demo_mode
from pytest import MonkeyPatch


def test_is_demo_mode_true_when_env_set(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "true")
    get_settings.cache_clear()
    assert is_demo_mode() is True
