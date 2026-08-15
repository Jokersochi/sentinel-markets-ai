from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.workers.paper_report import build_paper_report
from sentinel_agents.lab import AssetClass, PaperAccount, Position, Side
from sentinel_agents.lab.database_ledger import DatabaseLedger
from sentinel_agents.runtime import DatabaseRuntimeStore, MarketObservation, RuntimeRunSummary

NOW = datetime(2026, 8, 15, 6, 7, tzinfo=UTC)


def test_paper_report_exposes_feature_and_ledger_telemetry(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'paper-report.db'}"
    ledger = DatabaseLedger(database_url, create_schema=True)
    store = DatabaseRuntimeStore(database_url, create_schema=True)
    account = PaperAccount(
        version="v2",
        cash=899.9,
        fees=0.1,
        positions={
            "BTC/USD": Position(
                symbol="BTC/USD",
                side=Side.SHORT,
                quantity=1.0,
                entry_price=100.0,
                stop_price=101.0,
                notional=100.0,
                opened_at=NOW,
                entry_fee=0.1,
            )
        },
    )
    try:
        ledger.save_account(account, NOW)
        ledger.append(
            timestamp=NOW,
            version="v2",
            event_type="OPEN",
            payload={"symbol": "BTC/USD", "side": "short", "price": 100.0},
        )
        ledger.append(timestamp=NOW, version="SYSTEM", event_type="CHECKPOINT", payload={})
        store.save_observations(
            [
                MarketObservation(
                    captured_at=NOW,
                    symbol="BTC/USD",
                    asset_class=AssetClass.CRYPTO,
                    bid=99.95,
                    ask=100.05,
                    source="test",
                    change_percent_24h=1.0,
                    market_open=True,
                    synthetic_spread_bps=10.0,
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
                decisions={"v2": "strict_threshold"},
                errors={},
            )
        )
    finally:
        ledger.close()
        store.close()

    report = build_paper_report(database_url)

    assert report["mode"] == "paper"
    assert report["real_orders_enabled"] is False
    assert report["run_count"] == 1
    assert report["history_samples"] == {"BTC/USD": 1}
    assert report["ledger_events"] == {"CHECKPOINT": 1, "OPEN": 1}
    assert report["feature_diagnostics"]["BTC/USD"]["samples"] == 1
    assert report["feature_diagnostics"]["BTC/USD"]["reliable"] is False
    assert report["latest_run"]["decisions"] == {"v2": "strict_threshold"}
    assert report["strategies"][0]["version"] == "v2"
    position = report["strategies"][0]["positions"][0]
    assert position["symbol"] == "BTC/USD"
    assert position["side"] == "short"
    assert position["entry_price"] == 100.0
    assert position["stop_price"] == 101.0
    assert position["current_exit_price"] == 100.05
    assert position["unrealized_pnl_before_exit_fee"] == pytest.approx(-0.15)
    assert [item["event_type"] for item in report["recent_ledger_events"][:2]] == [
        "CHECKPOINT",
        "OPEN",
    ]
