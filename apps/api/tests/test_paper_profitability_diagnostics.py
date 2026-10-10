from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.schemas.paper import PaperStatusResponse
from app.services.paper_stats import _build_execution_cost_diagnostics, _build_strategy_status
from sentinel_agents.lab import PaperBroker

NOW = datetime(2026, 8, 28, 20, 0, tzinfo=UTC)


def test_net_liquidation_equity_includes_modeled_exit_fee() -> None:
    state = {
        "cash": 899.9,
        "starting_equity": 1000.0,
        "peak_equity": 1001.0,
        "realized_pnl": 0.0,
        "fees": 0.1,
        "positions": {
            "BTC/USD": {
                "side": "long",
                "quantity": 1.0,
                "entry_price": 100.0,
                "notional": 100.0,
            }
        },
    }

    status = _build_strategy_status(
        version="v2.1",
        updated_at=NOW,
        state=state,
        latest_prices={"BTC/USD": (101.0, 101.05)},
        commission_rate=0.001,
    )

    assert status.equity == pytest.approx(1000.9)
    assert status.estimated_exit_fees == pytest.approx(0.101)
    assert status.net_liquidation_equity == pytest.approx(1000.799)
    assert status.net_liquidation_return_pct == pytest.approx(0.0799)


def test_net_liquidation_is_unknown_when_open_position_has_no_executable_price() -> None:
    state = {
        "cash": 899.9,
        "starting_equity": 1000.0,
        "peak_equity": 1000.0,
        "positions": {
            "BTC/USD": {
                "side": "long",
                "quantity": 1.0,
                "entry_price": 100.0,
                "notional": 100.0,
            }
        },
    }

    status = _build_strategy_status(
        version="v2.1",
        updated_at=NOW,
        state=state,
        latest_prices={},
        commission_rate=0.001,
    )

    assert status.equity == pytest.approx(999.9)
    assert status.net_liquidation_equity is None
    assert status.net_liquidation_return_pct is None
    assert status.estimated_exit_fees == 0.0


def test_execution_diagnostics_consume_canonical_nested_telemetry() -> None:
    rows = [
        {
            "event_type": "OPEN",
            "payload_json": (
                '{"symbol":"SOL/USD","execution":{"commission":0.1,'
                '"midpoint_spread_cost":0.02,"top_book_utilization":0.05}}'
            ),
        },
        {
            "event_type": "SIGNAL_CLOSE",
            "payload_json": (
                '{"symbol":"SOL/USD","realized_pnl":0.8,"execution":{"commission":0.101,'
                '"midpoint_spread_cost":0.02,"top_book_utilization":0.04}}'
            ),
        },
        {
            "event_type": "PAIR_OPEN",
            "payload_json": (
                '{"first_symbol":"BTC/USD","second_symbol":"ETH/USD",'
                '"first_execution":{"commission":0.05,"midpoint_spread_cost":0.01,'
                '"top_book_utilization":0.10},'
                '"second_execution":{"commission":0.06,"midpoint_spread_cost":0.015,'
                '"top_book_utilization":0.20}}'
            ),
        },
        {
            "event_type": "PAIR_SIGNAL_CLOSE",
            "payload_json": (
                '{"symbols":["BTC/USD","ETH/USD"],"realized_pnl":0.5,"executions":['
                '{"symbol":"BTC/USD","commission":0.051,"midpoint_spread_cost":0.011,'
                '"top_book_utilization":0.12},'
                '{"symbol":"ETH/USD","commission":0.061,"midpoint_spread_cost":0.016,'
                '"top_book_utilization":0.18}]}'
            ),
        },
        {
            "event_type": "EXECUTION_REJECTED",
            "payload_json": (
                '{"symbol":"BTC/USD","reason":"quote is not tradable: missing_top_book_liquidity"}'
            ),
        },
        {
            "event_type": "OPEN",
            "payload_json": '{"symbol":"LEGACY","entry_fee":0.2}',
        },
    ]

    diagnostics = {item.symbol: item for item in _build_execution_cost_diagnostics(rows)}

    sol = diagnostics["SOL/USD"]
    assert sol.recorded_commissions == pytest.approx(0.201)
    assert sol.realized_pnl == pytest.approx(0.8)
    assert sol.closed_trades == 1
    assert sol.spread_cost == pytest.approx(0.04)
    assert sol.spread_samples == 2
    assert sol.top_book_utilization_pct == pytest.approx(4.5)
    assert sol.top_book_samples == 2

    btc = diagnostics["BTC/USD"]
    assert btc.recorded_commissions == pytest.approx(0.101)
    assert btc.spread_cost == pytest.approx(0.021)
    assert btc.top_book_utilization_pct == pytest.approx(11.0)
    assert btc.liquidity_rejections == 1

    eth = diagnostics["ETH/USD"]
    assert eth.recorded_commissions == pytest.approx(0.121)
    assert eth.spread_cost == pytest.approx(0.031)
    assert eth.top_book_utilization_pct == pytest.approx(19.0)

    pair = diagnostics["BTC/USD~ETH/USD"]
    assert pair.recorded_commissions == 0.0
    assert pair.realized_pnl == pytest.approx(0.5)
    assert pair.closed_trades == 1
    assert pair.spread_cost is None

    legacy = diagnostics["LEGACY"]
    assert legacy.recorded_commissions == pytest.approx(0.2)
    assert legacy.spread_cost is None
    assert legacy.top_book_utilization_pct is None


