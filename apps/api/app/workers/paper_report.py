"""Build a compact, source-of-truth report from persisted paper runtime state."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from sentinel_agents.lab import SPECS, AssetClass, MarketFeatures
from sentinel_agents.lab.database_ledger import DatabaseLedger
from sentinel_agents.runtime import FeatureBuilder, MarketObservation
from sqlalchemy import create_engine, text

from app.services.paper_stats import _build_strategy_status

_CLOSE_EVENT_TYPES = (
    "SIGNAL_CLOSE",
    "STOP_CLOSE",
    "PAIR_SIGNAL_CLOSE",
    "PAIR_STOP_CLOSE",
    "RISK_PROTECTION_CLOSE",
)


def build_paper_report(database_url: str) -> dict[str, Any]:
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


def write_paper_report(database_url: str, output: Path) -> dict[str, Any]:
    payload = build_paper_report(database_url)
    output.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return payload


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


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Sentinel paper-state report")
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    payload = write_paper_report(args.database_url, args.output)
    print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
