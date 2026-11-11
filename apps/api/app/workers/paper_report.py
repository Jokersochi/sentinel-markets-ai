"""Build a compact, source-of-truth report from persisted paper runtime state."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sentinel_agents.lab import SPECS, AssetClass, MarketFeatures
from sentinel_agents.lab.database_ledger import DatabaseLedger
from sentinel_agents.runtime import DEFAULT_UNIVERSE, FeatureBuilder, MarketObservation
from sqlalchemy import create_engine, text

from app.services.paper_stats import _build_strategy_status
from app.workers.paper_forward_comparison import compare_forward_cohort

_CLOSE_EVENT_TYPES = (
    "SIGNAL_CLOSE",
    "STOP_CLOSE",
    "PAIR_SIGNAL_CLOSE",
    "PAIR_STOP_CLOSE",
    "RISK_PROTECTION_CLOSE",
)


def build_paper_report(
    database_url: str,
    *,
    equity_snapshot_path: str | Path | None = None,
    snapshot_commit: str | None = None,
    snapshot_sync_status: str | None = None,
) -> dict[str, Any]:
    ledger = DatabaseLedger(database_url)
    try:
        if not ledger.verify_chain():
            raise RuntimeError("paper ledger hash chain verification failed")
    finally:
        ledger.close()

    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            run = (
                connection.execute(
                    text(
                        "SELECT started_at, finished_at, status, universe_size, tradable_quotes, "
                        "decisions_json, errors_json FROM paper_runtime_runs "
                        "ORDER BY id DESC LIMIT 1"
                    )
                )
                .mappings()
                .first()
            )
            if run is None:
                raise RuntimeError("paper runtime did not persist a run")

            run_count = int(
                connection.execute(text("SELECT COUNT(*) FROM paper_runtime_runs")).scalar_one()
            )
            runtime_run_starts = (
                connection.execute(
                    text("SELECT started_at FROM paper_runtime_runs ORDER BY id ASC")
                )
                .scalars()
                .all()
            )
            accounts = (
                connection.execute(
                    text(
                        "SELECT version, updated_at, state_json "
                        "FROM paper_account_state ORDER BY version"
                    )
                )
                .mappings()
                .all()
            )
            snapshots = (
                connection.execute(
                    text(
                        "SELECT captured_at, symbol, asset_class, bid, ask, source, "
                        "change_percent_24h, market_open, synthetic_spread_bps "
                        "FROM paper_market_snapshots ORDER BY captured_at ASC, id ASC"
                    )
                )
                .mappings()
                .all()
            )
            sample_rows = (
                connection.execute(
                    text(
                        "SELECT symbol, COUNT(*) AS samples "
                        "FROM paper_market_snapshots GROUP BY symbol"
                    )
                )
                .mappings()
                .all()
            )
            event_rows = (
                connection.execute(
                    text(
                        "SELECT event_type, COUNT(*) AS events "
                        "FROM paper_ledger_events GROUP BY event_type ORDER BY event_type"
                    )
                )
                .mappings()
                .all()
            )
            recent_event_rows = (
                connection.execute(
                    text(
                        "SELECT sequence, timestamp, version, event_type, payload_json "
                        "FROM paper_ledger_events ORDER BY sequence DESC LIMIT 20"
                    )
                )
                .mappings()
                .all()
            )
            ledger_event_rows = (
                connection.execute(
                    text(
                        "SELECT sequence, timestamp, version, event_type, payload_json "
                        "FROM paper_ledger_events ORDER BY sequence ASC"
                    )
                )
                .mappings()
                .all()
            )
            close_event_rows = (
                connection.execute(
                    text(
                        "SELECT sequence, timestamp, version, event_type, payload_json "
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

    histories: dict[str, list[MarketObservation]] = defaultdict(list)
    latest_prices: dict[str, tuple[float, float]] = {}
    for row in snapshots:
        symbol = str(row["symbol"])
        observation = MarketObservation(
            captured_at=_as_datetime(row["captured_at"]),
            symbol=symbol,
            asset_class=AssetClass(str(row["asset_class"])),
            bid=float(row["bid"]),
            ask=float(row["ask"]),
            source=str(row["source"]),
            change_percent_24h=float(row["change_percent_24h"]),
            market_open=bool(row["market_open"]),
            synthetic_spread_bps=float(row["synthetic_spread_bps"]),
        )
        histories[symbol].append(observation)
        latest_prices[symbol] = (observation.bid, observation.ask)

    feature_builder = FeatureBuilder()
    built_features: dict[str, MarketFeatures] = {}
    feature_diagnostics: dict[str, dict[str, Any]] = {}
    for symbol, history in sorted(histories.items()):
        feature = feature_builder.build(symbol, history[-72:])
        built_features[symbol] = feature
        feature_diagnostics[symbol] = _feature_payload(feature, samples=len(history))

    pair_diagnostics: dict[str, Any] | None = None
    btc = built_features.get("BTC/USD")
    eth = built_features.get("ETH/USD")
    if btc is not None and eth is not None:
        pair = feature_builder.build_pair(
            btc,
            histories.get("BTC/USD", [])[-72:],
            histories.get("ETH/USD", [])[-72:],
        )
        pair_diagnostics = {
            "pair": "BTC/USD~ETH/USD",
            "correlation": pair.correlation,
            "z_score": pair.pair_z_score,
            "correlation_threshold": 0.75,
            "absolute_z_threshold": 2.0,
        }

    closed_trades = [
        {
            "sequence": int(row["sequence"]),
            "timestamp": str(row["timestamp"]),
            "version": str(row["version"]),
            "event_type": str(row["event_type"]),
            "payload": json.loads(str(row["payload_json"])),
        }
        for row in close_event_rows
    ]
    trade_analytics = _trade_analytics(closed_trades)
    ledger_events = [_ledger_event_payload(row) for row in ledger_event_rows]
    forward_comparison = compare_forward_cohort(
        ledger_events,
        histories,
        [_as_utc_datetime(start) for start in runtime_run_starts],
    )
    latest_run_started_at = _as_utc_datetime(run["started_at"])
    daily_activity = _daily_activity(
        ledger_events,
        latest_run_started_at,
        target_open_notional_usd=500.0,
    )
    stress_diagnostics = {
        "COSTx2": _cost_x2_diagnostics(closed_trades),
        "DELAY": _delay_diagnostics(ledger_events, histories),
    }
    market_data_diagnostics = _market_data_diagnostics(
        equity_snapshot_path,
        latest_run_started_at=latest_run_started_at,
        latest_run_errors=json.loads(str(run["errors_json"])),
        snapshots=snapshots,
        snapshot_commit=snapshot_commit,
        snapshot_sync_status=snapshot_sync_status,
    )

    strategies: list[dict[str, Any]] = []
    for account in accounts:
        version = str(account["version"])
        state = json.loads(str(account["state_json"]))
        status = _build_strategy_status(
            version=version,
            updated_at=_as_datetime(account["updated_at"]),
            state=state,
            latest_prices=latest_prices,
        )
        payload = status.model_dump(mode="json")
        payload["positions"] = _position_payloads(state, latest_prices)
        payload["trade_analytics"] = trade_analytics["by_version"][version]
        payload["risk_protection"] = _risk_protection_payload(version, state)
        strategies.append(payload)
    strategies.sort(key=lambda item: float(item["return_pct"]), reverse=True)

    recent_events = [
        {
            "sequence": int(row["sequence"]),
            "timestamp": str(row["timestamp"]),
            "version": str(row["version"]),
            "event_type": str(row["event_type"]),
            "payload": json.loads(str(row["payload_json"])),
        }
        for row in recent_event_rows
    ]

    return {
        "mode": "paper",
        "real_orders_enabled": False,
        "run_count": run_count,
        "history_samples": {str(row["symbol"]): int(row["samples"]) for row in sample_rows},
        "ledger_events": {str(row["event_type"]): int(row["events"]) for row in event_rows},
        "recent_ledger_events": recent_events,
        "trade_analytics": trade_analytics,
        "daily_activity": daily_activity,
        "stress_diagnostics": stress_diagnostics,
        "forward_comparison": forward_comparison,
        "market_data_diagnostics": market_data_diagnostics,
        "feature_diagnostics": feature_diagnostics,
        "pair_diagnostics": pair_diagnostics,
        "latest_run": {
            "started_at": str(run["started_at"]),
            "finished_at": str(run["finished_at"]),
            "status": str(run["status"]),
            "universe_size": int(run["universe_size"]),
            "tradable_quotes": int(run["tradable_quotes"]),
            "decisions": json.loads(str(run["decisions_json"])),
            "errors": json.loads(str(run["errors_json"])),
        },
        "leader": strategies[0]["version"] if strategies else None,
        "strategies": strategies,
    }


def write_paper_report(
    database_url: str,
    output: Path,
    *,
    equity_snapshot_path: str | Path | None = None,
    snapshot_commit: str | None = None,
    snapshot_sync_status: str | None = None,
) -> dict[str, Any]:
    payload = build_paper_report(
        database_url,
        equity_snapshot_path=equity_snapshot_path,
        snapshot_commit=snapshot_commit,
        snapshot_sync_status=snapshot_sync_status,
    )
    output.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return payload


def _ledger_event_payload(row: Any) -> dict[str, Any]:
    return {
        "sequence": int(row["sequence"]),
        "timestamp": str(row["timestamp"]),
        "version": str(row["version"]),
        "event_type": str(row["event_type"]),
        "payload": json.loads(str(row["payload_json"])),
    }


def _daily_activity(
    ledger_events: list[dict[str, Any]],
    now: datetime,
    *,
    target_open_notional_usd: float,
) -> dict[str, Any]:
    """Measure current-day forward PAPER entries without forcing trades."""
    day = _as_utc_datetime(now).date()
    by_version = {version: 0.0 for version in SPECS}
    open_events = 0
    gross_open_notional = 0.0

    for event in ledger_events:
        if _as_utc_datetime(event["timestamp"]).date() != day:
            continue
        event_type = event["event_type"]
        payload = event["payload"]
        notional: float | None = None
        if event_type == "OPEN":
            notional = _finite_float(payload.get("notional"))
        elif event_type == "PAIR_OPEN":
            notional = _finite_float(payload.get("gross_notional"))
        if notional is None or notional <= 0:
            continue
        open_events += 1
        gross_open_notional += notional
        version = event["version"]
        if version in by_version:
            by_version[version] += notional

    return {
        "utc_date": day.isoformat(),
        "open_events": open_events,
        "gross_open_notional_usd": gross_open_notional,
        "target_open_notional_usd": target_open_notional_usd,
        "target_met": gross_open_notional >= target_open_notional_usd,
        "shortfall_usd": max(0.0, target_open_notional_usd - gross_open_notional),
        "by_version_open_notional_usd": by_version,
        "policy": (
            "KPI only: strategies remain signal-, quality-, cost- and risk-gated; "
            "the target never authorizes a forced PAPER entry."
        ),
    }


def _cost_x2_diagnostics(closed_trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Reprice only recorded commissions; immutable fills and strategy logic stay untouched."""
    by_version = {
        version: _aggregate_cost_x2(
            [trade for trade in closed_trades if trade["version"] == version]
        )
        for version in SPECS
    }
    return {
        "method": "post_hoc_recorded_commissions_only",
        "definition": (
            "Subtract one additional copy of recorded entry/exit commissions from each "
            "eligible closed fill. Bid/ask spread stays embedded in the immutable fills and "
            "is not reconstructed as a separate historical cost."
        ),
        "mutates_ledger": False,
        "backfill": False,
        "all": _aggregate_cost_x2(closed_trades),
        "by_version": by_version,
    }