def test_pair_risk_protection_close_uses_per_leg_execution_telemetry() -> None:
    rows = [
        {
            "event_type": "RISK_PROTECTION_CLOSE",
            "payload_json": (
                '{"symbols":["BTC/USD","ETH/USD"],"exit_fees":0.25,"realized_pnl":-1.5,'
                '"executions":['
                '{"symbol":"BTC/USD","commission":0.11,"midpoint_spread_cost":0.03,'
                '"top_book_utilization":0.08},'
                '{"symbol":"ETH/USD","commission":0.14,"midpoint_spread_cost":0.04,'
                '"top_book_utilization":0.12}]}'
            ),
        }
    ]

    diagnostics = {item.symbol: item for item in _build_execution_cost_diagnostics(rows)}

    btc = diagnostics["BTC/USD"]
    eth = diagnostics["ETH/USD"]
    pair = diagnostics["BTC/USD~ETH/USD"]

    assert btc.recorded_commissions == pytest.approx(0.11)
    assert btc.spread_cost == pytest.approx(0.03)
    assert btc.top_book_utilization_pct == pytest.approx(8.0)
    assert eth.recorded_commissions == pytest.approx(0.14)
    assert eth.spread_cost == pytest.approx(0.04)
    assert eth.top_book_utilization_pct == pytest.approx(12.0)

    assert pair.recorded_commissions == 0.0
    assert pair.realized_pnl == pytest.approx(-1.5)
    assert pair.closed_trades == 1
    assert pair.spread_cost is None


def test_single_leg_risk_protection_close_still_uses_single_execution() -> None:
    rows = [
        {
            "event_type": "RISK_PROTECTION_CLOSE",
            "payload_json": (
                '{"symbol":"SOL/USD","exit_fee":0.2,"realized_pnl":-0.7,'
                '"execution":{"commission":0.2,"midpoint_spread_cost":0.05,'
                '"top_book_utilization":0.25}}'
            ),
        }
    ]

    diagnostic = _build_execution_cost_diagnostics(rows)[0]

    assert diagnostic.symbol == "SOL/USD"
    assert diagnostic.recorded_commissions == pytest.approx(0.2)
    assert diagnostic.realized_pnl == pytest.approx(-0.7)
    assert diagnostic.closed_trades == 1
    assert diagnostic.spread_cost == pytest.approx(0.05)
    assert diagnostic.top_book_utilization_pct == pytest.approx(25.0)


def test_paper_status_cannot_enable_real_orders_by_default() -> None:
    response = PaperStatusResponse()
    assert response.mode == "paper"
    assert response.real_orders_enabled is False
    assert PaperBroker().commission_rate == pytest.approx(0.001)


def test_paper_runtime_has_no_live_order_routing_dependency() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    sources = [
        repo_root / "apps/api/app/workers/paper_runtime.py",
        repo_root / "packages/agents/sentinel_agents/runtime/runner.py",
        repo_root / "packages/agents/sentinel_agents/lab/broker.py",
    ]
    forbidden = ("alpaca.trading", "TradingClient", "submit_order", "place_order", "create_order")

    for path in sources:
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in text, (
                f"PAPER runtime unexpectedly references live-order token {token}"
            )
