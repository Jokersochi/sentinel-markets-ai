from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.workers.paper_report_enrichment import enrich_net_liquidation, enrich_observability
from sqlalchemy import create_engine, text


def test_enrich_net_liquidation_subtracts_exit_commission() -> None:
    payload = {
        "strategies": [
            {
                "version": "v2.4",
                "equity": 1010.0,
                "positions": [
                    {
                        "symbol": "BTC/USD",
                        "side": "long",
                        "entry_price": 100.0,
                        "current_exit_price": 102.0,
                        "quantity": 2.0,
                        "notional": 200.0,
                        "unrealized_pnl_before_exit_fee": 3.8,
                    }
                ],
            }
        ]
    }

    enriched = enrich_net_liquidation(payload, commission_rate=0.001)
    strategy = enriched["strategies"][0]
    position = strategy["positions"][0]

    assert position["estimated_exit_fee"] == pytest.approx(0.204)
    assert position["unrealized_pnl_after_exit_fee"] == pytest.approx(3.596)
    assert strategy["estimated_exit_fees"] == pytest.approx(0.204)
    assert strategy["net_liquidation_equity"] == pytest.approx(1009.796)
    assert strategy["net_liquidation_return_pct"] == pytest.approx(0.9796)
    assert strategy["net_liquidation_complete"] is True
    assert enriched["net_liquidation_reporting"]["backfill"] is False
    assert enriched["net_liquidation_reporting"]["mutates_ledger"] is False


def test_enrich_net_liquidation_fails_closed_when_exit_mark_is_missing() -> None:
    payload = {
        "strategies": [
            {
                "version": "v2.8",
                "equity": 1002.0,
                "positions": [
                    {
                        "symbol": "SPY",
                        "side": "long",
                        "entry_price": 500.0,
                        "current_exit_price": None,
                        "quantity": 1.0,
                        "notional": 500.0,
                        "unrealized_pnl_before_exit_fee": None,
                    }
                ],
            }
        ]
    }

    enriched = enrich_net_liquidation(payload)
    strategy = enriched["strategies"][0]

    assert strategy["estimated_exit_fees"] is None
    assert strategy["net_liquidation_equity"] is None
    assert strategy["net_liquidation_return_pct"] is None
    assert strategy["net_liquidation_complete"] is False


def test_enrich_observability_uses_only_persisted_lifecycle_events(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'paper-observability.db'}"
    engine = create_engine(database_url)
    opened_at = datetime(2026, 10, 9, 10, 0, tzinfo=UTC)
    closed_at = opened_at + timedelta(hours=2)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE paper_ledger_events ("
                    "sequence INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, "
                    "version TEXT NOT NULL, event_type TEXT NOT NULL, payload_json TEXT NOT NULL)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO paper_ledger_events(sequence,timestamp,version,event_type,payload_json) "
                    "VALUES (:sequence,:timestamp,:version,:event_type,:payload_json)"
                ),
                [
                    {
                        "sequence": 1,
                        "timestamp": opened_at.isoformat(),
                        "version": "v2",
                        "event_type": "OPEN",
                        "payload_json": json.dumps(
                            {"symbol": "BTC/USD", "side": "long", "notional": 200.0}
                        ),
                    },
                    {
                        "sequence": 2,
                        "timestamp": closed_at.isoformat(),
                        "version": "v2",
                        "event_type": "SIGNAL_CLOSE",
                        "payload_json": json.dumps(
                            {"symbol": "BTC/USD", "realized_pnl": 8.0}
                        ),
                    },
                ],
            )
    finally:
        engine.dispose()

    payload = {
        "latest_run": {
            "started_at": closed_at.isoformat(),
            "finished_at": closed_at.isoformat(),
        },
        "strategies": [
            {
                "version": "v2",
                "starting_equity": 1000.0,
                "drawdown_pct": 1.25,
                "fees": 4.0,
                "realized_pnl": 8.0,
                "trade_analytics": {"gross_profit": 20.0},
            }
        ],
        "stress_diagnostics": {
            "COSTx2": {
                "by_version": {
                    "v2": {
                        "eligible_closed_trades": 5,
                        "baseline_realized_pnl": 8.0,
                        "cost_x2_realized_pnl": 3.2,
                    }
                }
            },
            "DELAY": {
                "by_version": {
                    "v2": {
                        "eligible_closed_trades": 4,
                        "baseline_realized_pnl": 8.0,
                        "delay_realized_pnl": 4.8,
                    }
                }
            },
        },
    }
    previous_payload = {
        "strategies": [
            {
                "version": "v2",
                "observability": {
                    "historical_max_drawdown_pct": 2.5,
                    "historical_max_drawdown_coverage_start": "2026-10-08T00:00:00+00:00",
                },
            }
        ]
    }

    enriched = enrich_observability(
        payload,
        database_url=database_url,
        previous_payload=previous_payload,
    )
    strategy = enriched["strategies"][0]
    observability = strategy["observability"]

    assert observability["historical_max_drawdown_pct"] == pytest.approx(2.5)
    assert observability["historical_max_drawdown_complete_history"] is False
    assert observability["turnover_usd"] == pytest.approx(200.0)
    assert observability["turnover_multiple"] == pytest.approx(0.2)
    assert observability["turnover_complete"] is True
    assert observability["time_in_market_pct"] == pytest.approx(100.0)
    assert observability["time_in_market_complete"] is True
    assert observability["avg_holding_time_minutes"] == pytest.approx(120.0)
    assert observability["median_holding_time_minutes"] == pytest.approx(120.0)
    assert observability["closed_holding_samples"] == 1
    assert observability["fees_to_gross_profit_pct"] == pytest.approx(20.0)
    assert observability["fees_to_net_profit_pct"] == pytest.approx(50.0)
    assert strategy["fragility"]["classification"] == "MODERATELY_FRAGILE"
    assert strategy["fragility"]["min_stress_retention_ratio"] == pytest.approx(0.4)
    assert enriched["paper_observability_reporting"]["backfill"] is False
    assert enriched["paper_observability_reporting"]["ledger_status"] == "ready"


def test_fragility_marks_positive_edge_that_crosses_zero_under_cost_x2() -> None:
    now = datetime(2026, 10, 9, 20, 0, tzinfo=UTC)
    payload = {
        "latest_run": {"started_at": now.isoformat(), "finished_at": now.isoformat()},
        "strategies": [
            {
                "version": "v2.4",
                "drawdown_pct": 0.75,
                "fees": 10.0,
                "realized_pnl": 16.0,
                "trade_analytics": {"gross_profit": 40.0},
            }
        ],
        "stress_diagnostics": {
            "COSTx2": {
                "by_version": {
                    "v2.4": {
                        "eligible_closed_trades": 20,
                        "baseline_realized_pnl": 16.0,
                        "cost_x2_realized_pnl": -0.5,
                    }
                }
            },
            "DELAY": {
                "by_version": {
                    "v2.4": {
                        "eligible_closed_trades": 18,
                        "baseline_realized_pnl": 15.0,
                        "delay_realized_pnl": 12.0,
                    }
                }
            },
        },
    }

    enriched = enrich_observability(payload)
    strategy = enriched["strategies"][0]

    assert strategy["observability"]["historical_max_drawdown_pct"] == pytest.approx(0.75)
    assert strategy["observability"]["historical_max_drawdown_complete_history"] is False
    assert strategy["fragility"]["classification"] == "EDGE_DISAPPEARS"
    assert strategy["fragility"]["reason"] == (
        "positive_baseline_edge_disappears_under_COSTx2"
    )
