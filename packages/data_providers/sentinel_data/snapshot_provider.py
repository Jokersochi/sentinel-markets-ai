from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .providers import MarketQuote


class SnapshotEquityProvider:
    """Read a fail-closed equity quote snapshot produced outside the paper runtime."""

    def __init__(
        self,
        path: str | Path,
        *,
        max_age_seconds: int = 900,
        max_source_spread_pct: float = 0.0025,
    ) -> None:
        if max_age_seconds <= 0:
            raise ValueError("max_age_seconds must be positive")
        if max_source_spread_pct < 0:
            raise ValueError("max_source_spread_pct must be non-negative")
        self._path = Path(path)
        self._max_age_seconds = max_age_seconds
        self._max_source_spread_pct = max_source_spread_pct

    async def get_quote(self, symbol: str) -> MarketQuote:
        payload = self._load_payload()
        if payload.get("market_open") is not True:
            raise RuntimeError("equity snapshot market is not open")

        quotes = payload.get("quotes")
        if not isinstance(quotes, dict):
            raise ValueError("equity snapshot quotes must be an object")
        item = quotes.get(symbol.upper())
        if not isinstance(item, dict):
            raise ValueError(f"equity snapshot missing symbol: {symbol}")

        bid = _positive_float(item.get("bid"), field="bid", symbol=symbol)
        ask = _positive_float(item.get("ask"), field="ask", symbol=symbol)
        if ask < bid:
            raise ValueError(f"equity snapshot crossed quote for {symbol}")
        midpoint = (bid + ask) / 2.0
        spread_pct = (ask - bid) / midpoint
        if spread_pct > self._max_source_spread_pct:
            raise ValueError(f"equity snapshot spread too wide for {symbol}")

        timestamp = _parse_timestamp(item.get("timestamp"), symbol=symbol)
        age_seconds = (datetime.now(UTC) - timestamp).total_seconds()
        if age_seconds < -60:
            raise ValueError(f"equity snapshot timestamp is in the future for {symbol}")
        if age_seconds > self._max_age_seconds:
            raise ValueError(f"equity snapshot is stale for {symbol}")

        change = item.get("change_percent_24h", 0.0)
        try:
            change_percent_24h = float(change)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid 24h change for {symbol}") from exc

        source = payload.get("source")
        if not isinstance(source, str) or not source:
            source = "equity_snapshot"
        return MarketQuote(
            symbol=symbol.upper(),
            price=midpoint,
            source=source,
            change_percent_24h=change_percent_24h,
            bid=bid,
            ask=ask,
        )

    def _load_payload(self) -> dict[str, Any]:
        try:
            raw = self._path.read_text(encoding="utf-8")
        except OSError as exc:
            raise RuntimeError(f"equity snapshot is unavailable: {self._path}") from exc
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("equity snapshot is not valid JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError("equity snapshot root must be an object")
        if payload.get("schema_version") != 1:
            raise ValueError("unsupported equity snapshot schema")
        return payload


def _positive_float(value: object, *, field: str, symbol: str) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {field} for {symbol}") from exc
    if number <= 0:
        raise ValueError(f"invalid {field} for {symbol}")
    return number


def _parse_timestamp(value: object, *, symbol: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"equity snapshot missing timestamp for {symbol}")
    normalized = value.replace("Z", "+00:00")
    try:
        timestamp = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"invalid timestamp for {symbol}") from exc
    if timestamp.tzinfo is None:
        raise ValueError(f"timestamp must include timezone for {symbol}")
    return timestamp.astimezone(UTC)
