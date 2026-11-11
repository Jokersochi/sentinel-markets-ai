"""PAPER regime breakdown uses only immutable post-policy matched fills."""

from datetime import UTC, datetime, timedelta

import pytest
from app.workers.paper_forward_comparison import compare_forward_cohort

START = datetime(2026, 11, 3, 1, 7, tzinfo=UTC)


def _event(
    timestamp: datetime, event_type: str, symbol: str, **fields: object
) -> dict[str, object]:
    return {
        "timestamp": timestamp.isoformat(),
        "version": "v3.5",
        "event_type": event_type,
        "payload": {"symbol": symbol, **fields},
    }


def test_regime_breakdown_reconciles_pnl_turnover_and_close_path_drawdown() -> None:
    events = [
        _event(START, "OPEN", "BTC/USD", entry_regime="trend", notional=100.0),
        _event(START, "OPEN", "ETH/USD", entry_regime="trend", notional=100.0),
        _event(START + timedelta(minutes=1), "SIGNAL_CLOSE", "BTC/USD", realized_pnl=2.0),
        _event(START + timedelta(minutes=2), "STOP_CLOSE", "ETH/USD", realized_pnl=-3.0),
        _event(START + timedelta(minutes=3), "OPEN", "LTC/USD", entry_regime="stress"),
        _event(START + timedelta(minutes=4), "SIGNAL_CLOSE", "LTC/USD", realized_pnl=1.0),
        _event(
            START + timedelta(minutes=5),
            "OPEN",
            "XRP/USD",
            entry_regime="unrecognized",
            notional=-50.0,
        ),
        _event(START + timedelta(minutes=6), "STOP_CLOSE", "XRP/USD", realized_pnl=-0.5),
    ]

    result = compare_forward_cohort(events, {}, [START, START + timedelta(hours=1)])

    strategy = result["versions"]["v3.5"]
    breakdown = strategy["regime_breakdown"]
    assert set(breakdown) == {
        "trend",
        "range",
        "vol_breakout",
        "stress",
        "mixed",
        "unknown",
    }
    assert strategy["entry_regimes"] == ["stress", "trend"]
    assert sum(row["closed_trades"] for row in breakdown.values()) == 4
    assert sum(row["realized_net_pnl_usd"] for row in breakdown.values()) == pytest.approx(
        strategy["realized_net_pnl_usd"]
    )

    trend = breakdown["trend"]
    assert trend["closed_trades"] == 2
    assert trend["realized_net_pnl_usd"] == pytest.approx(-1.0)
    assert trend["profit_factor"] == pytest.approx(2 / 3)
    assert trend["realized_close_path_max_drawdown_usd"] == pytest.approx(3.0)
    assert trend["gross_entry_turnover_usd"] == pytest.approx(200.0)
    assert trend["entry_notional_eligible_trades"] == 2

    stress = breakdown["stress"]
    assert stress["closed_trades"] == 1
    assert stress["realized_net_pnl_usd"] == pytest.approx(1.0)
    assert stress["profit_factor"] is None
    assert stress["realized_close_path_max_drawdown_usd"] == 0
    assert stress["gross_entry_turnover_usd"] is None
    assert stress["entry_notional_eligible_trades"] == 0

    unknown = breakdown["unknown"]
    assert unknown["closed_trades"] == 1
    assert unknown["realized_net_pnl_usd"] == pytest.approx(-0.5)
    assert unknown["gross_entry_turnover_usd"] is None

    assert breakdown["range"]["closed_trades"] == 0
    assert breakdown["range"]["realized_close_path_max_drawdown_usd"] is None
    assert "not mark-to-market" in result["regime_metrics_method"]
    assert result["promotion_ready"] is False


def test_missing_or_invalid_entry_notional_is_not_fabricated() -> None:
    events = [
        _event(START, "OPEN", "BTC/USD", entry_regime="range", notional=float("inf")),
        _event(
            START + timedelta(minutes=1),
            "STOP_CLOSE",
            "BTC/USD",
            realized_pnl=-1.0,
        ),
    ]
    result = compare_forward_cohort(events, {}, [START, START + timedelta(hours=1)])
    stats = result["versions"]["v3.5"]["regime_breakdown"]["range"]

    assert stats["closed_trades"] == 1
    assert stats["realized_net_pnl_usd"] == -1.0
    assert stats["profit_factor"] == 0.0
    assert stats["gross_entry_turnover_usd"] is None
    assert stats["entry_notional_eligible_trades"] == 0



def test_unrecognized_regime_does_not_falsely_satisfy_coverage_gate() -> None:
    events = [
        _event(START, "OPEN", "BTC/USD", entry_regime="trend", notional=10.0),
        _event(START, "OPEN", "ETH/USD", entry_regime="invented", notional=10.0),
        _event(START + timedelta(minutes=1), "SIGNAL_CLOSE", "BTC/USD", realized_pnl=1.0),
        _event(START + timedelta(minutes=2), "SIGNAL_CLOSE", "ETH/USD", realized_pnl=1.0),
    ]
    result = compare_forward_cohort(events, {}, [START, START + timedelta(hours=1)])
    strategy = result["versions"]["v3.5"]

    assert strategy["entry_regimes"] == ["trend"]
    assert strategy["regime_breakdown"]["unknown"]["closed_trades"] == 1
    assert "insufficient_regime_coverage" in result["promotion_blockers"]
    assert result["promotion_ready"] is False


def test_no_post_policy_runtime_has_no_regime_projection() -> None:
    result = compare_forward_cohort([], {}, [START - timedelta(days=10)])
    assert result["status"] == "NO_POST_POLICY_RUNS"
    assert result["promotion_ready"] is False
    assert "versions" not in result
