from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.config import Settings
from app.workers.paper_runtime import build_runtime, warm_start_crypto_history
from sentinel_agents.lab import AssetClass
from sentinel_agents.runtime import (
    CompositeMarketDataGateway,
    InMemoryRuntimeStore,
    MarketObservation,
)
from sentinel_data.kraken_topbook import KrakenExecutableCryptoProvider
from sentinel_data.snapshot_provider import SnapshotEquityProvider
from sqlalchemy import create_engine, inspect

NOW = datetime(2026, 8, 15, 5, 30, tzinfo=UTC)


def test_build_runtime_can_initialize_sqlite_pilot_schema(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'paper-pilot.db'}"
    settings = Settings(database_url=database_url, cors_origins=["https://example.test"])

    _, ledger, store = build_runtime(settings, create_schema=True)
    engine = create_engine(database_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert {
            "paper_ledger_events",
            "paper_account_state",
            "paper_market_snapshots",
            "paper_runtime_runs",
        } <= tables
    finally:
        engine.dispose()
        ledger.close()
        store.close()


def test_build_runtime_keeps_crypto_live_when_equity_snapshot_is_configured(
    tmp_path: Path,
) -> None:
    database_url = f"sqlite:///{tmp_path / 'paper-24x7.db'}"
    settings = Settings(
        database_url=database_url,
        cors_origins=["https://example.test"],
        paper_equity_snapshot_path=str(tmp_path / "market_snapshot.json"),
    )

    runtime, ledger, store = build_runtime(settings, create_schema=True)
    try:
        assert isinstance(runtime.gateway, CompositeMarketDataGateway)
        assert isinstance(runtime.gateway.crypto_provider, KrakenExecutableCryptoProvider)
        assert isinstance(runtime.gateway.equity_provider, SnapshotEquityProvider)
    finally:
        ledger.close()
        store.close()


class _FakeHistoryProvider:
    async def get_hourly_history(
        self, symbol: str, *, hours: int = 72
    ) -> list[tuple[datetime, float]]:
        if symbol != "BTC":
            return []
        return [(NOW - timedelta(hours=hours - index), 100.0 + index) for index in range(hours)]


@pytest.mark.asyncio
async def test_warm_start_adds_only_missing_history_before_live_sample() -> None:
    store = InMemoryRuntimeStore()
    store.save_observations(
        [
            MarketObservation(
                captured_at=NOW,
                symbol="BTC/USD",
                asset_class=AssetClass.CRYPTO,
                bid=199.95,
                ask=200.05,
                source="live",
                change_percent_24h=1.0,
                market_open=True,
                synthetic_spread_bps=5.0,
            )
        ]
    )
    settings = Settings(cors_origins=["https://example.test"])
    seeded = await warm_start_crypto_history(
        settings,
        store,
        hours=8,
        history_provider=_FakeHistoryProvider(),
    )

    history = store.load_history("BTC/USD", limit=20)
    assert seeded == 7
    assert len(history) == 8
    assert history[-1].source == "live"
    assert all(item.captured_at < NOW for item in history[:-1])
