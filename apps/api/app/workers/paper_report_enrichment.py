"""Add read-only liquidation-cost and observability metrics to a PAPER summary."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean, median
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

DEFAULT_COMMISSION_RATE = 0.001

_SINGLE_CLOSE_EVENT_TYPES = {
    "SIGNAL_CLOSE",
    "STOP_CLOSE",
    "RISK_PROTECTION_CLOSE",
}
_PAIR_CLOSE_EVENT_TYPES = {
    "PAIR_SIGNAL_CLOSE",
    "PAIR_STOP_CLOSE",
}


def enrich_net_liquidation(
    payload: dict[str, Any], *, commission_rate: float = DEFAULT_COMMISSION_RATE
) -> dict[str, Any]:
    """Enrich a summary without mutating the trading ledger or strategy state."""
    strategies = payload.get("strategies")
    if not isinstance(strategies, list):
        payload["net_liquidation_reporting"] = _reporting_metadata(commission_rate)
        return payload

    for strategy in strategies:
        if not isinstance(strategy, dict):
            continue
        _enrich_strategy(strategy, commission_rate=commission_rate)

    payload["net_liquidation_reporting"] = _reporting_metadata(commission_rate)
    return payload


def enrich_observability(
    payload: dict[str, Any],
    *,
    database_url: str | None = None,
    previous_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Add forward-only risk, turnover, holding-time, cost and fragility diagnostics.

    No missing trade, fill, fee, or drawdown history is reconstructed. Turnover and holding
    metrics use only persisted ledger events. Historical maximum drawdown is the maximum of
    persisted hourly summary observations from the first run that contains this metric.
    """
    strategies = payload.get("strategies")
    if not isinstance(strategies, list):
        payload["paper_observability_reporting"] = _observability_reporting_metadata(
            ledger_status="unavailable",
            ledger_error="paper report strategies must be a list",
        )
        return payload

    previous_by_version = _strategy_index(previous_payload)
    cutoff = _report_cutoff(payload)
    coverage_start = _report_coverage_start(payload)

    events: list[dict[str, Any]] | None = None
    ledger_error: str | None = None
    if database_url:
        try:
            events = _load_ledger_events(database_url)
        except (SQLAlchemyError, ValueError, json.JSONDecodeError) as exc:
            ledger_error = str(exc)

    events_by_version: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    if events is not None:
        for event in events:
            events_by_version[event["version"]].append(event)

    fragility = _build_fragility_diagnostics(payload)
    fragility_by_version = fragility["by_version"]

    for strategy in strategies:
        if not isinstance(strategy, dict):
            continue
        version = str(strategy.get("version", ""))
        previous_strategy = previous_by_version.get(version)
        strategy["observability"] = _strategy_observability(
            strategy,
            events_by_version.get(version) if events is not None else None,
            cutoff=cutoff,
            previous_strategy=previous_strategy,
            default_coverage_start=coverage_start,
        )
        strategy["fragility"] = fragility_by_version.get(version)

    payload["fragility_diagnostics"] = fragility
    payload["paper_observability_reporting"] = _observability_reporting_metadata(
        ledger_status="ready" if events is not None else "unavailable",
        ledger_error=ledger_error,
    )
    return payload


def _enrich_strategy(strategy: dict[str, Any], *, commission_rate: float) -> None:
    positions = strategy.get("positions")
    if not isinstance(positions, list):
        positions = []

    estimated_exit_fees = 0.0
    complete = True
    for position in positions:
        if not isinstance(position, dict):
            complete = False
            continue
        exit_fee = _estimate_position_exit_fee(position, commission_rate=commission_rate)
        if exit_fee is None:
            position["estimated_exit_fee"] = None
            position["unrealized_pnl_after_exit_fee"] = None
            complete = False
            continue
        position["estimated_exit_fee"] = exit_fee
        before_exit_fee = _finite_float(position.get("unrealized_pnl_before_exit_fee"))
        position["unrealized_pnl_after_exit_fee"] = (
            before_exit_fee - exit_fee if before_exit_fee is not None else None
        )
        estimated_exit_fees += exit_fee

    equity = _finite_float(strategy.get("equity"))
    starting_equity = _finite_float(strategy.get("starting_equity"))
    if starting_equity is None:
        starting_equity = 1000.0

    net_equity = equity - estimated_exit_fees if equity is not None and complete else None
    strategy["estimated_exit_fees"] = estimated_exit_fees if complete else None
    strategy["net_liquidation_equity"] = net_equity
    strategy["net_liquidation_complete"] = complete
    strategy["net_liquidation_return_pct"] = (
        ((net_equity / starting_equity) - 1.0) * 100.0
        if net_equity is not None and starting_equity > 0
        else None
    )


