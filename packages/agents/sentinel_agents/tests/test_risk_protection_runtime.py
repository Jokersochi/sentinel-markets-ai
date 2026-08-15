from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sentinel_agents.lab import AssetClass, PaperAccount, Position, RiskEngine, Side, SQLiteLedger
from sentinel_agents.lab.strategies import SPECS
from sentinel_agents.runtime import (
    InMemoryRuntimeStore,
    MarketDataBatch,
    MarketObservation,
    PaperRuntime,
    RuntimeInstrument,
)

NOW = datetime(2026, 8, 15, 18, 7, tzinfo=UTC)


class _Gateway:
    def __init__(self, *, price: float) -> None:
        self.price = price

    async def fetch(
        self, instruments: Sequence[RuntimeInstrument], *, now: datetime
    ) -> MarketDataBatch:
        observation = MarketObservation(
            captured_at=now,
            symbol="BTC/USD",
            asset_class=AssetClass.CRYPTO,
            bid=self.price - 0.05,
            ask=self.price + 0.05,
            source="test",
            change_percent_24h=0.0,
            market_open=True,
            synthetic_spread_bps=10.0,
        )
        return MarketDataBatch(
            quotes={"BTC/USD": observation.to_market_quote()},
            observations=(observation,),
        )


def test_equity_keeps_position_notional_when_quote_is_temporarily_missing() -> None:
    account = PaperAccount(
        version="v2.1",
        cash=500.0,
        positions={
            "BTC/USD": Position(
                symbol="BTC/USD",
                side=Side.LONG,
                quantity=5.0,
                entry_price=100.0,
                stop_price=90.0,
                notional=500.0,
                opened_at=NOW,
                entry_fee=0.5,
            )
        },
    )

    assert account.equity({}) == pytest.approx(1000.0)


def test_max_drawdown_has_priority_over_daily_and_weekly_stops() -> None:
    account = PaperAccount(
        version="v2.1",
        peak_equity=1000.0,
        risk_day="2026-08-15",
        day_start_equity=1000.0,
        risk_week="2026-W33",
        week_start_equity=1000.0,
    )

    result = RiskEngine().evaluate_protection(
        account=account,
        current_equity=930.0,
        limits=SPECS["v2.1"].limits,
        now=NOW,
    )

    assert result.state == "max_drawdown"
    assert result.changed
    assert account.protection_state == "max_drawdown"


def test_daily_stop_is_latched_until_next_utc_day() -> None:
    account = PaperAccount(
        version="v2.1",
        peak_equity=1000.0,
        risk_day="2026-08-15",
        day_start_equity=1000.0,
        risk_week="2026-W33",
        week_start_equity=1000.0,
    )
    risk = RiskEngine()

    triggered = risk.evaluate_protection(
        account=account,
        current_equity=984.0,
        limits=SPECS["v2.1"].limits,
        now=NOW,
    )
    recovered = risk.evaluate_protection(
        account=account,
        current_equity=999.0,
        limits=SPECS["v2.1"].limits,
        now=NOW + timedelta(hours=1),
    )
    reset = risk.evaluate_protection(
        account=account,
        current_equity=999.0,
        limits=SPECS["v2.1"].limits,
        now=NOW + timedelta(days=1),
    )

    assert triggered.state == "daily_stop"
    assert recovered.state == "daily_stop"
    assert reset.state is None
    assert reset.changed
    assert account.day_start_equity == pytest.approx(999.0)


@pytest.mark.asyncio
async def test_runtime_closes_and_blocks_account_after_daily_stop(tmp_path: Path) -> None:
    ledger = SQLiteLedger(tmp_path / "risk-runtime.sqlite3")
    account = PaperAccount(
        version="v2.1",
        cash=499.5,
        fees=0.5,
        peak_equity=1000.0,
        risk_day="2026-08-15",
        day_start_equity=1000.0,
        risk_week="2026-W33",
        week_start_equity=1000.0,
        positions={
            "BTC/USD": Position(
                symbol="BTC/USD",
                side=Side.LONG,
                quantity=5.0,
                entry_price=100.0,
                stop_price=90.0,
                notional=500.0,
                opened_at=NOW - timedelta(hours=1),
                entry_fee=0.5,
                initial_stop_price=90.0,
                initial_risk_at_stop=50.0,
                entry_reason="test",
            )
        },
    )
    ledger.save_account(account, NOW - timedelta(hours=1))
    store = InMemoryRuntimeStore()
    runtime = PaperRuntime(
        ledger=ledger,
        store=store,
        gateway=_Gateway(price=96.8),
        instruments=(RuntimeInstrument("BTC/USD", "BTC", AssetClass.CRYPTO),),
    )

    summary = await runtime.run_once(now=NOW)

    restored = ledger.load_account("v2.1")
    assert restored is not None
    assert restored.positions == {}
    assert restored.protection_state == "daily_stop"
    assert summary.decisions["v2.1"] == "blocked:daily_stop"
    assert restored.realized_pnl < 0

    runtime.gateway = _Gateway(price=100.0)
    same_day = await runtime.run_once(now=NOW + timedelta(hours=1))
    restored_same_day = ledger.load_account("v2.1")
    assert restored_same_day is not None
    assert restored_same_day.protection_state == "daily_stop"
    assert restored_same_day.positions == {}
    assert same_day.decisions["v2.1"] == "blocked:daily_stop"

    next_day = await runtime.run_once(now=NOW + timedelta(days=1))
    restored_next_day = ledger.load_account("v2.1")
    assert restored_next_day is not None
    assert restored_next_day.protection_state is None
    assert not next_day.decisions["v2.1"].startswith("blocked:")
