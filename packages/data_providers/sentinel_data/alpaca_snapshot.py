"""Fail-closed Alpaca/IEX snapshot collection for the paper-data handoff."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from .market_snapshot import equity_bar_session_status

ALPACA_CLOCK_URL = "https://paper-api.alpaca.markets/v2/clock"
ALPACA_SNAPSHOTS_URL = "https://data.alpaca.markets/v2/stocks/snapshots"
SNAPSHOT_SOURCE = "alpaca_iex"
SNAPSHOT_SCHEMA_VERSION = 1


async def collect_alpaca_snapshot(
    *,
    api_key: str,
    secret_key: str,
    symbols: Sequence[str],
    client: httpx.AsyncClient,
    now: datetime | None = None,
    max_quote_age_seconds: int = 900,
    max_spread_bps: float = 25.0,
) -> dict[str, Any]:
    """Collect a single validated IEX snapshot without touching any order API."""
    if not api_key or not secret_key:
        raise ValueError("Alpaca data credentials are required")
    if not symbols:
        raise ValueError("at least one symbol is required")
    if max_quote_age_seconds <= 0:
        raise ValueError("max_quote_age_seconds must be positive")
    if max_spread_bps < 0:
        raise ValueError("max_spread_bps must be non-negative")

    generated_at = _as_utc(now or datetime.now(UTC))
    headers = {
        "APCA-API-KEY-ID": api_key,
        "APCA-API-SECRET-KEY": secret_key,
    }
    clock = await _get_json(client, ALPACA_CLOCK_URL, headers=headers)
    is_open = clock.get("is_open")
    if not isinstance(is_open, bool):
        raise ValueError("Alpaca clock did not include boolean is_open")

    normalized_symbols = tuple(dict.fromkeys(symbol.upper() for symbol in symbols))
    observability = _observability_payload(
        clock=clock,
        requested_symbols=normalized_symbols,
        max_quote_age_seconds=max_quote_age_seconds,
        max_spread_bps=max_spread_bps,
    )
    if not is_open:
        observability["accepted_symbols"] = []
        observability["rejected_symbols"] = {}
        observability["status"] = "market_closed"
        return _snapshot_payload(
            generated_at=generated_at,
            market_open=False,
            quotes={},
            observability=observability,
        )

    raw_response = await _get_json(
        client,
        ALPACA_SNAPSHOTS_URL,
        headers=headers,
        params={"symbols": ",".join(normalized_symbols), "feed": "iex"},
    )
    raw_snapshots = raw_response.get("snapshots", raw_response)
    if not isinstance(raw_snapshots, dict):
        raise ValueError("Alpaca snapshots response must be an object")

    quotes: dict[str, dict[str, Any]] = {}
    rejected: dict[str, str] = {}
    for symbol in normalized_symbols:
        raw_snapshot = raw_snapshots.get(symbol)
        if not isinstance(raw_snapshot, dict):
            rejected[symbol] = "missing_snapshot"
            continue
        quote, reason = _validated_quote(
            raw_snapshot,
            symbol=symbol,
            now=generated_at,
            max_quote_age_seconds=max_quote_age_seconds,
            max_spread_bps=max_spread_bps,
        )
        if quote is None:
            rejected[symbol] = reason
            continue
        quotes[symbol] = quote

    observability["accepted_symbols"] = sorted(quotes)
    observability["rejected_symbols"] = rejected
    observability["status"] = "ready" if len(quotes) == len(normalized_symbols) else "partial"
    return _snapshot_payload(
        generated_at=generated_at,
        market_open=True,
        quotes=quotes,
        observability=observability,
    )


def write_snapshot(payload: dict[str, Any], output: str | Path) -> None:
    """Atomically write a validated handoff document; never write trading state."""
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


async def _get_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    params: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = await client.get(url, headers=headers, params=params)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Alpaca response must be a JSON object")
    return payload


def _validated_quote(
    raw_snapshot: dict[str, Any],
    *,
    symbol: str,
    now: datetime,
    max_quote_age_seconds: int,
    max_spread_bps: float,
) -> tuple[dict[str, Any] | None, str]:
    latest_quote = raw_snapshot.get("latestQuote")
    if not isinstance(latest_quote, dict):
        return None, "missing_latest_quote"
    try:
        bid = float(latest_quote["bp"])
        ask = float(latest_quote["ap"])
    except (KeyError, TypeError, ValueError):
        return None, "invalid_bid_or_ask"
    if not math.isfinite(bid) or not math.isfinite(ask):
        return None, "invalid_bid_or_ask"
    if bid <= 0 or ask <= 0 or ask < bid:
        return None, "invalid_bid_or_ask"
    midpoint = (bid + ask) / 2.0
    spread_bps = (ask - bid) / midpoint * 10_000.0
    if spread_bps > max_spread_bps:
        return None, "spread_too_wide"

    timestamp = _parse_timestamp(latest_quote.get("t"))
    if timestamp is None:
        return None, "invalid_timestamp"
    age_seconds = (now - timestamp).total_seconds()
    if age_seconds < -60:
        return None, "future_timestamp"
    if age_seconds > max_quote_age_seconds:
        return None, "stale_quote"

    latest_trade = raw_snapshot.get("latestTrade")
    trade_at = _parse_timestamp(latest_trade.get("t")) if isinstance(latest_trade, dict) else None
    if trade_at is not None and (now - trade_at).total_seconds() < -60:
        return None, "future_last_trade_timestamp"

    daily_bar = raw_snapshot.get("dailyBar")
    previous_daily_bar = raw_snapshot.get("prevDailyBar")
    day_at = _parse_timestamp(daily_bar.get("t")) if isinstance(daily_bar, dict) else None
    previous_day_at = (
        _parse_timestamp(previous_daily_bar.get("t"))
        if isinstance(previous_daily_bar, dict)
        else None
    )
    bar_status = equity_bar_session_status(
        observed_at=now, day_bar_at=day_at, previous_day_bar_at=previous_day_at
    )
    # Keep valid executable top-of-book data even when the daily bars are stale,
    # but never derive a 24h change from known-invalid sessions.
    valid_daily_bar = daily_bar if bar_status != "invalid" else None
    valid_previous_bar = previous_daily_bar if bar_status != "invalid" else None
    return (
        {
            "bid": bid,
            "ask": ask,
            "bid_size": _positive_number(latest_quote.get("bs")),
            "ask_size": _positive_number(latest_quote.get("as")),
            "timestamp": timestamp.isoformat(),
            "last_trade_timestamp": trade_at.isoformat() if trade_at is not None else None,
            "last_trade_price": _nested_positive_number(latest_trade, "p"),
            "change_percent_24h": (
                _daily_change_percent(raw_snapshot) if bar_status != "invalid" else None
            ),
            "day_bar_timestamp": day_at.isoformat() if day_at is not None else None,
            "previous_day_bar_timestamp": (
                previous_day_at.isoformat() if previous_day_at is not None else None
            ),
            "day_open": _nested_positive_number(valid_daily_bar, "o"),
            "day_high": _nested_positive_number(valid_daily_bar, "h"),
            "day_low": _nested_positive_number(valid_daily_bar, "l"),
            "day_close": _nested_positive_number(valid_daily_bar, "c"),
            "day_volume": _nested_non_negative_number(valid_daily_bar, "v"),
            "day_vwap": _nested_positive_number(valid_daily_bar, "vw"),
            "previous_close": _nested_positive_number(valid_previous_bar, "c"),
            # The stock-data endpoint also serves ETFs; do not infer asset taxonomy here.
            "asset_class": "unknown",
        },
        "",
    )


def _daily_change_percent(raw_snapshot: dict[str, Any]) -> float | None:
    daily_bar = raw_snapshot.get("dailyBar")
    previous_daily_bar = raw_snapshot.get("prevDailyBar")
    close = _nested_positive_number(daily_bar, "c")
    previous_close = _nested_positive_number(previous_daily_bar, "c")
    if close is None or previous_close is None:
        return None
    return (close / previous_close - 1.0) * 100.0


def _nested_timestamp(value: object, key: str) -> str | None:
    if not isinstance(value, dict):
        return None
    parsed = _parse_timestamp(value.get(key))
    return parsed.isoformat() if parsed is not None else None


def _nested_positive_number(value: object, key: str) -> float | None:
    if not isinstance(value, dict):
        return None
    return _positive_number(value.get(key))


def _nested_non_negative_number(value: object, key: str) -> float | None:
    if not isinstance(value, dict):
        return None
    return _non_negative_number(value.get(key))


def _positive_number(value: object) -> float | None:
    number = _number(value)
    if number is None or number <= 0:
        return None
    return number


def _non_negative_number(value: object) -> float | None:
    number = _number(value)
    if number is None or number < 0:
        return None
    return number


def _number(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _snapshot_payload(
    *,
    generated_at: datetime,
    market_open: bool,
    quotes: dict[str, dict[str, Any]],
    observability: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "generated_at": generated_at.isoformat(),
        "market_open": market_open,
        "source": SNAPSHOT_SOURCE,
        "quotes": quotes,
        "observability": observability,
    }


def _observability_payload(
    *,
    clock: dict[str, Any],
    requested_symbols: Sequence[str],
    max_quote_age_seconds: int,
    max_spread_bps: float,
) -> dict[str, Any]:
    return {
        "feed": "iex",
        "market_clock_timestamp": clock.get("timestamp"),
        "next_open": clock.get("next_open"),
        "next_close": clock.get("next_close"),
        "requested_symbols": list(requested_symbols),
        "quote_max_age_seconds": max_quote_age_seconds,
        "quote_max_spread_bps": max_spread_bps,
    }


def _parse_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return value.astimezone(UTC)