def _strategy_observability(
    strategy: dict[str, Any],
    events: list[dict[str, Any]] | None,
    *,
    cutoff: datetime | None,
    previous_strategy: dict[str, Any] | None,
    default_coverage_start: str | None,
) -> dict[str, Any]:
    current_drawdown = _finite_float(strategy.get("drawdown_pct"))
    previous_observability = (
        previous_strategy.get("observability") if isinstance(previous_strategy, dict) else None
    )
    if not isinstance(previous_observability, dict):
        previous_observability = {}
    previous_max_drawdown = _finite_float(previous_observability.get("historical_max_drawdown_pct"))
    drawdown_values = [
        value for value in (previous_max_drawdown, current_drawdown) if value is not None
    ]
    historical_max_drawdown = max(drawdown_values) if drawdown_values else None
    drawdown_coverage_start = previous_observability.get("historical_max_drawdown_coverage_start")
    if not isinstance(drawdown_coverage_start, str) or not drawdown_coverage_start:
        drawdown_coverage_start = default_coverage_start

    fees = _finite_float(strategy.get("fees"))
    realized_pnl = _finite_float(strategy.get("realized_pnl"))
    trade_analytics = strategy.get("trade_analytics")
    gross_profit = (
        _finite_float(trade_analytics.get("gross_profit"))
        if isinstance(trade_analytics, dict)
        else None
    )

    metrics: dict[str, Any] = {
        "historical_max_drawdown_pct": historical_max_drawdown,
        "historical_max_drawdown_coverage_start": drawdown_coverage_start,
        "historical_max_drawdown_complete_history": False,
        "historical_max_drawdown_method": "max_persisted_summary_drawdown_forward_only",
        "turnover_usd": None,
        "turnover_multiple": None,
        "turnover_complete": False,
        "turnover_definition": "sum_of_persisted_entry_gross_notional",
        "time_in_market_pct": None,
        "time_in_market_complete": False,
        "time_in_market_coverage_start": None,
        "avg_holding_time_minutes": None,
        "median_holding_time_minutes": None,
        "closed_holding_samples": 0,
        "fees_to_gross_profit_pct": (
            fees / gross_profit * 100.0
            if fees is not None and gross_profit is not None and gross_profit > 0
            else None
        ),
        "fees_to_net_profit_pct": (
            fees / realized_pnl * 100.0
            if fees is not None and realized_pnl is not None and realized_pnl > 0
            else None
        ),
    }

    if events is None or cutoff is None:
        return metrics

    ledger_metrics = _ledger_observability(events, cutoff=cutoff, strategy=strategy)
    metrics.update(ledger_metrics)
    return metrics


