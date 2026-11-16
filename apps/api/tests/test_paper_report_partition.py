import json
from datetime import UTC, datetime
from pathlib import Path

from app.workers.paper_report_partition import partition_report, partition_report_file
from sentinel_agents.lab.database_ledger import DatabaseLedger

NOW = datetime(2026, 10, 10, 0, 7, tzinfo=UTC)


def test_partition_keeps_main_leader_separate_from_research() -> None:
    payload = {
        "leader": "v3.0",
        "strategies": [
            {"version": "v3.0", "return_pct": 10.0},
            {"version": "v2.4", "return_pct": 2.0},
            {"version": "v2.8", "return_pct": 1.0},
            {"version": "v3.7", "return_pct": 0.5},
            {"version": "v2.9", "return_pct": 0.4},
            {"version": "v3.10", "return_pct": 0.3},
            {"version": "v3.4", "return_pct": 0.0},
        ],
    }

    result = partition_report(payload)

    assert result["leader"] == "v2.4"
    assert result["research_leader"] == "v3.0"
    assert result["main_strategy_count"] == 2
    assert result["research_strategy_count"] == 5
    assert result["activity_challenger_count"] == 3
    assert result["activity_leader"] == "v3.7"
    assert [item["version"] for item in result["main_strategies"]] == ["v2.4", "v2.8"]
    assert [item["version"] for item in result["research_strategies"]] == [
        "v3.0",
        "v3.7",
        "v2.9",
        "v3.10",
        "v3.4",
    ]
    assert [item["version"] for item in result["activity_challengers"]] == [
        "v3.7",
        "v2.9",
        "v3.10",
    ]
    assert all(item["group"] == "main" for item in result["main_strategies"])
    assert all(item["group"] == "research" for item in result["research_strategies"])


def test_published_daily_target_is_realized_net_profit_not_turnover(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'paper.db'}"
    ledger = DatabaseLedger(database_url, create_schema=True)
    try:
        ledger.append(
            timestamp=NOW,
            version="v3.9",
            event_type="OPEN",
            payload={"symbol": "BTC/USD", "notional": 5000.0},
        )
        ledger.append(
            timestamp=NOW,
            version="v3.9",
            event_type="SIGNAL_CLOSE",
            payload={
                "symbol": "BTC/USD",
                "realized_pnl": 25.0,
                "entry_fee": 1.0,
                "exit_fee": 1.0,
                "total_fees": 2.0,
            },
        )
    finally:
        ledger.close()

    summary_path = tmp_path / "summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "latest_run": {"started_at": NOW.isoformat()},
                "daily_activity": {
                    "utc_date": NOW.date().isoformat(),
                    "open_events": 1,
                    "gross_open_notional_usd": 5000.0,
                    "target_open_notional_usd": 500.0,
                    "target_met": True,
                    "shortfall_usd": 0.0,
                    "by_version_open_notional_usd": {"v3.9": 5000.0},
                },
                "strategies": [{"version": "v3.9", "return_pct": 0.0}],
            }
        ),
        encoding="utf-8",
    )

    result = partition_report_file(summary_path, database_url=database_url)

    target = result["daily_profit_target"]
    assert target["goal_type"] == "realized_net_profit"
    assert target["realized_net_pnl_usd"] == 25.0
    assert target["target_net_profit_usd"] == 500.0
    assert target["target_met"] is False
    assert target["shortfall_usd"] == 475.0
    assert target["recorded_fees_usd"] == 2.0
    assert target["by_version_realized_net_pnl_usd"]["v3.9"] == 25.0

    activity = result["daily_activity"]
    assert activity["gross_open_notional_usd"] == 5000.0
    assert activity["turnover_is_target"] is False
    assert "target_open_notional_usd" not in activity
    assert activity["realized_net_pnl_usd"] == 25.0
    assert activity["target_net_profit_usd"] == 500.0
    assert activity["target_met"] is False
    assert activity["shortfall_usd"] == 475.0
