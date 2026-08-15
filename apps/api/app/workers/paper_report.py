"""Build a compact, source-of-truth report from persisted paper runtime state."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from sentinel_agents.lab import AssetClass, MarketFeatures
from sentinel_agents.lab.database_ledger import DatabaseLedger
from sentinel_agents.runtime import FeatureBuilder, MarketObservation
from sqlalchemy import create_engine, text

from app.services.paper_stats import _build_strategy_status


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

    strategies: list[dict[str, Any]] = []
    for account in accounts:
        state = json.loads(str(account["state_json"]))
        status = _build_strategy_status(
            version=str(account["version"]),
            updated_at=_as_datetime(account["updated_at"]),
            state=state,
            latest_prices=latest_prices,
        )
        strategies.append(status.model_dump(mode="json"))
    strategies.sort(key=lambda item: float(item["return_pct"]), reverse=True)

    return {
        "mode": "paper",
        "real_orders_enabled": False,
        "run_count": run_count,
        "history_samples": {str(row["symbol"]): int(row["samples"]) for row in sample_rows},
        "ledger_events": {str(row["event_type"]): int(row["events"]) for row in event_rows},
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
