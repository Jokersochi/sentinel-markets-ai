"""Long-running hourly paper-trading worker.

This process deliberately has no live broker/exchange integration. It reads market data,
executes only the in-process PaperBroker, and persists virtual state to the configured database.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time

from sentinel_agents.lab.database_ledger import DatabaseLedger
from sentinel_agents.runtime import (
    DEFAULT_UNIVERSE,
    CompositeMarketDataGateway,
    DatabaseRuntimeStore,
    PaperRuntime,
)
from sentinel_agents.runtime.market_data import AsyncQuoteProvider
from sentinel_data.coingecko import CoinGeckoProvider
from sentinel_data.finnhub import FinnhubProvider
from sentinel_data.stock_provider import TwelveDataProvider

from app.core.config import Settings, get_settings
from app.core.logging import setup_logging

logger = logging.getLogger(__name__)


def build_runtime(
    settings: Settings, *, create_schema: bool = False
) -> tuple[PaperRuntime, DatabaseLedger, DatabaseRuntimeStore]:
    equity_provider: AsyncQuoteProvider | None = None
    if settings.finnhub_api_key:
        equity_provider = FinnhubProvider(settings.finnhub_api_key)
    elif settings.twelve_data_api_key:
        equity_provider = TwelveDataProvider(settings.twelve_data_api_key)

    gateway = CompositeMarketDataGateway(
        crypto_provider=CoinGeckoProvider(settings.coingecko_api_key),
        equity_provider=equity_provider,
        crypto_spread_bps=settings.paper_runtime_crypto_spread_bps,
        equity_spread_bps=settings.paper_runtime_equity_spread_bps,
    )
    ledger = DatabaseLedger(settings.database_url, create_schema=create_schema)
    store = DatabaseRuntimeStore(settings.database_url, create_schema=create_schema)
    instruments = (
        DEFAULT_UNIVERSE
        if equity_provider is not None
        else tuple(item for item in DEFAULT_UNIVERSE if item.asset_class.value == "crypto")
    )
    runtime = PaperRuntime(
        ledger=ledger,
        store=store,
        gateway=gateway,
        instruments=instruments,
    )
    return runtime, ledger, store


async def run_forever(runtime: PaperRuntime, *, interval_seconds: int) -> None:
    while True:
        try:
            summary = await runtime.run_once()
            logger.info(
                "paper runtime completed: status=%s quotes=%s/%s errors=%s",
                summary.status,
                summary.tradable_quotes,
                summary.universe_size,
                len(summary.errors),
            )
        except Exception:
            logger.exception("paper runtime iteration failed")
        delay = interval_seconds - (time.time() % interval_seconds)
        await asyncio.sleep(max(1.0, delay))


async def _async_main(args: argparse.Namespace, settings: Settings) -> None:
    runtime, ledger, store = build_runtime(settings, create_schema=args.init_schema)
    try:
        if args.once:
            summary = await runtime.run_once()
            logger.info("paper runtime one-shot completed: %s", summary.status)
        else:
            interval = args.interval or settings.paper_runtime_interval_seconds
            await run_forever(runtime, interval_seconds=interval)
    finally:
        ledger.close()
        store.close()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sentinel paper-trading runtime")
    parser.add_argument("--once", action="store_true", help="Run exactly one paper cycle")
    parser.add_argument("--interval", type=int, default=None, help="Loop cadence in seconds")
    parser.add_argument(
        "--init-schema",
        action="store_true",
        help="Create missing paper tables before running (intended for SQLite pilots/tests)",
    )
    return parser.parse_args()


def main() -> None:
    setup_logging()
    settings = get_settings()
    args = _parse_args()
    if args.interval is not None and args.interval < 60:
        raise SystemExit("--interval must be at least 60 seconds")
    asyncio.run(_async_main(args, settings))


if __name__ == "__main__":
    main()
