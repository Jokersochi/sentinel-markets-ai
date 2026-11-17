from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sentinel_agents.lab import (
    SPECS,
    AssetClass,
    DataQualityPolicy,
    MarketQuote,
    PaperAccount,
)
from sentinel_agents.lab.database_ledger import DatabaseLedger
from sentinel_agents.runtime import (
    CompositeMarketDataGateway,
    FeatureBuilder,
    InMemoryRuntimeStore,
    MarketDataBatch,
    MarketObservation,
    PaperRuntime,
    RuntimeInstrument,
    normalize_provider_quote,
)
from sentinel_agents.runtime.market_data import is_us_regular_session
from sentinel_data.providers import MarketQuote as ProviderQuote
from sentinel_data.snapshot_provider import SnapshotEquityProvider

NOW = datetime(2026, 8, 15, 6, 0, tzinfo=UTC)


def _observation(symbol: str, price: float, offset: int, change: float = 2.0) -> MarketObservation:
    return MarketObservation(
        captured_at=NOW + timedelta(hours=offset),
        symbol=symbol,
        asset_class=AssetClass.CRYPTO,
        bid=price - 0.025,
        ask=price + 0.025,
        source="test",
        change_percent_24h=change,
        market_open=True,
        synthetic_spread_bps=5.0,
    )


def test_normalize_provider_quote_builds_synthetic_bid_ask() -> None:
    instrument = RuntimeInstrument("BTC/USD", "BTC", AssetClass.CRYPTO)
    source = ProviderQuote(symbol="BTC", price=100.0, source="test", change_percent_24h=1.0)
    quote, observation = normalize_provider_quote(
        source,
        instrument=instrument,
        now=NOW,
        spread_bps=5.0,
        market_open=True,
    )
    assert quote.bid == pytest.approx(99.975)
    assert quote.ask == pytest.approx(100.025)
    assert observation.synthetic_spread_bps == 5.0
    assert observation.source == "test"


def test_normalize_provider_quote_preserves_valid_provider_bid_ask() -> None:
    instrument = RuntimeInstrument("SPY", "SPY", AssetClass.ETF)
    source = ProviderQuote(
        symbol="SPY",
        price=100.0,
        source="alpaca_iex",
        change_percent_24h=1.0,
        bid=99.98,
        ask=100.02,
    )

    quote, observation = normalize_provider_quote(
        source,
        instrument=instrument,
        now=NOW,
        spread_bps=3.0,
        market_open=True,
    )

    assert quote.bid == pytest.approx(99.98)
    assert quote.ask == pytest.approx(100.02)
    assert observation.synthetic_spread_bps == pytest.approx(4.0)


@pytest.mark.asyncio
async def test_runtime_gateway_reads_original_bid_ask_from_fresh_snapshot(tmp_path: Path) -> None:
    timestamp = datetime.now(UTC)
    snapshot_path = tmp_path / "market_snapshot.json"
    snapshot_path.write_text(
        (
            '{"schema_version":1,"generated_at":"2026-08-24T14:07:00+00:00",'
            '"market_open":true,"source":"alpaca_iex","quotes":{"SPY":'
            '{"bid":500.0,"ask":500.1,"timestamp":"'
            f"{timestamp.isoformat()}"
            '","change_percent_24h":1.0}}}'
        ),
        encoding="utf-8",
    )
    gateway = CompositeMarketDataGateway(
        crypto_provider=SnapshotEquityProvider(snapshot_path),
        equity_provider=SnapshotEquityProvider(snapshot_path),
    )

    batch = await gateway.fetch(
        (RuntimeInstrument("SPY", "SPY", AssetClass.ETF),),
        now=datetime(2026, 8, 24, 14, 7, tzinfo=UTC),
    )

    assert batch.errors == {}
    assert batch.quotes["SPY"].bid == pytest.approx(500.0)
    assert batch.quotes["SPY"].ask == pytest.approx(500.1)
    assert batch.observations[0].source == "alpaca_iex"


def test_us_regular_session_is_closed_on_saturday() -> None:
    assert NOW.weekday() == 5
    assert not is_us_regular_session(NOW)


def test_feature_builder_detects_reliable_trend_after_warmup() -> None:
    history = [_observation("BTC/USD", 100.0 + offset * 2.0, offset) for offset in range(6)]
    feature = FeatureBuilder().build("BTC/USD", history)
    assert feature.feature_flags["reliable"]
    assert feature.trend_score > 0.55
    assert feature.absolute_trend_positive


def test_existing_etf_position_does_not_execute_when_market_is_closed() -> None:
    quote = MarketQuote(
        symbol="SPY",
        asset_class=AssetClass.ETF,
        timestamp=NOW,
        bid=500.0,
        ask=500.1,
        market_open=False,
        last_trade_timestamp=NOW,
    )
    result = DataQualityPolicy().check_existing_position(quote, NOW)
    assert not result.tradable
    assert result.reason == "position_market_closed"


def test_database_ledger_round_trip_and_chain(tmp_path: Path) -> None:
    ledger = DatabaseLedger(f"sqlite:///{tmp_path / 'paper.db'}", create_schema=True)
    account = PaperAccount(version="v2.1", cash=875.0)
    ledger.append(timestamp=NOW, version="v2.1", event_type="TEST", payload={"ok": True})
    ledger.save_account(account, NOW)
    restored = ledger.load_account("v2.1")
    assert restored is not None
    assert restored.cash == 875.0
    assert ledger.verify_chain()
    ledger.close()


class _FakeGateway:
    async def fetch(
        self, instruments: Sequence[RuntimeInstrument], *, now: datetime
    ) -> MarketDataBatch:
        quotes: dict[str, MarketQuote] = {}
        observations: list[MarketObservation] = []
        for index, instrument in enumerate(instruments):
            price = 100.0 + index * 10.0
            observation = MarketObservation(
                captured_at=now,
                symbol=instrument.symbol,
                asset_class=instrument.asset_class,
                bid=price - 0.025,
                ask=price + 0.025,
                source="fake",
                change_percent_24h=2.0 + index,
                market_open=True,
                synthetic_spread_bps=5.0,
            )
            observations.append(observation)
            quotes[instrument.symbol] = observation.to_market_quote()
        return MarketDataBatch(quotes=quotes, observations=tuple(observations))


@pytest.mark.asyncio
async def test_runtime_persists_all_strategy_accounts(tmp_path: Path) -> None:
    instruments = (
        RuntimeInstrument("BTC/USD", "BTC", AssetClass.CRYPTO),
        RuntimeInstrument("ETH/USD", "ETH", AssetClass.CRYPTO),
        RuntimeInstrument("SOL/USD", "SOL", AssetClass.CRYPTO),
    )
    ledger = DatabaseLedger(f"sqlite:///{tmp_path / 'runtime.db'}", create_schema=True)
    store = InMemoryRuntimeStore()
    runtime = PaperRuntime(
        ledger=ledger,
        store=store,
        gateway=_FakeGateway(),
        instruments=instruments,
    )
    summary = await runtime.run_once(now=NOW)
    assert summary.status in {"ok", "degraded"}
    assert len(store.observations) == 3
    assert len(store.runs) == 1
    assert summary.decisions["v3.10"].startswith("forward_cost_quality_gate; gate_outcomes=")
    assert "missing_eligible_market_inputs:" in summary.decisions["v3.10"]
    for version in SPECS:
        assert ledger.load_account(version) is not None
    latest = ledger.latest_record()
    assert latest is not None
    assert latest.event_type == "CHECKPOINT"
    assert ledger.verify_chain()
    ledger.close()
