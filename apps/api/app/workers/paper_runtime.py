"""Long-running hourly paper-trading worker.

This process deliberately has no live broker/exchange integration. It reads market data,
executes only the in-process PaperBroker, and persists virtual state to the configured database.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Protocol

from sentinel_agents.lab.database_ledger import DatabaseLedger
from sentinel_agents.runtime import (
    DEFAULT_UNIVERSE,
    CompositeMarketDataGateway,
    DatabaseRuntimeStore,
    MarketObservation,
    PaperRuntime,
    RuntimeStore,
)
from sentinel_agents.runtime.market_data import AsyncQuoteProvider, V29_UNIVERSE
from sentinel_data.coingecko import CoinGeckoProvider
from sentinel_data.finnhub import FinnhubProvider
from sentinel_data.kraken_topbook import KrakenExecutableCryptoProvider
from sentinel_data.snapshot_provider import SnapshotEquityProvider
from sentinel_data.stock_provider import TwelveDataProvider

from app.core.config import Settings, get_settings
from app.core.logging import setup_logging

logger = logging.getLogger(__name__)


class HourlyHistoryProvider(Protocol):
    async def get_hourly_history(
        self, symbol: str, *, hours: int = 72
    ) -> list[tuple[datetime, float]]: ...


def build_runtime(
    settings: Settings, *, create_schema: bool = False
) -> tuple[PaperRuntime, DatabaseLedger, DatabaseRuntimeStore]:
    equity_provider: AsyncQuoteProvider | None = None
    crypto_provider: AsyncQuoteProvider

    # Crypto execution data is intentionally independent from the equity handoff.
    # Public Kraken top-of-book data is available 24/7 and carries executable
    # bid/ask sizes plus a recent-trade timestamp, so stale/closed ETF data cannot
    # freeze BTC/ETH/SOL PAPER trading.
    crypto_provider = KrakenExecutableCryptoProvider(settings.coingecko_api_key)
    logger.info("paper runtime crypto source: Kraken public executable top book (read only)")

    if settings.paper_equity_snapshot_path:
        snapshot_spread_pct = settings.paper_equity_snapshot_max_spread_bps / 10_000.0
        equity_provider = SnapshotEquityProvider(
            settings.paper_equity_snapshot_path,
            max_age_seconds=min(settings.paper_equity_snapshot_max_age_seconds, 120),
            max_source_spread_pct=snapshot_spread_pct,
            require_market_open=True,
        )
        logger.info("paper runtime equity source: fail-closed executable snapshot bridge")
    else:
        if settings.finnhub_api_key:
            equity_provider = FinnhubProvider(settings.finnhub_api_key)
            logger.info("paper runtime equity source: finnhub")
        elif settings.twelve_data_api_key:
            equity_provider = TwelveDataProvider(settings.twelve_data_api_key)
            logger.info("paper runtime equity source: twelve_data")

    gateway = CompositeMarketDataGateway(
        crypto_provider=crypto_provider,
        equity_provider=equity_provider,
        crypto_spread_bps=settings.paper_runtime_crypto_spread_bps,
        equity_spread_bps=settings.paper_runtime_equity_spread_bps,
    )
    ledger = DatabaseLedger(settings.database_url, create_schema=create_schema)
    store = DatabaseRuntimeStore(settings.database_url, create_schema=create_schema)

    # Fetch the forward-only v2.9 crypto additions alongside the frozen v2.8 universe.
    # PaperRuntime scopes v2-v2.8 and existing v3.x decisions back to DEFAULT_UNIVERSE,
    # so their historical experiment remains unchanged while v2.9 gets more 24/7
    # opportunities from the expanded crypto set.
    instruments = V29_UNIVERSE
    if equity_provider is None:
        logger.warning(
            "paper runtime equity provider is not configured; keeping full %s-asset universe "
            "and failing ETF quotes closed",
            len(V29_UNIVERSE),
        )

    runtime = PaperRuntime(
        ledger=ledger,
        store=store,
        gateway=gateway,
        instruments=instruments,
    )
    return runtime, ledger, store


async def warm_start_crypto_history(
    settings: Settings,
    store: RuntimeStore,
    *,
    hours: int,
    history_provider: HourlyHistoryProvider | None = None,
) -> int:
    """Backfill missing crypto samples without replacing any live observations."""
    if hours <= 0:
        return 0
    provider = history_provider or CoinGeckoProvider(settings.coingecko_api_key)
    seeded_count = 0
    spread_bps = settings.paper_runtime_crypto_spread_bps

    for instrument in V29_UNIVERSE:
        if instrument.asset_class.value != "crypto":
            continue
        existing = store.load_history(instrument.symbol, limit=hours)
        missing = hours - len(existing)
        if missing <= 0:
            continue
        cutoff = _as_utc(existing[0].captured_at) if existing else datetime.now(UTC)
        try:
            points = await provider.get_hourly_history(instrument.provider_symbol, hours=hours)
        except Exception as exc:
            logger.warning("paper history warm-start failed for %s: %s", instrument.symbol, exc)
            continue
        points = sorted(points, key=lambda item: item[0])
        candidates: list[MarketObservation] = []
        for index, (captured_at, price) in enumerate(points):
            captured_at = _as_utc(captured_at)
            if captured_at >= cutoff or price <= 0:
                continue
            reference_price = points[index - 24][1] if index >= 24 else None
            change_percent_24h = (
                (price / reference_price - 1.0) * 100.0
                if reference_price is not None and reference_price > 0
                else 0.0
            )
            half_spread = price * spread_bps / 20_000.0
            candidates.append(
                MarketObservation(
                    captured_at=captured_at,
                    symbol=instrument.symbol,
                    asset_class=instrument.asset_class,
                    bid=price - half_spread,
                    ask=price + half_spread,
                    source="coingecko_history",
                    change_percent_24h=change_percent_24h,
                    market_open=True,
                    synthetic_spread_bps=spread_bps,
                )
            )
        selected = candidates[-missing:]
        store.save_observations(selected)
        seeded_count += len(selected)
    return seeded_count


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
        if args.warm_start_hours:
            seeded = await warm_start_crypto_history(settings, store, hours=args.warm_start_hours)
            logger.info("paper runtime warm-start seeded %s historical samples", seeded)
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
    parser.add_argument(
        "--warm-start-hours",
        type=int,
        default=0,
        help="Backfill up to this many CoinGecko hourly crypto samples before running",
    )
    return parser.parse_args()


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def main() -> None:
    setup_logging()
    settings = get_settings()
    args = _parse_args()
    if args.interval is not None and args.interval < 60:
        raise SystemExit("--interval must be at least 60 seconds")
    if not 0 <= args.warm_start_hours <= 168:
        raise SystemExit("--warm-start-hours must be between 0 and 168")
    asyncio.run(_async_main(args, settings))


if __name__ == "__main__":
    main()
