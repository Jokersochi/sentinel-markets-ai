import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.workers.paper_report import build_paper_report
from sentinel_agents.lab import (
    Action,
    AssetClass,
    MarketQuote,
    PaperTradingEngine,
    Side,
    StrategyDecision,
)
from sentinel_agents.lab.database_ledger import DatabaseLedger
from sentinel_agents.lab.ledger import SQLiteLedger
from sentinel_agents.runtime import DatabaseRuntimeStore, MarketObservation, RuntimeRunSummary

NOW = datetime(2026, 8, 15, 18, 0, tzinfo=UTC)


def _quote(*, bid: float, ask: float) -> MarketQuote:
    return MarketQuote(
        symbol="BTC/USD",
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW,
        bid=bid,
        ask=ask,
        bid_size=100.0,
        ask_size=100.0,
        market_open=True,
        last_trade_timestamp=NOW,
    )


def test_legacy_position_payload_falls_back_to_current_stop() -> None:
    position = SQLiteLedger._position_from_json(
        {
            "symbol": "BTC/USD",
            "side": "long",
            "quantity": 1.0,
            "entry_price": 100.0,
            "stop_price": 99.0,
            "notional": 100.0,
            "opened_at": NOW.isoformat(),
            "entry_fee": 0.1,
            "pair_id": None,
        }
    )

    assert position.initial_stop_price == 99.0
    assert position.initial_risk_at_stop is None
    assert position.entry_reason is None


def test_new_trade_records_initial_risk_and_r_multiple(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'trade-risk.db'}"
    ledger = DatabaseLedger(database_url, create_schema=True)
    engine = PaperTradingEngine(ledger)
    account = engine.load_or_create_account("v2.1")
    decision = StrategyDecision(
        version="v2.1",
        action=Action.OPEN,
        symbol="BTC/USD",
        side=Side.LONG,
        score=0.6,
        reason="test_signal",
        stop_distance_pct=0.01,
        risk_fraction=0.003,
    )

    engine.execute_open(
        account=account,
        decision=decision,
        quote=_quote(bid=99.95, ask=100.0),
        now=NOW,
    )
    position = account.positions["BTC/USD"]
    assert position.initial_stop_price == pytest.approx(99.0)
    assert position.initial_risk_at_stop == pytest.approx(2.5)
    assert position.entry_reason == "test_signal"

    engine.execute_close(
        account=account,
        symbol="BTC/USD",
        quote=_quote(bid=101.0, ask=101.05),
        now=NOW,
        reason="test_exit",
    )

    latest = ledger.latest_record()
    assert latest is not None
    payload = json.loads(latest.payload_json)
    assert latest.event_type == "SIGNAL_CLOSE"
    assert payload["initial_risk_at_stop"] == pytest.approx(2.5)
    assert payload["realized_pnl"] == pytest.approx(1.9975)
    assert payload["r_multiple"] == pytest.approx(0.799)
    assert payload["total_fees"] == pytest.approx(0.5025)
    ledger.close()


def test_paper_report_aggregates_closed_trade_statistics(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'trade-report.db'}"
    ledger = DatabaseLedger(database_url, create_schema=True)
    store = DatabaseRuntimeStore(database_url, create_schema=True)
    engine = PaperTradingEngine(ledger)
    account = engine.load_or_create_account("v2.1")
    decision = StrategyDecision(
        version="v2.1",
        action=Action.OPEN,
        symbol="BTC/USD",
        side=Side.LONG,
        score=0.6,
        reason="test_signal",
        stop_distance_pct=0.01,
        risk_fraction=0.003,
    )
    engine.execute_open(
        account=account,
        decision=decision,
        quote=_quote(bid=99.95, ask=100.0),
        now=NOW,
    )
    engine.execute_close(
        account=account,
        symbol="BTC/USD",
        quote=_quote(bid=101.0, ask=101.05),
        now=NOW,
        reason="test_exit",
    )
    store.save_observations(
        [
            MarketObservation(
                captured_at=NOW,
                symbol="BTC/USD",
                asset_class=AssetClass.CRYPTO,
                bid=101.0,
                ask=101.05,
                source="test",
                change_percent_24h=1.0,
                market_open=True,
                synthetic_spread_bps=5.0,
            )
        ]
    )
    store.record_run(
        RuntimeRunSummary(
            started_at=NOW,
            finished_at=NOW,
            status="ok",
            universe_size=1,
            tradable_quotes=1,
            decisions={"v2.1": "test_exit"},
            errors={},
        )
    )
    ledger.close()
    store.close()

    report = build_paper_report(database_url)
    aggregate = report["trade_analytics"]["all"]
    version = report["trade_analytics"]["by_version"]["v2.1"]

    assert aggregate["closed_trades"] == 1
    assert aggregate["wins"] == 1
    assert aggregate["losses"] == 0
    assert aggregate["win_rate_pct"] == 100.0
    assert aggregate["profit_factor"] is None
    assert aggregate["r_samples"] == 1
    assert aggregate["avg_r"] == pytest.approx(0.799)
    assert version["total_realized_pnl"] == pytest.approx(1.9975)
