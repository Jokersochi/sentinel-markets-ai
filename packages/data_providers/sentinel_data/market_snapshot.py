"""Normalized, provenance-preserving market snapshot contract.

This module is provider-neutral. It does not perform network calls and deliberately keeps
unknown observations as ``None`` instead of manufacturing plausible numeric defaults.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

AssetClass = Literal["crypto", "stock", "etf", "forex", "commodity", "unknown"]
SessionState = Literal["open", "closed", "continuous", "unknown"]
SnapshotQuality = Literal["high", "medium", "low"]
EquityBarSessionStatus = Literal["verified", "unverified", "invalid"]
_EQUITY_TIMEZONE = ZoneInfo("America/New_York")


@dataclass(frozen=True, slots=True)
class MarketSnapshot:
    """One normalized market observation with explicit provenance and freshness."""

    symbol: str
    asset_class: AssetClass
    source: str
    observed_at: datetime
    stale_after: datetime
    session_state: SessionState
    bid: float
    ask: float
    bid_size: float | None = None
    ask_size: float | None = None
    last_trade_at: datetime | None = None
    last_trade_price: float | None = None
    change_percent_24h: float | None = None
    day_open: float | None = None
    day_high: float | None = None
    day_low: float | None = None
    day_close: float | None = None
    day_volume: float | None = None
    day_vwap: float | None = None
    previous_close: float | None = None
    day_bar_at: datetime | None = None
    previous_day_bar_at: datetime | None = None
    quality: SnapshotQuality = "low"
    quality_issues: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise ValueError("snapshot symbol must not be blank")
        if not self.source.strip():
            raise ValueError("snapshot source must not be blank")
        _require_aware(self.observed_at, field="observed_at")
        _require_aware(self.stale_after, field="stale_after")
        if self.stale_after <= self.observed_at:
            raise ValueError("stale_after must be later than observed_at")
        if not math.isfinite(self.bid) or not math.isfinite(self.ask):
            raise ValueError("snapshot bid/ask must be finite")
        if self.bid <= 0 or self.ask <= 0 or self.ask < self.bid:
            raise ValueError("snapshot bid/ask must be positive and non-crossed")
        for field, value in (
            ("bid_size", self.bid_size),
            ("ask_size", self.ask_size),
            ("day_volume", self.day_volume),
        ):
            if value is not None and (not math.isfinite(value) or value < 0):
                raise ValueError(f"{field} must be finite and non-negative when supplied")
        for field, value in (
            ("last_trade_price", self.last_trade_price),
            ("day_open", self.day_open),
            ("day_high", self.day_high),
            ("day_low", self.day_low),
            ("day_close", self.day_close),
            ("day_vwap", self.day_vwap),
            ("previous_close", self.previous_close),
        ):
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ValueError(f"{field} must be finite and positive when supplied")
        if self.change_percent_24h is not None and not math.isfinite(self.change_percent_24h):
            raise ValueError("change_percent_24h must be finite when supplied")
        if self.last_trade_at is not None:
            _require_aware(self.last_trade_at, field="last_trade_at")
            if (self.observed_at - self.last_trade_at).total_seconds() < -60:
                raise ValueError("last_trade_at is too far in the future")
        if self.day_bar_at is not None:
            _require_aware(self.day_bar_at, field="day_bar_at")
        if self.previous_day_bar_at is not None:
            _require_aware(self.previous_day_bar_at, field="previous_day_bar_at")
        if self.day_high is not None and self.day_low is not None:
            if self.day_high < self.day_low:
                raise ValueError("day_high must not be below day_low")
            for field, value in (("day_open", self.day_open), ("day_close", self.day_close)):
                if value is not None and not self.day_low <= value <= self.day_high:
                    raise ValueError(f"{field} must be within day_low/day_high")

    @property
    def midpoint(self) -> float:
        """Executable top-of-book midpoint."""
        return (self.bid + self.ask) / 2.0

    @property
    def spread_bps(self) -> float:
        """Top-of-book spread in basis points."""
        return (self.ask - self.bid) / self.midpoint * 10_000.0

    def age_seconds(self, now: datetime) -> float:
        """Age of the normalized observation relative to an aware timestamp."""
        return (_as_utc(now) - _as_utc(self.observed_at)).total_seconds()

    def is_stale(self, now: datetime) -> bool:
        """Return whether the observation has crossed its explicit freshness boundary."""
        return _as_utc(now) > _as_utc(self.stale_after)


class NormalizedMarketSnapshotProvider(Protocol):
    """Async boundary for current normalized market snapshots."""

    async def get_snapshot(self, symbol: str) -> MarketSnapshot:
        """Return one validated current snapshot or fail closed."""


def structural_quality(
    *,
    bid_size: float | None,
    ask_size: float | None,
    last_trade_at: datetime | None,
    last_trade_price: float | None,
    change_percent_24h: float | None,
    daily_bar_complete: bool,
) -> tuple[SnapshotQuality, tuple[str, ...]]:
    """Score observation completeness only; this is not forecast/model confidence."""

    issues: list[str] = []
    if bid_size is None or ask_size is None:
        issues.append("missing_top_book_size")
    if last_trade_at is None:
        issues.append("missing_last_trade_timestamp")
    if last_trade_price is None:
        issues.append("missing_last_trade_price")
    if change_percent_24h is None:
        issues.append("missing_24h_change")
    if not daily_bar_complete:
        issues.append("incomplete_daily_bar")

    if not issues:
        quality: SnapshotQuality = "high"
    elif len(issues) <= 2:
        quality = "medium"
    else:
        quality = "low"
    return quality, tuple(issues)


def equity_bar_session_status(
    *,
    observed_at: datetime,
    day_bar_at: datetime | None,
    previous_day_bar_at: datetime | None,
) -> EquityBarSessionStatus:
    """Check market-day provenance without guessing exchange holiday calendars.

    A missing bar timestamp is unverified rather than fabricated. A dated bar from
    the wrong session is invalid; a previous bar may be up to seven calendar days
    earlier to accommodate weekends and exchange holidays.
    """
    session_day = _as_utc(observed_at).astimezone(_EQUITY_TIMEZONE).date()
    if (
        day_bar_at is not None
        and _as_utc(day_bar_at).astimezone(_EQUITY_TIMEZONE).date() != session_day
    ):
        return "invalid"
    if previous_day_bar_at is not None:
        previous_day = _as_utc(previous_day_bar_at).astimezone(_EQUITY_TIMEZONE).date()
        gap = (session_day - previous_day).days
        if gap < 1 or gap > 7:
            return "invalid"
    if day_bar_at is None or previous_day_bar_at is None:
        return "unverified"
    return "verified"


def _require_aware(value: datetime, *, field: str) -> None:
    if value.tzinfo is None:
        raise ValueError(f"{field} must include timezone")


def _as_utc(value: datetime) -> datetime:
    _require_aware(value, field="timestamp")
    return value.astimezone(UTC)