def _aggregate_cost_x2(trades: list[dict[str, Any]]) -> dict[str, Any]:
    baseline_pnl = 0.0
    doubled_cost_pnl = 0.0
    recorded_fees = 0.0
    eligible = 0
    missing_fields = 0
    for trade in trades:
        payload = trade["payload"]
        fee = _recorded_total_fees(payload)
        realized_pnl = _finite_float(payload.get("realized_pnl"))
        if fee is None or realized_pnl is None:
            missing_fields += 1
            continue
        eligible += 1
        baseline_pnl += realized_pnl
        recorded_fees += fee
        doubled_cost_pnl += realized_pnl - fee
    return {
        "closed_trades": len(trades),
        "eligible_closed_trades": eligible,
        "excluded_missing_immutable_cost_data": missing_fields,
        "baseline_realized_pnl": baseline_pnl,
        "recorded_commissions": recorded_fees,
        "additional_commissions_for_cost_x2": recorded_fees,
        "cost_x2_realized_pnl": doubled_cost_pnl,
        "cost_x2_delta": doubled_cost_pnl - baseline_pnl,
    }


def _delay_diagnostics(
    ledger_events: list[dict[str, Any]], histories: dict[str, list[MarketObservation]]
) -> dict[str, Any]:
    """Measure one-observation-later fills without rerunning signals, sizing, or cash state."""
    active_entries: dict[tuple[str, str], dict[str, Any]] = {}
    evaluated: list[tuple[str, float, float]] = []
    excluded = {
        "pair_events": 0,
        "missing_matching_open": 0,
        "missing_immutable_fill_data": 0,
        "missing_next_observation": 0,
    }

    for event in ledger_events:
        event_type = event["event_type"]
        payload = event["payload"]
        if event_type == "OPEN":
            symbol = payload.get("symbol")
            if isinstance(symbol, str):
                active_entries[(event["version"], symbol)] = event
            continue
        if event_type in {"PAIR_OPEN", "PAIR_SIGNAL_CLOSE", "PAIR_STOP_CLOSE"}:
            if event_type in {"PAIR_SIGNAL_CLOSE", "PAIR_STOP_CLOSE"}:
                excluded["pair_events"] += 1
            continue
        if event_type not in {"SIGNAL_CLOSE", "STOP_CLOSE", "RISK_PROTECTION_CLOSE"}:
            continue

        symbol = payload.get("symbol")
        if not isinstance(symbol, str):
            excluded["missing_immutable_fill_data"] += 1
            continue
        entry = active_entries.pop((event["version"], symbol), None)
        if entry is None:
            excluded["missing_matching_open"] += 1
            continue
        delayed = _delayed_trade_pnl(entry, event, histories.get(symbol, []))
        if delayed is None:
            excluded["missing_next_observation"] += 1
            continue
        baseline_pnl = _finite_float(payload.get("realized_pnl"))
        if baseline_pnl is None:
            excluded["missing_immutable_fill_data"] += 1
            continue
        evaluated.append((event["version"], baseline_pnl, delayed))

    by_version = {
        version: _aggregate_delay(
            [
                (baseline, delayed)
                for item_version, baseline, delayed in evaluated
                if item_version == version
            ]
        )
        for version in SPECS
    }
    all_results = _aggregate_delay([(baseline, delayed) for _, baseline, delayed in evaluated])
    return {
        "method": "one_observation_later_fixed_quantity_fill_stress",
        "definition": (
            "For eligible single-leg closed trades, substitute the first persisted quote after "
            "both the immutable entry and exit timestamps. Quantity and recorded commissions "
            "stay fixed; no signals, stops, cash constraints, or ledger records are replayed."
        ),
        "mutates_ledger": False,
        "backfill": False,
        "all": {**all_results, "excluded": excluded},
        "by_version": by_version,
    }


