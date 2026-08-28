from __future__ import annotations

import pytest

from app.workers.paper_report_enrichment import enrich_net_liquidation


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
