"""Refresh the paper-only Alpaca/IEX ETF snapshot used by the hourly pilot."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
from pathlib import Path
from typing import Any

import httpx
from sentinel_agents.runtime import DEFAULT_UNIVERSE
from sentinel_data.alpaca_snapshot import collect_alpaca_snapshot, write_snapshot

DEFAULT_MIN_OPEN_MARKET_COVERAGE = 0.75


def _frozen_equity_symbols() -> tuple[str, ...]:
    return tuple(
        instrument.provider_symbol
        for instrument in DEFAULT_UNIVERSE
        if instrument.asset_class.value == "etf"
    )


def _snapshot_publishable(
    payload: dict[str, Any],
    *,
    expected_count: int,
    min_coverage_fraction: float,
) -> bool:
    if expected_count <= 0:
        raise ValueError("expected_count must be positive")
    if not 0.0 < min_coverage_fraction <= 1.0:
        raise ValueError("min_coverage_fraction must be in (0, 1]")
    if not payload.get("market_open"):
        return True

    quotes = payload.get("quotes")
    if not isinstance(quotes, dict):
        return False

    coverage_fraction = len(quotes) / expected_count
    observability = payload.get("observability")
    if isinstance(observability, dict):
        observability["coverage_fraction"] = coverage_fraction
        observability["minimum_publish_coverage_fraction"] = min_coverage_fraction
        observability["minimum_required_symbols"] = math.ceil(
            expected_count * min_coverage_fraction
        )

    return coverage_fraction >= min_coverage_fraction


async def _async_main(args: argparse.Namespace) -> int:
    symbols = _frozen_equity_symbols()
    async with httpx.AsyncClient(timeout=15.0) as client:
        payload = await collect_alpaca_snapshot(
            api_key=os.environ.get("APCA_API_KEY_ID", ""),
            secret_key=os.environ.get("APCA_API_SECRET_KEY", ""),
            symbols=symbols,
            client=client,
            max_quote_age_seconds=args.max_quote_age_seconds,
            max_spread_bps=args.max_spread_bps,
        )

    quotes = payload["quotes"]
    if not _snapshot_publishable(
        payload,
        expected_count=len(symbols),
        min_coverage_fraction=args.min_coverage_fraction,
    ):
        print(json.dumps(payload["observability"], indent=2, sort_keys=True))
        print("refusing to publish an open-market snapshot below minimum quote coverage")
        return 2

    if payload["market_open"] and len(quotes) != len(symbols):
        print(
            "publishing fail-closed partial snapshot: "
            f"{len(quotes)}/{len(symbols)} symbols passed quote-quality gates"
        )

    write_snapshot(payload, args.output)
    print(json.dumps(payload["observability"], indent=2, sort_keys=True))
    return 0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh the Sentinel paper-market-data snapshot")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-quote-age-seconds", type=int, default=900)
    parser.add_argument("--max-spread-bps", type=float, default=25.0)
    parser.add_argument(
        "--min-coverage-fraction",
        type=float,
        default=DEFAULT_MIN_OPEN_MARKET_COVERAGE,
        help="Minimum fraction of the frozen equity universe required for open-market publish",
    )
    return parser.parse_args()


def main() -> None:
    raise SystemExit(asyncio.run(_async_main(_parse_args())))


if __name__ == "__main__":
    main()
