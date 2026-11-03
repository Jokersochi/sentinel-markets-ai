"""Forward-only re-entry protection for the isolated v3.5 PAPER research account.

The six-hour window is an experimental, fixed parameter. It is not applied to
frozen benchmarks or other research versions.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from .models import PaperAccount

V35_REENTRY_COOLDOWN = timedelta(hours=6)
V35_COOLDOWN_CLOSE_EVENTS = frozenset({"SIGNAL_CLOSE", "STOP_CLOSE"})


def active_v35_cooldown(
    account: PaperAccount, symbol: str, now: datetime
) -> datetime | None:
    """Return the UTC expiry only while this symbol is still cooling down."""
    if account.version != "v3.5":
        return None
    _require_aware(now)
    until = account.reentry_cooldown_until.get(symbol)
    if until is None:
        return None
    _require_aware(until)
    return until if now < until else None


def cooldown_expiry_for_close(
    account: PaperAccount, event_type: str, now: datetime
) -> datetime | None:
    if account.version != "v3.5" or event_type not in V35_COOLDOWN_CLOSE_EVENTS:
        return None
    _require_aware(now)
    return now.astimezone(UTC) + V35_REENTRY_COOLDOWN


def serialize_v35_cooldowns(account: PaperAccount) -> dict[str, str]:
    if account.version != "v3.5":
        return {}
    for until in account.reentry_cooldown_until.values():
        _require_aware(until)
    return {
        symbol: until.astimezone(UTC).isoformat()
        for symbol, until in sorted(account.reentry_cooldown_until.items())
    }


def deserialize_v35_cooldowns(value: object) -> dict[str, datetime]:
    if not isinstance(value, dict):
        raise RuntimeError("invalid v3.5 cooldown state")
    result: dict[str, datetime] = {}
    for symbol, raw_until in value.items():
        if not isinstance(symbol, str) or not symbol or not isinstance(raw_until, str):
            raise RuntimeError("invalid v3.5 cooldown entry")
        try:
            until = datetime.fromisoformat(raw_until)
        except ValueError as exc:
            raise RuntimeError("invalid v3.5 cooldown timestamp") from exc
        if until.utcoffset() is None:
            raise RuntimeError("v3.5 cooldown timestamp must have timezone")
        result[symbol] = until.astimezone(UTC)
    return result


def _require_aware(value: datetime) -> None:
    if value.utcoffset() is None:
        raise ValueError("cooldown timestamps must be timezone-aware")
