"""Partition the persisted paper scoreboard and attach the daily net-profit KPI."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sentinel_agents.lab import SPECS
from sqlalchemy import create_engine, text

_CLOSE_EVENT_TYPES = (
    "SIGNAL_CLOSE",
    "STOP_CLOSE",
    "PAIR_SIGNAL_CLOSE",
    "PAIR_STOP_CLOSE",
    "RISK_PROTECTION_CLOSE",
)


def partition_report(
    payload: dict[str, Any],
    *,
    daily_profit_target: dict[str, Any] | None = None,
) -> dict[str, Any]:
    strategies = payload.get("strategies")
    if not isinstance(strategies, list):
        raise ValueError("paper report strategies must be a list")

    main: list[dict[str, Any]] = []
    research: list[dict[str, Any]] = []
    for raw in strategies:
        if not isinstance(raw, dict):
            raise ValueError("paper report strategy entry must be an object")
        item = dict(raw)
        version = str(item.get("version", ""))
        spec = SPECS.get(version)
        group = spec.group if spec is not None else "unknown"
        item["group"] = group
        if group == "main":
            main.append(item)
        elif group == "research":
            research.append(item)

    activity_versions = {"v2.9", "v3.7", "v3.8", "v3.9", "v3.10", "v3.11"}
    activity = [item for item in research if item.get("version") in activity_versions]

    payload["strategies"] = [*main, *research]
    payload["main_strategies"] = main
    payload["research_strategies"] = research
    payload["activity_challengers"] = activity
    payload["leader"] = main[0]["version"] if main else None
    payload["research_leader"] = research[0]["version"] if research else None
    payload["activity_leader"] = activity[0]["version"] if activity else None
    payload["main_strategy_count"] = len(main)
    payload["research_strategy_count"] = len(research)
    payload["activity_challenger_count"] = len(activity)

    if daily_profit_target is not None:
        payload["daily_profit_target"] = daily_profit_target
        _replace_turnover_target_with_profit_target(payload, daily_profit_target)
    return payload


def partition_report_file(
    path: Path,
    *,
    database_url: str | None = None,
    daily_net_profit_target_usd: float = 500.0,
) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("paper report root must be an object")

    daily_profit_target = None
    if database_url is not None:
        daily_profit_target = _daily_profit_target_from_ledger(
            database_url,
            payload,
            target_net_profit_usd=daily_net_profit_target_usd,
        )

    partitioned = partition_report(payload, daily_profit_target=daily_profit_target)
    path.write_text(json.dumps(partitioned, indent=2, sort_keys=True), encoding="utf-8")
    return partitioned


def _daily_profit_target_from_ledger(
    database_url: str,
    report: dict[str, Any],
    *,
    target_net_profit_usd: float,
) -> dict[str, Any]:
    """Compute today's realized PAPER P/L from immutable close-event ledger records."""
    if target_net_profit_usd <= 0:
        raise ValueError("daily net-profit target must be positive")

    latest_run = report.get("latest_run")
    if not isinstance(latest_run, dict):
        raise ValueError("paper report latest_run must be an object")
    started_at = latest_run.get("started_at")
    if started_at is None:
        raise ValueError("paper report latest_run.started_at is required")
    day = _as_utc_datetime(started_at).date()

    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        "SELECT timestamp, version, event_type, payload_json "
                        "FROM paper_ledger_events "
                        "WHERE event_type IN ('SIGNAL_CLOSE','STOP_CLOSE',"
                        "'PAIR_SIGNAL_CLOSE','PAIR_STOP_CLOSE','RISK_PROTECTION_CLOSE') "
                        "ORDER BY sequence ASC"
                    )
                )
                .mappings()
                .all()
            )
    finally:
        engine.dispose()

    by_version = {version: 0.0 for version in SPECS}
    realized_net_pnl = 0.0
    recorded_fees = 0.0
    closed_events = 0
    wins = 0
    losses = 0
    breakeven = 0
    excluded_missing_realized_pnl = 0

    for row in rows:
        if _as_utc_datetime(row["timestamp"]).date() != day:
            continue
        event_payload = json.loads(str(row["payload_json"]))
        if not isinstance(event_payload, dict):
            excluded_missing_realized_pnl += 1
            continue
        realized = _finite_float(event_payload.get("realized_pnl"))
        if realized is None:
            excluded_missing_realized_pnl += 1
            continue

        closed_events += 1
        realized_net_pnl += realized
        if realized > 0:
            wins += 1
        elif realized < 0:
            losses += 1
        else:
            breakeven += 1

        version = str(row["version"])
        by_version.setdefault(version, 0.0)
        by_version[version] += realized

        fees = _recorded_total_fees(event_payload)
        if fees is not None:
            recorded_fees += fees

    return {
        "utc_date": day.isoformat(),
        "goal_type": "realized_net_profit",
        "realized_net_pnl_usd": realized_net_pnl,
        "target_net_profit_usd": target_net_profit_usd,
        "target_met": realized_net_pnl >= target_net_profit_usd,
        "shortfall_usd": max(0.0, target_net_profit_usd - realized_net_pnl),
        "excess_usd": max(0.0, realized_net_pnl - target_net_profit_usd),
        "closed_events": closed_events,
        "wins": wins,
        "losses": losses,
        "breakeven": breakeven,
        "recorded_fees_usd": recorded_fees,
        "excluded_missing_realized_pnl": excluded_missing_realized_pnl,
        "by_version_realized_net_pnl_usd": by_version,
        "calculation": (
            "Sum immutable close-event realized_pnl for the UTC day. Recorded realized_pnl "
            "already includes entry/exit commissions and executable bid/ask fills, so fees "
            "are not subtracted a second time."
        ),
        "policy": (
            "Primary research KPI only. The +$500/day target is not guaranteed and never "
            "authorizes forced entries, risk-limit bypasses, backfill, or real-money orders."
        ),
    }


def _replace_turnover_target_with_profit_target(
    report: dict[str, Any], daily_profit_target: dict[str, Any]
) -> None:
    activity = report.get("daily_activity")
    if not isinstance(activity, dict):
        return

    activity.pop("target_open_notional_usd", None)
    activity["realized_net_pnl_usd"] = daily_profit_target["realized_net_pnl_usd"]
    activity["target_net_profit_usd"] = daily_profit_target["target_net_profit_usd"]
    activity["target_met"] = daily_profit_target["target_met"]
    activity["shortfall_usd"] = daily_profit_target["shortfall_usd"]
    activity["by_version_realized_net_pnl_usd"] = daily_profit_target[
        "by_version_realized_net_pnl_usd"
    ]
    activity["turnover_is_target"] = False
    activity["policy"] = (
        "gross_open_notional_usd is informational turnover only. The primary target is "
        "+$500 realized net PAPER P/L per UTC day; no trade is forced to hit it."
    )


def _recorded_total_fees(payload: dict[str, Any]) -> float | None:
    total_fees = _finite_float(payload.get("total_fees"))
    if total_fees is not None:
        return total_fees
    entry_fee = _finite_float(payload.get("entry_fee"))
    exit_fee = _finite_float(payload.get("exit_fee"))
    if entry_fee is None or exit_fee is None:
        return None
    return entry_fee + exit_fee


def _finite_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def _as_utc_datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Partition Sentinel paper scoreboard")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--database-url")
    parser.add_argument("--daily-net-profit-target-usd", type=float, default=500.0)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    partition_report_file(
        args.input,
        database_url=args.database_url,
        daily_net_profit_target_usd=args.daily_net_profit_target_usd,
    )


if __name__ == "__main__":
    main()
