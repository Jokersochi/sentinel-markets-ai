"""Forward-only PAPER cooldown regression coverage; frozen versions stay untouched."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sentinel_agents.lab import (
    Action,
    AssetClass,
    MarketQuote,
    PaperAccount,
    PaperTradingEngine,
    Side,
    SQLiteLedger,
    StrategyDecision,
)
from sentinel_agents.lab.database_ledger import DatabaseLedger
from sentinel_agents.lab.reentry_cooldown import (
    V35_REENTRY_COOLDOWN,
    active_v35_cooldown,
    deserialize_v35_cooldowns,
)
from sentinel_agents.runtime import (
    InMemoryRuntimeStore,
    MarketDataBatch,
    MarketObservation,
    PaperRuntime,
    RuntimeInstrument,
)

NOW = datetime(2026, 11, 3, 10, 0, tzinfo=UTC)


def _quote(symbol: str, now: datetime) -> MarketQuote:
    return MarketQuote(
        symbol=symbol,
        asset_class=AssetClass.CRYPTO,
        timestamp=now,
        bid=100.0,
        ask=100.05,
        bid_size=1000.0,
        ask_size=1000.0,
        last_trade_timestamp=now,
    )


def _decision(version: str, symbol: str = "BTC/USD") -> StrategyDecision:
    return StrategyDecision(
        version=version,
        action=Action.OPEN,
        symbol=symbol,
        side=Side.LONG,
        reason="test_entry",
        stop_distance_pct=0.02,
        risk_fraction=0.002,
        notional_fraction=0.10,
    )


def _open(engine: PaperTradingEngine, account: PaperAccount, now: datetime) -> None:
    engine.execute_open(
        account=account,
        decision=_decision(account.version),
        quote=_quote("BTC/USD", now),
        now=now,
    )
    assert "BTC/USD" in account.positions


@pytest.mark.parametrize("event_type", ["SIGNAL_CLOSE", "STOP_CLOSE"])
def test_v35_close_sets_six_hour_symbol_cooldown(tmp_path: Path, event_type: str) -> None:
    ledger = SQLiteLedger(tmp_path / "cooldown.db")
    engine = PaperTradingEngine(ledger)
    account = PaperAccount(version="v3.5")
    _open(engine, account, NOW)
    closed_at = NOW + timedelta(minutes=1)

    engine.execute_close(
        account=account,
        symbol="BTC/USD",
        quote=_quote("BTC/USD", closed_at),
        now=closed_at,
        reason="test_exit",
        event_type=event_type,
    )

    until = closed_at + V35_REENTRY_COOLDOWN
    assert account.reentry_cooldown_until["BTC/USD"] == until
    assert active_v35_cooldown(account, "BTC/USD", until - timedelta(seconds=1)) == until
    assert active_v35_cooldown(account, "BTC/USD", until) is None
    assert active_v35_cooldown(account, "ETH/USD", closed_at) is None

    with pytest.raises(ValueError, match="reentry_cooldown_active_until"):
        engine.execute_open(
            account=account,
            decision=_decision("v3.5"),
            quote=_quote("BTC/USD", closed_at + timedelta(hours=1)),
            now=closed_at + timedelta(hours=1),
        )

    # Other symbols are not restricted by a BTC/USD exit.
    engine.execute_open(
        account=account,
        decision=_decision("v3.5", "ETH/USD"),
        quote=_quote("ETH/USD", closed_at + timedelta(hours=1)),
        now=closed_at + timedelta(hours=1),
    )
    assert "ETH/USD" in account.positions
    assert ledger.verify_chain()


@pytest.mark.parametrize("ledger_type", ["sqlite", "database"])
def test_v35_cooldown_survives_checkpoint_and_allows_entry_at_expiry(
    tmp_path: Path, ledger_type: str
) -> None:
    if ledger_type == "sqlite":
        ledger = SQLiteLedger(tmp_path / "paper.db")
    else:
        ledger = DatabaseLedger(f"sqlite:///{tmp_path / 'paper.db'}", create_schema=True)
    engine = PaperTradingEngine(ledger)
    account = PaperAccount(version="v3.5")
    _open(engine, account, NOW)
    closed_at = NOW + timedelta(minutes=1)
    engine.execute_close(
        account=account,
        symbol="BTC/USD",
        quote=_quote("BTC/USD", closed_at),
        now=closed_at,
        reason="signal_lost",
    )

    restored = ledger.load_account("v3.5")
    assert restored is not None
    until = closed_at + V35_REENTRY_COOLDOWN
    assert restored.reentry_cooldown_until == {"BTC/USD": until}
    with pytest.raises(ValueError, match="reentry_cooldown_active_until"):
        engine.execute_open(
            account=restored,
            decision=_decision("v3.5"),
            quote=_quote("BTC/USD", until - timedelta(minutes=1)),
            now=until - timedelta(minutes=1),
        )

    engine.execute_open(
        account=restored,
        decision=_decision("v3.5"),
        quote=_quote("BTC/USD", until),
        now=until,
    )
    assert "BTC/USD" in restored.positions
    assert ledger.verify_chain()
    if isinstance(ledger, DatabaseLedger):
        ledger.close()


@pytest.mark.parametrize("version", ["v2.1", "v2.5", "v3.6"])
def test_other_versions_are_unaffected(tmp_path: Path, version: str) -> None:
    ledger = SQLiteLedger(tmp_path / "paper.db")
    engine = PaperTradingEngine(ledger)
    account = PaperAccount(version=version)
    _open(engine, account, NOW)
    closed_at = NOW + timedelta(minutes=1)
    engine.execute_close(
        account=account,
        symbol="BTC/USD",
        quote=_quote("BTC/USD", closed_at),
        now=closed_at,
        reason="test_exit",
        event_type="STOP_CLOSE",
    )
    assert account.reentry_cooldown_until == {}
    # The guard is explicitly scoped to v3.5 even for an unexpected stale mapping.
    account.reentry_cooldown_until["BTC/USD"] = closed_at + timedelta(days=1)
    assert active_v35_cooldown(account, "BTC/USD", closed_at) is None
    engine.execute_open(
        account=account,
        decision=_decision(version),
        quote=_quote("BTC/USD", closed_at + timedelta(minutes=1)),
        now=closed_at + timedelta(minutes=1),
    )
    assert "BTC/USD" in account.positions


def test_risk_protection_close_does_not_set_v35_cooldown(tmp_path: Path) -> None:
    ledger = SQLiteLedger(tmp_path / "paper.db")
    engine = PaperTradingEngine(ledger)
    account = PaperAccount(version="v3.5")
    _open(engine, account, NOW)
    engine.execute_close(
        account=account,
        symbol="BTC/USD",
        quote=_quote("BTC/USD", NOW + timedelta(minutes=1)),
        now=NOW + timedelta(minutes=1),
        reason="risk_budget",
        event_type="RISK_PROTECTION_CLOSE",
    )
    assert account.reentry_cooldown_until == {}


def test_invalid_cooldown_state_fails_closed() -> None:
    with pytest.raises(RuntimeError, match="timezone"):
        deserialize_v35_cooldowns({"BTC/USD": "2026-11-03T12:00:00"})
    with pytest.raises(RuntimeError, match="invalid"):
        deserialize_v35_cooldowns({"BTC/USD": "not-a-date"})


class _Gateway:
    async def fetch(
        self, instruments: Sequence[RuntimeInstrument], *, now: datetime
    ) -> MarketDataBatch:
        quote = _quote("BTC/USD", now)
        observation = MarketObservation(
            captured_at=now,
            symbol="BTC/USD",
            asset_class=AssetClass.CRYPTO,
            bid=quote.bid,
            ask=quote.ask,
            source="test",
            change_percent_24h=2.0,
            market_open=True,
            synthetic_spread_bps=5.0,
        )
        return MarketDataBatch(
            quotes={"BTC/USD": quote},
            observations=(observation,),
        )


@pytest.mark.asyncio
async def test_runtime_records_block_in_summary_and_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger_path = tmp_path / "runtime.db"
    ledger = SQLiteLedger(ledger_path)
    account = PaperAccount(version="v3.5")
    account.reentry_cooldown_until["BTC/USD"] = NOW + V35_REENTRY_COOLDOWN
    ledger.save_account(account, NOW)

    def candidate(*args: object, **kwargs: object) -> dict[str, StrategyDecision]:
        return {"v3.5": _decision("v3.5")}

    monkeypatch.setattr(PaperRuntime, "_decisions", candidate)
    runtime = PaperRuntime(
        ledger=ledger,
        store=InMemoryRuntimeStore(),
        gateway=_Gateway(),
        instruments=(RuntimeInstrument("BTC/USD", "BTC", AssetClass.CRYPTO),),
    )
    summary = await runtime.run_once(now=NOW + timedelta(hours=1))
    assert summary.decisions["v3.5"].startswith("blocked:reentry_cooldown:BTC/USD:")
    restored = ledger.load_account("v3.5")
    assert restored is not None
    assert restored.positions == {}
    with sqlite3.connect(ledger_path) as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM ledger_events "
            "WHERE version = 'v3.5' AND event_type = 'ENTRY_COOLDOWN_BLOCKED'"
        ).fetchone()[0]
    assert count == 1
    assert ledger.verify_chain()
