from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sentinel_agents.lab import (
    Action,
    AssetClass,
    MarketQuote,
    PaperTradingEngine,
    Side,
    StrategyDecision,
)
from sentinel_agents.lab.database_ledger import DatabaseLedger

NOW = datetime(2026, 8, 28, 12, 0, tzinfo=UTC)


def _quote(
    *,
    bid: float,
    ask: float,
    bid_size: float,
    ask_size: float,
) -> MarketQuote:
    return MarketQuote(
        symbol="BTC/USD",
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW,
        bid=bid,
        ask=ask,
        bid_size=bid_size,
        ask_size=ask_size,
        market_open=True,
        last_trade_timestamp=NOW,
    )


def test_new_single_leg_events_capture_execution_context(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'execution-costs.db'}"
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
        quote=_quote(bid=99.9, ask=100.0, bid_size=100.0, ask_size=50.0),
        now=NOW,
    )

    opened = ledger.latest_record()
    assert opened is not None
    assert opened.event_type == "OPEN"
    open_payload = json.loads(opened.payload_json)
    open_execution = open_payload["execution"]
    assert open_execution["bid"] == 99.9
    assert open_execution["ask"] == 100.0
    assert open_execution["fill_side"] == "ask"
    assert open_execution["fill_price"] == 100.0
    assert open_execution["spread_bps"] == pytest.approx(10.00500250125091)
    assert open_execution["midpoint_spread_cost"] == pytest.approx(0.125)
    assert open_execution["commission"] == pytest.approx(0.25)
    assert open_execution["top_book_size"] == 50.0
    assert open_execution["top_book_utilization"] == pytest.approx(0.05)

    engine.execute_close(
        account=account,
        symbol="BTC/USD",
        quote=_quote(bid=101.0, ask=101.1, bid_size=80.0, ask_size=70.0),
        now=NOW,
        reason="test_exit",
    )

    closed = ledger.latest_record()
    assert closed is not None
    assert closed.event_type == "SIGNAL_CLOSE"
    close_payload = json.loads(closed.payload_json)
    close_execution = close_payload["execution"]
    assert close_execution["fill_side"] == "bid"
    assert close_execution["fill_price"] == 101.0
    assert close_execution["top_book_size"] == 80.0
    assert close_execution["top_book_utilization"] == pytest.approx(2.5 / 80.0)
    assert close_execution["commission"] == pytest.approx(close_payload["exit_fee"])

    ledger.close()