def _delayed_trade_pnl(
    entry: dict[str, Any], close: dict[str, Any], history: list[MarketObservation]
) -> float | None:
    entry_payload = entry["payload"]
    close_payload = close["payload"]
    side = entry_payload.get("side")
    quantity = _finite_float(entry_payload.get("quantity"))
    fee = _recorded_total_fees(close_payload)
    if side not in {"long", "short"} or quantity is None or fee is None:
        return None
    delayed_entry = _next_observation(history, _as_utc_datetime(entry["timestamp"]))
    delayed_exit = _next_observation(history, _as_utc_datetime(close["timestamp"]))
    if delayed_entry is None or delayed_exit is None:
        return None
    if side == "long":
        entry_price, exit_price = delayed_entry.ask, delayed_exit.bid
        direction = 1.0
    else:
        entry_price, exit_price = delayed_entry.bid, delayed_exit.ask
        direction = -1.0
    return direction * quantity * (exit_price - entry_price) - fee


def _aggregate_delay(results: list[tuple[float, float]]) -> dict[str, Any]:
    baseline_pnl = sum(baseline for baseline, _ in results)
    delayed_pnl = sum(delayed for _, delayed in results)
    return {
        "eligible_closed_trades": len(results),
        "baseline_realized_pnl": baseline_pnl,
        "delay_realized_pnl": delayed_pnl,
        "delay_delta": delayed_pnl - baseline_pnl,
    }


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


