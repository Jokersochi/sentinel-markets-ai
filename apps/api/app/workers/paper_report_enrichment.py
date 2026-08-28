"""Add read-only liquidation-cost metrics to a persisted PAPER summary."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

DEFAULT_COMMISSION_RATE = 0.001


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
    if (
        notional is None
        or quantity is None
        or entry_price is None
        or exit_price is None
    ):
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


def _finite_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def enrich_file(path: Path, *, commission_rate: float = DEFAULT_COMMISSION_RATE) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("paper summary root must be an object")
    enriched = enrich_net_liquidation(payload, commission_rate=commission_rate)
    path.write_text(json.dumps(enriched, indent=2, sort_keys=True), encoding="utf-8")
    return enriched


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Add net-liquidation metrics to PAPER summary")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--commission-rate", type=float, default=DEFAULT_COMMISSION_RATE)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    payload = enrich_file(args.input, commission_rate=args.commission_rate)
    print(json.dumps(payload.get("net_liquidation_reporting", {}), sort_keys=True))


if __name__ == "__main__":
    main()
