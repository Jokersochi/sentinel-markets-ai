from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from .market_snapshot import (
    AssetClass,
    MarketSnapshot,
    SessionState,
    equity_bar_session_status,
    structural_quality,
)
from .providers import MarketQuote


class SnapshotEquityProvider:
    """Read fail-closed executable quotes produced outside the paper runtime."""

    def __init__(
        self,
        path: str | Path,
        *,
        max_age_seconds: int = 900,
        max_source_spread_pct: float = 0.0025,
        require_market_open: bool = True,
    ) -> None:
        if max_age_seconds <= 0:
            raise ValueError("max_age_seconds must be positive")
        if max_source_spread_pct < 0:
            raise ValueError("max_source_spread_pct must be non-negative")
        self._path = Path(path)
        self._max_age_seconds = max_age_seconds
        self._max_source_spread_pct = max_source_spread_pct
        self._require_market_open = require_market_open

    async def get_snapshot(self, symbol: str) -> MarketSnapshot:
        """Return a normalized current snapshot without fabricating missing observations."""
        payload = self._load_payload()
        market_open = payload.get("market_open") is True
        if self._require_market_open and not market_open:
            raise RuntimeError("equity snapshot market is not open")

        quotes = payload.get("quotes")
        if not isinstance(quotes, dict):
            raise ValueError("market snapshot quotes must be an object")
        lookup_symbol = symbol.upper()
        item = quotes.get(lookup_symbol)
        if not isinstance(item, dict) and "/" not in lookup_symbol:
            item = quotes.get(f"{lookup_symbol}/USD")
        if not isinstance(item, dict):
            raise ValueError(f"market snapshot missing symbol: {symbol}")

        bid = _positive_float(item.get("bid"), field="bid", symbol=symbol)
        ask = _positive_float(item.get("ask"), field="ask", symbol=symbol)
        if ask < bid:
            raise ValueError(f"market snapshot crossed quote for {symbol}")
        midpoint = (bid + ask) / 2.0
        spread_pct = (ask - bid) / midpoint
        if spread_pct > self._max_source_spread_pct:
            raise ValueError(f"market snapshot spread too wide for {symbol}")

        timestamp = _parse_timestamp(item.get("timestamp"), field="timestamp", symbol=symbol)
        now = datetime.now(UTC)
        age_seconds = (now - timestamp).total_seconds()
        if age_seconds < -60:
            raise ValueError(f"market snapshot timestamp is in the future for {symbol}")
        if age_seconds > self._max_age_seconds:
            raise ValueError(f"market snapshot is stale for {symbol}")

        bid_size = _optional_positive_float(item.get("bid_size"), field="bid_size", symbol=symbol)
        ask_size = _optional_positive_float(item.get("ask_size"), field="ask_size", symbol=symbol)
        last_trade_timestamp = _optional_timestamp(
            item.get("last_trade_timestamp"), field="last_trade_timestamp", symbol=symbol
        )
        last_trade_price = _optional_positive_float(
            item.get("last_trade_price"), field="last_trade_price", symbol=symbol
        )
        change_percent_24h = _optional_float(
            item.get("change_percent_24h"), field="change_percent_24h", symbol=symbol
        )
        day_open = _optional_positive_float(item.get("day_open"), field="day_open", symbol=symbol)
        day_high = _optional_positive_float(item.get("day_high"), field="day_high", symbol=symbol)
        day_low = _optional_positive_float(item.get("day_low"), field="day_low", symbol=symbol)
        day_close = _optional_positive_float(
            item.get("day_close"), field="day_close", symbol=symbol
        )
        day_volume = _optional_non_negative_float(
            item.get("day_volume"), field="day_volume", symbol=symbol
        )
        day_vwap = _optional_positive_float(item.get("day_vwap"), field="day_vwap", symbol=symbol)
        previous_close = _optional_positive_float(
            item.get("previous_close"), field="previous_close", symbol=symbol
        )
        day_bar_at = _optional_timestamp(
            item.get("day_bar_timestamp"), field="day_bar_timestamp", symbol=symbol
        )
        previous_day_bar_at = _optional_timestamp(
            item.get("previous_day_bar_timestamp"),
            field="previous_day_bar_timestamp",
            symbol=symbol,
        )
        source = payload.get("source")
        if not isinstance(source, str) or not source:
            source = "market_snapshot"
        bar_status = (
            equity_bar_session_status(
                observed_at=timestamp,
                day_bar_at=day_bar_at,
                previous_day_bar_at=previous_day_bar_at,
            )
            if source.startswith("alpaca_iex")
            else "verified"
        )
        if bar_status == "invalid":
            # A dated but wrong-session bar must not influence signals or risk features.
            change_percent_24h = None
            day_open = day_high = day_low = day_close = None
            day_volume = day_vwap = previous_close = None
        daily_bar_complete = all(
            value is not None for value in (day_open, day_high, day_low, day_close, day_volume)
        )
        quality, quality_issues = structural_quality(
            bid_size=bid_size,
            ask_size=ask_size,
            last_trade_at=last_trade_timestamp,
            last_trade_price=last_trade_price,
            change_percent_24h=change_percent_24h,
            daily_bar_complete=daily_bar_complete,
        )

        if bar_status == "unverified":
            quality_issues = (*quality_issues, "unverified_daily_bar_sessions")
            if quality == "high":
                quality = "medium"
        elif bar_status == "invalid":
            quality_issues = (*quality_issues, "invalid_daily_bar_sessions")
            quality = "low"
        asset_class = _asset_class(item.get("asset_class"))
        session_state = _session_state(asset_class=asset_class, market_open=market_open)
        return MarketSnapshot(
            symbol=lookup_symbol,
            asset_class=asset_class,
            source=source,
            observed_at=timestamp,
            stale_after=timestamp + timedelta(seconds=self._max_age_seconds),
            session_state=session_state,
            bid=bid,
            ask=ask,
            bid_size=bid_size,
            ask_size=ask_size,
            last_trade_at=last_trade_timestamp,
            last_trade_price=last_trade_price,
            change_percent_24h=change_percent_24h,
            day_open=day_open,
            day_high=day_high,
            day_low=day_low,
            day_close=day_close,
            day_volume=day_volume,
            day_vwap=day_vwap,
            previous_close=previous_close,
            day_bar_at=day_bar_at,
            previous_day_bar_at=previous_day_bar_at,
            quality=quality,
            quality_issues=quality_issues,
        )

    async def get_quote(self, symbol: str) -> MarketQuote:
        """Backward-compatible quote projection for the existing paper runtime."""
        snapshot = await self.get_snapshot(symbol)
        if snapshot.change_percent_24h is None:
            raise ValueError(f"market snapshot missing 24h change for {symbol}")
        return MarketQuote(
            symbol=snapshot.symbol,
            price=snapshot.midpoint,
            source=snapshot.source,
            change_percent_24h=snapshot.change_percent_24h,
            bid=snapshot.bid,
            ask=snapshot.ask,
            bid_size=snapshot.bid_size,
            ask_size=snapshot.ask_size,
            timestamp=snapshot.observed_at,
            last_trade_timestamp=snapshot.last_trade_at,
        )

    def _load_payload(self) -> dict[str, Any]:
        try:
            raw = self._path.read_text(encoding="utf-8")
        except OSError as exc:
            raise RuntimeError(f"market snapshot is unavailable: {self._path}") from exc
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("market snapshot is not valid JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError("market snapshot root must be an object")
        if payload.get("schema_version") not in {1, 2}:
            raise ValueError("unsupported market snapshot schema")
        return payload


def _asset_class(value: object) -> AssetClass:
    if value in {"crypto", "stock", "etf", "forex", "commodity", "unknown"}:
        return cast(AssetClass, value)
    return "unknown"


def _session_state(*, asset_class: AssetClass, market_open: bool) -> SessionState:
    if asset_class == "crypto":
        return "continuous"
    return "open" if market_open else "closed"


def _positive_float(value: object, *, field: str, symbol: str) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {field} for {symbol}") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"invalid {field} for {symbol}")
    return number


def _optional_positive_float(value: object, *, field: str, symbol: str) -> float | None:
    if value is None:
        return None
    return _positive_float(value, field=field, symbol=symbol)


def _optional_non_negative_float(value: object, *, field: str, symbol: str) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {field} for {symbol}") from exc
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"invalid {field} for {symbol}")
    return number


def _optional_float(value: object, *, field: str, symbol: str) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {field} for {symbol}") from exc
    if not math.isfinite(number):
        raise ValueError(f"invalid {field} for {symbol}")
    return number


def _parse_timestamp(value: object, *, field: str, symbol: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"market snapshot missing {field} for {symbol}")
    normalized = value.replace("Z", "+00:00")
    try:
        timestamp = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"invalid {field} for {symbol}") from exc
    if timestamp.tzinfo is None:
        raise ValueError(f"{field} must include timezone for {symbol}")
    return timestamp.astimezone(UTC)


def _optional_timestamp(value: object, *, field: str, symbol: str) -> datetime | None:
    if value is None:
        return None
    return _parse_timestamp(value, field=field, symbol=symbol)