def _next_observation(
    history: list[MarketObservation], after: datetime
) -> MarketObservation | None:
    return next(
        (
            observation
            for observation in history
            if _as_utc_datetime(observation.captured_at) > after
        ),
        None,
    )


def _market_data_diagnostics(
    equity_snapshot_path: str | Path | None,
    *,
    latest_run_started_at: datetime,
    latest_run_errors: dict[str, Any],
    snapshots: Sequence[Any],
    snapshot_commit: str | None,
    snapshot_sync_status: str | None,
) -> dict[str, Any]:
    expected_symbols = sorted(
        instrument.symbol
        for instrument in DEFAULT_UNIVERSE
        if instrument.asset_class is AssetClass.ETF
    )
    latest_sources: defaultdict[str, int] = defaultdict(int)
    for row in snapshots:
        captured_at = _as_utc_datetime(row["captured_at"])
        if abs((captured_at - latest_run_started_at).total_seconds()) < 1.0:
            latest_sources[str(row["source"])] += 1
    snapshot_errors = sorted(
        error
        for error in latest_run_errors.values()
        if isinstance(error, str) and "equity snapshot" in error
    )
    handoff: dict[str, Any] = {
        "expected_equity_symbols": expected_symbols,
        "runtime_observation_sources": dict(sorted(latest_sources.items())),
        "runtime_snapshot_errors": snapshot_errors,
        "runtime_read_snapshot": any(source.startswith("alpaca_") for source in latest_sources),
        "snapshot_commit": snapshot_commit,
        "snapshot_sync_status": snapshot_sync_status,
    }
    if equity_snapshot_path is None:
        handoff["snapshot_provided_to_runtime"] = False
        return handoff

    handoff["snapshot_provided_to_runtime"] = True
    try:
        raw = Path(equity_snapshot_path).read_text(encoding="utf-8")
        payload = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        handoff["status"] = "unavailable"
        handoff["error"] = str(exc)
        return handoff
    if not isinstance(payload, dict):
        handoff["status"] = "invalid"
        handoff["error"] = "snapshot root must be an object"
        return handoff

    quotes = payload.get("quotes")
    quotes_by_symbol = quotes if isinstance(quotes, dict) else {}
    generated_at = _parse_optional_timestamp(payload.get("generated_at"))
    age_seconds = (
        (latest_run_started_at - generated_at).total_seconds() if generated_at is not None else None
    )
    missing_symbols = [symbol for symbol in expected_symbols if symbol not in quotes_by_symbol]
    market_open = payload.get("market_open") is True
    fresh_for_latest_run = age_seconds is not None and 0 <= age_seconds <= 900
    handoff.update(
        {
            "source": payload.get("source"),
            "generated_at": payload.get("generated_at"),
            "age_at_latest_run_seconds": age_seconds,
            "market_open": market_open,
            "quote_count": len(quotes_by_symbol),
            "missing_equity_symbols": missing_symbols,
            "fresh_for_latest_run": fresh_for_latest_run,
            "observability": payload.get("observability"),
        }
    )
    if not market_open:
        handoff["status"] = "market_closed"
    elif fresh_for_latest_run and not missing_symbols:
        handoff["status"] = "ready"
    else:
        handoff["status"] = "not_ready"
    return handoff