def _ledger_observability(
    events: list[dict[str, Any]], *, cutoff: datetime, strategy: dict[str, Any]
) -> dict[str, Any]:
    ordered = sorted(events, key=lambda item: (item["timestamp"], item["sequence"]))
    starting_equity = _finite_float(strategy.get("starting_equity")) or 1000.0
    turnover = 0.0
    missing_turnover_notional = 0
    active: dict[tuple[str, str], datetime] = {}
    intervals: list[tuple[datetime, datetime]] = []
    closed_holding_seconds: list[float] = []
    unmatched_closes = 0
    duplicate_opens = 0
    invalid_events = 0
    coverage_start = ordered[0]["timestamp"] if ordered else None

    for event in ordered:
        event_type = event["event_type"]
        event_time = event["timestamp"]
        payload = event["payload"]

        if event_type == "OPEN":
            notional = _finite_float(payload.get("notional"))
            if notional is None:
                missing_turnover_notional += 1
            else:
                turnover += max(0.0, notional)
            symbol = payload.get("symbol")
            if not isinstance(symbol, str) or not symbol:
                invalid_events += 1
                continue
            key = ("single", symbol)
            if key in active:
                duplicate_opens += 1
                continue
            active[key] = event_time
            continue

        if event_type == "PAIR_OPEN":
            gross_notional = _finite_float(payload.get("gross_notional"))
            if gross_notional is None:
                missing_turnover_notional += 1
            else:
                turnover += max(0.0, gross_notional)
            pair_id = payload.get("pair_id")
            if not isinstance(pair_id, str) or not pair_id:
                invalid_events += 1
                continue
            key = ("pair", pair_id)
            if key in active:
                duplicate_opens += 1
                continue
            active[key] = event_time
            continue

        close_key = _close_episode_key(event_type, payload)
        if close_key is None:
            continue
        opened_at = active.pop(close_key, None)
        if opened_at is None:
            unmatched_closes += 1
            continue
        if event_time < opened_at:
            invalid_events += 1
            continue
        intervals.append((opened_at, event_time))
        closed_holding_seconds.append((event_time - opened_at).total_seconds())

    for opened_at in active.values():
        if cutoff < opened_at:
            invalid_events += 1
            continue
        intervals.append((opened_at, cutoff))

    complete = unmatched_closes == 0 and duplicate_opens == 0 and invalid_events == 0
    time_in_market_pct: float | None = None
    if complete and coverage_start is not None and cutoff >= coverage_start:
        denominator = (cutoff - coverage_start).total_seconds()
        if denominator > 0:
            occupied = _union_interval_seconds(intervals)
            time_in_market_pct = min(100.0, max(0.0, occupied / denominator * 100.0))
        else:
            time_in_market_pct = 0.0

    holding_minutes = [seconds / 60.0 for seconds in closed_holding_seconds]
    return {
        "turnover_usd": turnover,
        "turnover_multiple": turnover / starting_equity if starting_equity > 0 else None,
        "turnover_complete": missing_turnover_notional == 0,
        "turnover_missing_entry_notional_events": missing_turnover_notional,
        "time_in_market_pct": time_in_market_pct,
        "time_in_market_complete": complete,
        "time_in_market_coverage_start": coverage_start.isoformat() if coverage_start else None,
        "avg_holding_time_minutes": mean(holding_minutes) if complete and holding_minutes else None,
        "median_holding_time_minutes": (
            median(holding_minutes) if complete and holding_minutes else None
        ),
        "closed_holding_samples": len(holding_minutes),
        "time_in_market_unmatched_closes": unmatched_closes,
        "time_in_market_duplicate_opens": duplicate_opens,
        "time_in_market_invalid_events": invalid_events,
    }


def _close_episode_key(event_type: str, payload: dict[str, Any]) -> tuple[str, str] | None:
    is_pair_close = event_type in _PAIR_CLOSE_EVENT_TYPES or (
        event_type == "RISK_PROTECTION_CLOSE"
        and isinstance(payload.get("pair_id"), str)
        and isinstance(payload.get("symbols"), list)
    )
    if is_pair_close:
        pair_id = payload.get("pair_id")
        return ("pair", pair_id) if isinstance(pair_id, str) and pair_id else None
    if event_type not in _SINGLE_CLOSE_EVENT_TYPES:
        return None
    symbol = payload.get("symbol")
    return ("single", symbol) if isinstance(symbol, str) and symbol else None


def _union_interval_seconds(intervals: list[tuple[datetime, datetime]]) -> float:
    if not intervals:
        return 0.0
    ordered = sorted(intervals, key=lambda item: item[0])
    current_start, current_end = ordered[0]
    total = 0.0
    for start, end in ordered[1:]:
        if start <= current_end:
            current_end = max(current_end, end)
            continue
        total += max(0.0, (current_end - current_start).total_seconds())
        current_start, current_end = start, end
    total += max(0.0, (current_end - current_start).total_seconds())
    return total


def _build_fragility_diagnostics(payload: dict[str, Any]) -> dict[str, Any]:
    stress = payload.get("stress_diagnostics")
    stress = stress if isinstance(stress, dict) else {}
    cost_root = stress.get("COSTx2")
    delay_root = stress.get("DELAY")
    cost_by_version = cost_root.get("by_version") if isinstance(cost_root, dict) else {}
    delay_by_version = delay_root.get("by_version") if isinstance(delay_root, dict) else {}
    if not isinstance(cost_by_version, dict):
        cost_by_version = {}
    if not isinstance(delay_by_version, dict):
        delay_by_version = {}

    versions = {
        str(item.get("version"))
        for item in payload.get("strategies", [])
        if isinstance(item, dict) and item.get("version") is not None
    }
    by_version = {
        version: _classify_fragility(cost_by_version.get(version), delay_by_version.get(version))
        for version in sorted(versions)
    }
    return {
        "method": "positive_edge_survival_under_persisted_COSTx2_and_DELAY_samples",
        "mutates_ledger": False,
        "backfill": False,
        "thresholds": {
            "ROBUST_min_stress_retention_ratio": 0.50,
            "MODERATELY_FRAGILE_min_stress_retention_ratio": 0.25,
            "EDGE_DISAPPEARS": "any positive-baseline diagnostic sample crosses to <= 0",
        },
        "by_version": by_version,
    }


