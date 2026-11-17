from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class SnapshotFreshness:
    ready: bool
    reason: str
    generated_age_seconds: float | None
    market_open: bool | None
    fresh_equity_quotes: int


def _parse_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def evaluate_snapshot(
    payload: dict[str, Any],
    *,
    now: datetime,
    max_age_seconds: float,
    min_fresh_equity_quotes: int,
) -> SnapshotFreshness:
    generated_at = _parse_timestamp(payload.get("generated_at"))
    if generated_at is None:
        return SnapshotFreshness(False, "missing_generated_at", None, None, 0)

    raw_generated_age = (now.astimezone(UTC) - generated_at).total_seconds()
    # Match the producer's 60-second tolerance for clock skew. A snapshot
    # farther in the future must never qualify as fresh.
    if raw_generated_age < -60:
        return SnapshotFreshness(False, "snapshot_from_future", raw_generated_age, None, 0)
    generated_age = max(0.0, raw_generated_age)
    market_open_raw = payload.get("market_open")
    market_open = market_open_raw if isinstance(market_open_raw, bool) else None

    if generated_age > max_age_seconds:
        return SnapshotFreshness(
            False,
            "snapshot_stale",
            generated_age,
            market_open,
            0,
        )

    if market_open is False:
        return SnapshotFreshness(True, "fresh_closed_market_snapshot", generated_age, False, 0)
    if market_open is not True:
        return SnapshotFreshness(False, "missing_market_open", generated_age, market_open, 0)

    quotes = payload.get("quotes")
    if not isinstance(quotes, dict):
        return SnapshotFreshness(False, "missing_quotes", generated_age, True, 0)

    source = payload.get("source")
    fresh_equity = 0
    for symbol, raw_quote in quotes.items():
        if not isinstance(raw_quote, dict):
            continue
        asset_class = raw_quote.get("asset_class")
        explicit_equity = asset_class in {"stock", "etf", "equity"}
        alpaca_unknown_equity = (
            source == "alpaca_iex"
            and asset_class in {None, "unknown"}
            and isinstance(symbol, str)
            and "/" not in symbol
        )
        if not (explicit_equity or alpaca_unknown_equity):
            continue
        timestamp = _parse_timestamp(raw_quote.get("timestamp"))
        if timestamp is None:
            continue
        age = (now.astimezone(UTC) - timestamp).total_seconds()
        # A future-dated quote outside the producer's clock-skew allowance
        # cannot satisfy the minimum fresh-equity coverage requirement.
        if -60 <= age <= max_age_seconds:
            fresh_equity += 1

    if fresh_equity < min_fresh_equity_quotes:
        return SnapshotFreshness(
            False,
            "insufficient_fresh_equity_quotes",
            generated_age,
            True,
            fresh_equity,
        )

    return SnapshotFreshness(True, "fresh_open_market_snapshot", generated_age, True, fresh_equity)


def _load(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check PAPER market snapshot freshness")
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--max-age-seconds", type=float, default=120.0)
    parser.add_argument("--min-fresh-equity-quotes", type=int, default=12)
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    result = evaluate_snapshot(
        _load(args.snapshot),
        now=datetime.now(tz=UTC),
        max_age_seconds=args.max_age_seconds,
        min_fresh_equity_quotes=args.min_fresh_equity_quotes,
    )
    print(
        json.dumps(
            {
                "ready": result.ready,
                "reason": result.reason,
                "generated_age_seconds": result.generated_age_seconds,
                "market_open": result.market_open,
                "fresh_equity_quotes": result.fresh_equity_quotes,
            },
            sort_keys=True,
        )
    )
    return 0 if result.ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
