"""Read-only, matched forward-cohort and stress comparison regressions."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from app.workers.paper_forward_comparison import (
    CUTOFF_UTC,
    MIN_CLOSED_TRADES,
    compare_forward_cohort,
)
from sentinel_agents.lab import AssetClass
from sentinel_agents.runtime import MarketObservation

START = datetime(2026, 11, 3, 1, 7, tzinfo=UTC)


def _observation(time: datetime, *, bid: float, ask: float) -> MarketObservation:
    return MarketObservation(
        captured_at=time,
        symbol="BTC/USD",
        asset_class=AssetClass.CRYPTO,
        bid=bid,
        ask=ask,
        source="test",
        change_percent_24h=1.0,
        market_open=True,
        synthetic_spread_bps=5.0,
    )


def _event(
    version: str,
    event_type: str,
    timestamp: datetime,
    payload: dict[str, object],
) -> dict[str, object]:
    return {
        "timestamp": timestamp.isoformat(),
        "version": version,
        "event_type": event_type,
        "payload": payload,
    }


def _entry(version: str, timestamp: datetime) -> dict[str, object]:
    return _event(
        version,
        "OPEN",
        timestamp,
        {
            "symbol": "BTC/USD",
            "side": "long",
            "quantity": 1.0,
            "entry_regime": "trend",
        },
    )


def _close(version: str, timestamp: datetime, *, pnl: float) -> dict[str, object]:
    return _event(
        version,
        "SIGNAL_CLOSE",
        timestamp,
        {
            "symbol": "BTC/USD",
            "realized_pnl": pnl,
            "total_fees": 0.20,
        },
    )


def test_post_policy_comparison_uses_matched_cohort_and_diagnostic_costs() -> None:
    opens = START
    exits = START + timedelta(hours=2)
    history = [
        _observation(START + timedelta(hours=1), bid=99.0, ask=99.1),
        _observation(START + timedelta(hours=3), bid=101.0, ask=101.1),
    ]
    events = [
        _entry("v3.5", opens),
        _entry("v2.1", opens),
        _entry("v2.5", opens),
        _entry("v2.7", opens),
        _close("v3.5", exits, pnl=1.0),
        _close("v2.1", exits, pnl=-1.0),
        _close("v2.5", exits, pnl=-2.0),
        _close("v2.7", exits, pnl=-3.0),
        _event(
            "v3.5",
            "ENTRY_COOLDOWN_BLOCKED",
            exits,
            {"symbol": "BTC/USD", "reason": "reentry_cooldown"},
        ),
    ]
    runs = [START + timedelta(hours=offset) for offset in range(4)]

    result = compare_forward_cohort(events, {"BTC/USD": history}, runs)

    assert result["status"] == "OBSERVED_INSUFFICIENT"
    assert result["promotion_ready"] is False
    assert result["policy_cutover_utc"] == CUTOFF_UTC.isoformat()
    assert result["shared_runtime_cycles"] == 4
    assert result["v35_cooldown_block_events"] == 1
    assert result["cash_baseline_realized_pnl_usd"] == 0.0
    v35 = result["versions"]["v3.5"]
    assert v35["closed_trades"] == 1
    assert v35["realized_net_pnl_usd"] == pytest.approx(1.0)
    assert v35["cost_x2_pnl_usd"] == pytest.approx(0.8)
    assert v35["delay_pnl_usd"] == pytest.approx(1.7)
    assert v35["entry_regimes"] == ["trend"]
    assert result["versions"]["v2.7"]["realized_net_pnl_usd"] == -3.0
    assert "insufficient_post_policy_closed_trades" in result["promotion_blockers"]
    assert MIN_CLOSED_TRADES == 100


def test_pre_window_entry_and_its_close_cannot_be_claimed_as_new_trade() -> None:
    pre_start = START - timedelta(hours=2)
    events = [
        _entry("v3.5", pre_start),
        _close("v3.5", START, pnl=30.0),
        _entry("v3.5", START + timedelta(minutes=1)),
        _close("v3.5", START + timedelta(minutes=2), pnl=-2.0),
    ]
    result = compare_forward_cohort(events, {}, [START, START + timedelta(hours=1)])
    v35 = result["versions"]["v3.5"]
    assert v35["closed_trades"] == 1
    assert v35["realized_net_pnl_usd"] == -2.0
    assert v35["excluded_events"]["pre_window_entry"] == 1
    assert "v35_ledger_reconciliation_incomplete" in result["promotion_blockers"]


def test_closes_before_window_do_not_match_unrelated_later_exits() -> None:
    events = [
        _entry("v3.5", START - timedelta(hours=2)),
        _close("v3.5", START - timedelta(hours=1), pnl=9.0),
        _close("v3.5", START + timedelta(minutes=1), pnl=5.0),
    ]
    result = compare_forward_cohort(events, {}, [START, START + timedelta(hours=1)])
    v35 = result["versions"]["v3.5"]
    assert v35["closed_trades"] == 0
    assert v35["excluded_events"]["close_without_open"] == 1


def test_incomplete_stress_input_remains_unknown_not_zero() -> None:
    events = [
        _entry("v3.5", START),
        _event(
            "v3.5",
            "STOP_CLOSE",
            START + timedelta(minutes=3),
            {"symbol": "BTC/USD", "realized_pnl": 4.0},
        ),
    ]
    result = compare_forward_cohort(events, {}, [START, START + timedelta(hours=1)])
    v35 = result["versions"]["v3.5"]
    assert v35["realized_net_pnl_usd"] == 4.0
    assert v35["cost_x2_pnl_usd"] is None
    assert v35["delay_pnl_usd"] is None
    assert "cost_x2_not_positive_or_incomplete" in result["promotion_blockers"]
    assert "delay_not_positive_or_incomplete" in result["promotion_blockers"]


def test_no_forward_runs_is_explicitly_unavailable() -> None:
    result = compare_forward_cohort([], {}, [CUTOFF_UTC - timedelta(hours=1)])
    assert result["status"] == "NO_POST_POLICY_RUNS"
    assert result["promotion_ready"] is False
