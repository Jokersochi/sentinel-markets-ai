"""Demo mode helpers."""

from __future__ import annotations

from app.core.config import get_settings

__all__ = ["is_demo_mode"]


def is_demo_mode() -> bool:
    """Return True if the application is running in demo mode."""
    return get_settings().demo_mode