def _classify_fragility(cost: object, delay: object) -> dict[str, Any]:
    cost = cost if isinstance(cost, dict) else {}
    delay = delay if isinstance(delay, dict) else {}
    cost_baseline = _finite_float(cost.get("baseline_realized_pnl"))
    cost_x2 = _finite_float(cost.get("cost_x2_realized_pnl"))
    cost_samples = _int_or_zero(cost.get("eligible_closed_trades"))
    delay_baseline = _finite_float(delay.get("baseline_realized_pnl"))
    delay_pnl = _finite_float(delay.get("delay_realized_pnl"))
    delay_samples = _int_or_zero(delay.get("eligible_closed_trades"))

    result: dict[str, Any] = {
        "classification": None,
        "reason": "insufficient_immutable_data",
        "cost_baseline_pnl": cost_baseline,
        "cost_x2_pnl": cost_x2,
        "cost_x2_samples": cost_samples,
        "delay_baseline_pnl": delay_baseline,
        "delay_pnl": delay_pnl,
        "delay_samples": delay_samples,
        "inputs_complete": cost_samples > 0 and delay_samples > 0,
        "min_stress_retention_ratio": None,
    }
    if cost_samples <= 0 or cost_baseline is None or cost_x2 is None:
        return result
    if cost_baseline <= 0:
        result["classification"] = "FRAGILE"
        result["reason"] = "no_positive_baseline_edge_in_COSTx2_sample"
        return result
    if cost_x2 <= 0:
        result["classification"] = "EDGE_DISAPPEARS"
        result["reason"] = "positive_baseline_edge_disappears_under_COSTx2"
        result["min_stress_retention_ratio"] = cost_x2 / cost_baseline
        return result

    retention = [cost_x2 / cost_baseline]
    if (
        delay_samples > 0
        and delay_baseline is not None
        and delay_baseline > 0
        and delay_pnl is not None
        and delay_pnl <= 0
    ):
        result["classification"] = "EDGE_DISAPPEARS"
        result["reason"] = "positive_baseline_edge_disappears_under_DELAY"
        result["min_stress_retention_ratio"] = delay_pnl / delay_baseline
        return result
    if (
        delay_samples > 0
        and delay_baseline is not None
        and delay_baseline > 0
        and delay_pnl is not None
    ):
        retention.append(delay_pnl / delay_baseline)

    floor = min(retention)
    result["min_stress_retention_ratio"] = floor
    if floor >= 0.50:
        result["classification"] = "ROBUST"
        result["reason"] = "positive_edge_retains_at_least_half_under_available_stress_samples"
    elif floor >= 0.25:
        result["classification"] = "MODERATELY_FRAGILE"
        result["reason"] = "positive_edge_survives_but_retention_is_below_half"
    else:
        result["classification"] = "FRAGILE"
        result["reason"] = "positive_edge_survives_but_retention_is_below_one_quarter"
    return result


def _load_ledger_events(database_url: str) -> list[dict[str, Any]]:
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        "SELECT sequence, timestamp, version, event_type, payload_json "
                        "FROM paper_ledger_events ORDER BY sequence ASC"
                    )
                )
                .mappings()
                .all()
            )
    finally:
        engine.dispose()

    events: list[dict[str, Any]] = []
    for row in rows:
        timestamp = _parse_timestamp(row["timestamp"])
        if timestamp is None:
            raise ValueError(f"invalid ledger timestamp at sequence {row['sequence']}")
        payload = json.loads(str(row["payload_json"]))
        if not isinstance(payload, dict):
            raise ValueError(f"invalid ledger payload at sequence {row['sequence']}")
        events.append(
            {
                "sequence": int(row["sequence"]),
                "timestamp": timestamp,
                "version": str(row["version"]),
                "event_type": str(row["event_type"]),
                "payload": payload,
            }
        )
    return events


