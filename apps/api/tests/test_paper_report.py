import json
from datetime import UTC, datetime, timedelta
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
            payload={"symbol": "BTC/USD", "side": "short", "price": 100.0, "notional": 100.0},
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
    assert report["daily_activity"]["gross_open_notional_usd"] == 100.0
    assert report["daily_activity"]["target_open_notional_usd"] == 500.0
    assert report["daily_activity"]["target_met"] is False
    assert report["daily_activity"]["shortfall_usd"] == 400.0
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


def test_paper_report_derives_read_only_cost_x2_and_delay_diagnostics(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'paper-stress.db'}"
    ledger = DatabaseLedger(database_url, create_schema=True)
    store = DatabaseRuntimeStore(database_url, create_schema=True)
    close_time = NOW + timedelta(hours=2)
    try:
        ledger.save_account(PaperAccount(version="v2"), NOW)
        ledger.append(
            timestamp=NOW,
            version="v2",
            event_type="OPEN",
            payload={
                "symbol": "BTC/USD",
                "side": "long",
                "price": 100.1,
                "quantity": 1.0,
                "entry_fee": 0.1,
            },
        )
        ledger.append(
            timestamp=close_time,
            version="v2",
            event_type="SIGNAL_CLOSE",
            payload={
                "symbol": "BTC/USD",
                "side": "long",
                "entry_price": 100.1,
                "exit_price": 101.3,
                "quantity": 1.0,
                "entry_fee": 0.1,
                "exit_fee": 0.1,
                "total_fees": 0.2,
                "realized_pnl": 1.0,
            },
        )
        store.save_observations(
            [
                MarketObservation(
                    captured_at=NOW,
                    symbol="BTC/USD",
                    asset_class=AssetClass.CRYPTO,
                    bid=100.0,
                    ask=100.1,
                    source="test",
                    change_percent_24h=1.0,
                    market_open=True,
                    synthetic_spread_bps=10.0,
                ),
                MarketObservation(
                    captured_at=NOW + timedelta(hours=1),
                    symbol="BTC/USD",
                    asset_class=AssetClass.CRYPTO,
                    bid=101.0,
                    ask=101.1,
                    source="test",
                    change_percent_24h=1.0,
                    market_open=True,
                    synthetic_spread_bps=10.0,
                ),
                MarketObservation(
                    captured_at=close_time,
                    symbol="BTC/USD",
                    asset_class=AssetClass.CRYPTO,
                    bid=101.2,
                    ask=101.3,
                    source="test",
                    change_percent_24h=1.0,
                    market_open=True,
                    synthetic_spread_bps=10.0,
                ),
                MarketObservation(
                    captured_at=close_time + timedelta(hours=1),
                    symbol="BTC/USD",
                    asset_class=AssetClass.CRYPTO,
                    bid=103.0,
                    ask=103.1,
                    source="test",
                    change_percent_24h=1.0,
                    market_open=True,
                    synthetic_spread_bps=10.0,
                ),
            ]
        )
        store.record_run(
            RuntimeRunSummary(
                started_at=close_time,
                finished_at=close_time,
                status="ok",
                universe_size=1,
                tradable_quotes=1,
                decisions={"v2": "hold"},
                errors={},
            )
        )
    finally:
        ledger.close()
        store.close()

    snapshot_path = tmp_path / "market_snapshot.json"
    snapshot_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generated_at": close_time.isoformat(),
                "market_open": False,
                "source": "alpaca_iex",
                "quotes": {},
                "observability": {"status": "market_closed"},
            }
        ),
        encoding="utf-8",
    )

    report = build_paper_report(
        database_url,
        equity_snapshot_path=snapshot_path,
        snapshot_commit="abc123",
        snapshot_sync_status="fresh",
    )

    cost_x2 = report["stress_diagnostics"]["COSTx2"]["by_version"]["v2"]
    assert cost_x2["eligible_closed_trades"] == 1
    assert cost_x2["cost_x2_realized_pnl"] == pytest.approx(0.8)
    delay = report["stress_diagnostics"]["DELAY"]["by_version"]["v2"]
    assert delay["eligible_closed_trades"] == 1
    assert delay["delay_realized_pnl"] == pytest.approx(1.7)
    assert delay["delay_delta"] == pytest.approx(0.7)
    market_data = report["market_data_diagnostics"]
    assert market_data["status"] == "market_closed"
    assert market_data["runtime_read_snapshot"] is False
    assert market_data["snapshot_commit"] == "abc123"
    assert market_data["snapshot_sync_status"] == "fresh"

    restored = DatabaseLedger(database_url)
    try:
        assert restored.verify_chain()
    finally:
        restored.close()