def _risk_protection_payload(version: str, state: dict[str, Any]) -> dict[str, Any]:
    limits = SPECS[version].limits
    return {
        "state": state.get("protection_state"),
        "risk_day": state.get("risk_day"),
        "day_start_equity": state.get("day_start_equity"),
        "daily_stop_pct": limits.daily_stop * 100.0,
        "risk_week": state.get("risk_week"),
        "week_start_equity": state.get("week_start_equity"),
        "weekly_stop_pct": limits.weekly_stop * 100.0,
        "peak_equity": state.get("peak_equity"),
        "max_drawdown_pct": limits.max_drawdown * 100.0,
        "max_drawdown_requires_manual_reset": True,
    }


def _trade_analytics(closed_trades: list[dict[str, Any]]) -> dict[str, Any]:
    by_version: dict[str, dict[str, Any]] = {}
    for version in SPECS:
        version_trades = [trade for trade in closed_trades if trade["version"] == version]
        by_version[version] = _aggregate_trades(version_trades)
    return {
        "all": _aggregate_trades(closed_trades),
        "by_version": by_version,
        "closed_trades": closed_trades[-50:],
        "r_note": (
            "R is only reported when immutable initial risk was captured at entry; "
            "legacy closed trades remain null rather than backfilled."
        ),
    }