def _strategy_index(payload: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(payload, dict):
        return {}
    strategies = payload.get("strategies")
    if not isinstance(strategies, list):
        return {}
    return {
        str(item.get("version")): item
        for item in strategies
        if isinstance(item, dict) and item.get("version") is not None
    }


def _report_cutoff(payload: dict[str, Any]) -> datetime | None:
    latest_run = payload.get("latest_run")
    if not isinstance(latest_run, dict):
        return None
    return _parse_timestamp(latest_run.get("finished_at")) or _parse_timestamp(
        latest_run.get("started_at")
    )


def _report_coverage_start(payload: dict[str, Any]) -> str | None:
    latest_run = payload.get("latest_run")
    if not isinstance(latest_run, dict):
        return None
    value = latest_run.get("started_at")
    return str(value) if value is not None else None


def _parse_timestamp(value: object) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _estimate_position_exit_fee(
    position: dict[str, Any], *, commission_rate: float
) -> float | None:
    side = position.get("side")
    if side not in {"long", "short"}:
        return None
    notional = _finite_float(position.get("notional"))
    quantity = _finite_float(position.get("quantity"))
    entry_price = _finite_float(position.get("entry_price"))
    exit_price = _finite_float(position.get("current_exit_price"))
    if notional is None or quantity is None or entry_price is None or exit_price is None:
        return None

    direction = 1.0 if side == "long" else -1.0
    gross_pnl = direction * quantity * (exit_price - entry_price)
    exit_notional = max(0.0, notional + gross_pnl)
    return exit_notional * commission_rate


def _reporting_metadata(commission_rate: float) -> dict[str, Any]:
    return {
        "method": "mark_to_executable_exit_minus_estimated_exit_commission",
        "commission_rate": commission_rate,
        "mutates_ledger": False,
        "backfill": False,
        "definition": (
            "Net-liquidation equity subtracts the commission that the canonical PAPER broker "
            "would charge to close each currently priced open position immediately. Existing "
            "bid/ask exit marks remain unchanged; historical spread costs are not reconstructed."
        ),
    }


def _observability_reporting_metadata(
    *, ledger_status: str, ledger_error: str | None
) -> dict[str, Any]:
    return {
        "ledger_status": ledger_status,
        "ledger_error": ledger_error,
        "mutates_ledger": False,
        "backfill": False,
        "turnover_definition": "sum of persisted OPEN.notional and PAIR_OPEN.gross_notional",
        "time_in_market_definition": (
            "union of explicitly matched persisted open/close intervals divided by "
            "ledger coverage; returns null when unmatched or "
            "inconsistent lifecycle events are observed"
        ),
        "historical_max_drawdown_definition": (
            "maximum persisted summary drawdown observed from metric activation forward; "
            "pre-activation drawdown is not reconstructed"
        ),
    }


def _finite_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, (float, str)):
        try:
            return max(0, int(value))
        except (ValueError, OverflowError):
            return 0
    return 0


def _load_previous_summary(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else None


def enrich_file(
    path: Path,
    *,
    commission_rate: float = DEFAULT_COMMISSION_RATE,
    database_url: str | None = None,
    previous_summary: Path | None = None,
) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("paper summary root must be an object")
    previous_payload = _load_previous_summary(previous_summary)
    enriched = enrich_net_liquidation(payload, commission_rate=commission_rate)
    enriched = enrich_observability(
        enriched,
        database_url=database_url,
        previous_payload=previous_payload,
    )
    path.write_text(json.dumps(enriched, indent=2, sort_keys=True), encoding="utf-8")
    return enriched


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Add net-liquidation and observability metrics to PAPER summary"
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--commission-rate", type=float, default=DEFAULT_COMMISSION_RATE)
    parser.add_argument("--database-url")
    parser.add_argument("--previous-summary", type=Path)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    payload = enrich_file(
        args.input,
        commission_rate=args.commission_rate,
        database_url=args.database_url,
        previous_summary=args.previous_summary,
    )
    print(
        json.dumps(
            {
                "net_liquidation_reporting": payload.get("net_liquidation_reporting", {}),
                "paper_observability_reporting": payload.get("paper_observability_reporting", {}),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
