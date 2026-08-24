"""Refresh the paper-only Alpaca/IEX ETF snapshot used by the hourly pilot."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

import httpx
from sentinel_agents.runtime import DEFAULT_UNIVERSE
from sentinel_data.alpaca_snapshot import collect_alpaca_snapshot, write_snapshot


def _frozen_equity_symbols() -> tuple[str, ...]:
    return tuple(
        instrument.provider_symbol
        for instrument in DEFAULT_UNIVERSE
        if instrument.asset_class.value == "etf"
    )


async def _async_main(args: argparse.Namespace) -> int:
    async with httpx.AsyncClient(timeout=15.0) as client:
        payload = await collect_alpaca_snapshot(
            api_key=os.environ.get("APCA_API_KEY_ID", ""),
            secret_key=os.environ.get("APCA_API_SECRET_KEY", ""),
            symbols=_frozen_equity_symbols(),
            client=client,
            max_quote_age_seconds=args.max_quote_age_seconds,
            max_spread_bps=args.max_spread_bps,
        )

    quotes = payload["quotes"]
    if payload["market_open"] and len(quotes) != len(_frozen_equity_symbols()):
        print(json.dumps(payload["observability"], indent=2, sort_keys=True))
        print("refusing to publish a partial open-market paper snapshot")
        return 2

    write_snapshot(payload, args.output)
    print(json.dumps(payload["observability"], indent=2, sort_keys=True))
    return 0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh the Sentinel paper-market-data snapshot")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-quote-age-seconds", type=int, default=900)
    parser.add_argument("--max-spread-bps", type=float, default=25.0)
    return parser.parse_args()


def main() -> None:
    raise SystemExit(asyncio.run(_async_main(_parse_args())))


if __name__ == "__main__":
    main()
