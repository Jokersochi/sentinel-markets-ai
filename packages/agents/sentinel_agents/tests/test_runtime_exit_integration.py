from datetime import UTC, datetime, timedelta

import pytest
from sentinel_agents.lab import AssetClass, PaperAccount, Position, Side, SQLiteLedger
from sentinel_agents.runtime import (
    InMemoryRuntimeStore,
    MarketDataBatch,
    MarketObservation,
    PaperRuntime,
    RuntimeInstrument,
)

NOW = datetime(2026, 8, 15, 18, 7, tzinfo=UTC)


class _Gateway:
    async def fetch(
        self, instruments: tuple[RuntimeInstrument, ...], *, now: datetime
    ) -> MarketDataBatch:
        observation = MarketObservation(
            captured_at=now,
            symbol="BTC/USD",
            asset_class=AssetClass.CRYPTO,
            bid=99.95,
            ask=100.05,
            source="test",
            change_percent_24h=0.0,
            market_open=True,
            synthetic_spread_bps=10.0,
        )
        return MarketDataBatch(
            quotes={"BTC/USD": observation.to_market_quote()},
            observations=(observation,),
        )


@pytest.mark.asyncio
async def test_runtime_closes_expired_random_control_and_does_not_reopen_same_cycle(
    tmp_path,
) -> None:
    ledger = SQLiteLedger(tmp_path / "runtime-exit.sqlite3")
    account = PaperAccount(
        version="v2.7",
        cash=899.9,
        fees=0.1,
        positions={
            "BTC/USD": Position(
                symbol="BTC/USD",
                side=Side.LONG,
                quantity=1.0,
                entry_price=100.0,
                stop_price=99.0,
                notional=100.0,
                opened_at=NOW - timedelta(hours=6),
                entry_fee=0.1,
            )
        },
    )
    ledger.save_account(account, NOW - timedelta(hours=6))
    store = InMemoryRuntimeStore()
    for hours_ago, price in [(3, 99.0), (2, 99.5), (1, 100.0)]:
        store.save_observations(
            [
                MarketObservation(
                    captured_at=NOW - timedelta(hours=hours_ago),
                    symbol="BTC/USD",
                    asset_class=AssetClass.CRYPTO,
                    bid=price - 0.05,
                    ask=price + 0.05,
                    source="test",
                    change_percent_24h=0.0,
                    market_open=True,
                    synthetic_spread_bps=10.0,
                )
            ]
        )
    runtime = PaperRuntime(
        ledger=ledger,
        store=store,
        gateway=_Gateway(),
        instruments=(RuntimeInstrument("BTC/USD", "BTC", AssetClass.CRYPTO),),
    )

    summary = await runtime.run_once(now=NOW)

    restored = ledger.load_account("v2.7")
    assert restored is not None
    assert restored.positions == {}
    assert summary.decisions["v2.7"].startswith("closed:random_control_time_stop")
    records = []
    while True:
        latest = ledger.latest_record()
        if latest is None:
            break
        records.append(latest.event_type)
        break
    assert "OPEN" not in records