def _aggregate_trades(trades: list[dict[str, Any]]) -> dict[str, Any]:
    pnl_values = [float(trade["payload"].get("realized_pnl", 0.0)) for trade in trades]
    wins = [value for value in pnl_values if value > 0]
    losses = [value for value in pnl_values if value < 0]
    breakeven = len(pnl_values) - len(wins) - len(losses)
    r_values = [
        float(value)
        for trade in trades
        if (value := trade["payload"].get("r_multiple")) is not None
    ]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    return {
        "closed_trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "breakeven": breakeven,
        "win_rate_pct": (len(wins) / len(trades) * 100.0 if trades else None),
        "total_realized_pnl": sum(pnl_values),
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "profit_factor": (gross_profit / gross_loss if gross_loss > 0 else None),
        "avg_trade_pnl": (sum(pnl_values) / len(pnl_values) if pnl_values else None),
        "avg_win": (sum(wins) / len(wins) if wins else None),
        "avg_loss": (sum(losses) / len(losses) if losses else None),
        "r_samples": len(r_values),
        "avg_r": (sum(r_values) / len(r_values) if r_values else None),
        "total_r": (sum(r_values) if r_values else None),
        "best_r": (max(r_values) if r_values else None),
        "worst_r": (min(r_values) if r_values else None),
    }


def _feature_payload(feature: MarketFeatures, *, samples: int) -> dict[str, Any]:
    return {
        "samples": samples,
        "regime": feature.regime.value,
        "score": feature.score,
        "trend_score": feature.trend_score,
        "mean_reversion_score": feature.mean_reversion_score,
        "relative_strength": feature.relative_strength,
        "realized_vol": feature.realized_vol,
        "atr_pct": feature.atr_pct,
        "adx": feature.adx,
        "z_score": feature.z_score,
        "confirmations": feature.confirmations,
        "absolute_trend_positive": feature.absolute_trend_positive,
        "absolute_trend_negative": feature.absolute_trend_negative,
        "reliable": bool(feature.feature_flags.get("reliable", False)),
    }


def _position_payloads(
    state: dict[str, Any], latest_prices: dict[str, tuple[float, float]]
) -> list[dict[str, Any]]:
    raw_positions = state.get("positions", {})
    if not isinstance(raw_positions, dict):
        return []
    positions: list[dict[str, Any]] = []
    for symbol, raw in sorted(raw_positions.items()):
        if not isinstance(raw, dict):
            continue
        side = str(raw.get("side", ""))
        entry_price = float(raw.get("entry_price", 0.0))
        quantity = float(raw.get("quantity", 0.0))
        entry_fee = float(raw.get("entry_fee", 0.0))
        current_exit_price: float | None = None
        unrealized_pnl: float | None = None
        quote = latest_prices.get(str(symbol))
        if quote is not None:
            bid, ask = quote
            current_exit_price = bid if side == "long" else ask
            direction = 1.0 if side == "long" else -1.0
            unrealized_pnl = direction * quantity * (current_exit_price - entry_price) - entry_fee
        positions.append(
            {
                "symbol": str(symbol),
                "side": side,
                "entry_price": entry_price,
                "stop_price": float(raw.get("stop_price", 0.0)),
                "initial_stop_price": raw.get("initial_stop_price"),
                "initial_risk_at_stop": raw.get("initial_risk_at_stop"),
                "entry_reason": raw.get("entry_reason"),
                "quantity": quantity,
                "notional": float(raw.get("notional", 0.0)),
                "opened_at": str(raw.get("opened_at", "")),
                "pair_id": raw.get("pair_id"),
                "current_exit_price": current_exit_price,
                "unrealized_pnl_before_exit_fee": unrealized_pnl,
            }
        )
    return positions


def _as_datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _as_utc_datetime(value: object) -> datetime:
    parsed = _as_datetime(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _parse_optional_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return _as_utc_datetime(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Sentinel paper-state report")
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--equity-snapshot", type=Path)
    parser.add_argument("--snapshot-commit")
    parser.add_argument("--snapshot-sync-status")
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    payload = write_paper_report(
        args.database_url,
        args.output,
        equity_snapshot_path=args.equity_snapshot,
        snapshot_commit=args.snapshot_commit,
        snapshot_sync_status=args.snapshot_sync_status,
    )
    print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
