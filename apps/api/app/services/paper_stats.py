"""Read-only paper runtime statistics."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from app.schemas.paper import (
    PaperExecutionCostDiagnostic,
    PaperRunStatus,
    PaperStatusResponse,
    PaperStrategyStatus,
)
from sentinel_agents.lab import PaperBroker
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class PaperStatsService:
    async def status(self, session: AsyncSession) -> PaperStatusResponse:
        account_rows = (
            (
                await session.execute(
                    text(
                        "SELECT version, updated_at, state_json "
                        "FROM paper_account_state ORDER BY version"
                    )
                )
            )
            .mappings()
            .all()
        )
        snapshot_rows = (
            (
                await session.execute(
                    text(
                        "SELECT symbol, bid, ask, captured_at "
                        "FROM paper_market_snapshots ORDER BY captured_at DESC LIMIT 500"
                    )
                )
            )
            .mappings()
            .all()
        )
        latest_prices: dict[str, tuple[float, float]] = {}
        for row in snapshot_rows:
            symbol = str(row["symbol"])
            if symbol not in latest_prices:
                latest_prices[symbol] = (float(row["bid"]), float(row["ask"]))

        commission_rate = PaperBroker().commission_rate
        strategies = [
            _build_strategy_status(
                version=str(row["version"]),
                updated_at=datetime.fromisoformat(str(row["updated_at"])),
                state=_load_object(str(row["state_json"])),
                latest_prices=latest_prices,
                commission_rate=commission_rate,
            )
            for row in account_rows
        ]
        strategies.sort(key=lambda item: item.return_pct, reverse=True)

        run_row = (
            (
                await session.execute(
                    text(
                        "SELECT started_at, finished_at, status, universe_size, tradable_quotes, "
                        "errors_json FROM paper_runtime_runs ORDER BY started_at DESC LIMIT 1"
                    )
                )
            )
            .mappings()
            .first()
        )
        latest_run = None
        if run_row is not None:
            latest_run = PaperRunStatus(
                started_at=_as_datetime(run_row["started_at"]),
                finished_at=_as_datetime(run_row["finished_at"]),
                status=str(run_row["status"]),
                universe_size=int(run_row["universe_size"]),
                tradable_quotes=int(run_row["tradable_quotes"]),
                errors=_load_string_map(str(run_row["errors_json"])),
            )

        ledger_rows = (
            (
                await session.execute(
                    text(
                        "SELECT event_type, payload_json FROM paper_ledger_events ORDER BY sequence"
                    )
                )
            )
            .mappings()
            .all()
        )
        execution_costs = _build_execution_cost_diagnostics(
            [
                {"event_type": str(row["event_type"]), "payload_json": str(row["payload_json"])}
                for row in ledger_rows
            ]
        )
        return PaperStatusResponse(
            latest_run=latest_run,
            strategies=strategies,
            execution_costs=execution_costs,
        )


def _build_strategy_status(
    *,
    version: str,
    updated_at: datetime,
    state: dict[str, Any],
    latest_prices: dict[str, tuple[float, float]],
    commission_rate: float = 0.001,
) -> PaperStrategyStatus:
    cash = float(state.get("cash", 0.0))
    starting_equity = float(state.get("starting_equity", 1000.0))
    peak_equity = float(state.get("peak_equity", starting_equity))
    equity = cash
    net_liquidation_equity = cash
    estimated_exit_fees = 0.0
    liquidation_available = True
    positions = state.get("positions", {})
    if not isinstance(positions, dict):
        positions = {}
    for symbol, raw_position in positions.items():
        if not isinstance(raw_position, dict):
            continue
        notional = float(raw_position.get("notional", 0.0))
        quantity = float(raw_position.get("quantity", 0.0))
        entry_price = float(raw_position.get("entry_price", 0.0))
        side = str(raw_position.get("side", "long"))
        latest = latest_prices.get(str(symbol))
        if latest is None:
            equity += notional
            liquidation_available = False
            continue
        bid, ask = latest
        exit_price = bid if side == "long" else ask
        direction = 1.0 if side == "long" else -1.0
        exit_notional = max(0.0, notional + direction * quantity * (exit_price - entry_price))
        equity += exit_notional
        exit_fee = exit_notional * commission_rate
        estimated_exit_fees += exit_fee
        net_liquidation_equity += exit_notional - exit_fee
    if not liquidation_available:
        net_liquidation_value: float | None = None
        net_liquidation_return_pct: float | None = None
    else:
        net_liquidation_value = net_liquidation_equity
        net_liquidation_return_pct = (
            ((net_liquidation_equity / starting_equity) - 1.0) * 100.0
            if starting_equity > 0
            else 0.0
        )
    return_pct = ((equity / starting_equity) - 1.0) * 100.0 if starting_equity > 0 else 0.0
    drawdown_pct = (
        max(0.0, (peak_equity - equity) / peak_equity * 100.0) if peak_equity > 0 else 0.0
    )
    return PaperStrategyStatus(
        version=version,
        updated_at=updated_at,
        cash=cash,
        equity=equity,
        realized_pnl=float(state.get("realized_pnl", 0.0)),
        fees=float(state.get("fees", 0.0)),
        open_positions=len(positions),
        return_pct=return_pct,
        drawdown_pct=drawdown_pct,
        net_liquidation_equity=net_liquidation_value,
        estimated_exit_fees=estimated_exit_fees,
        net_liquidation_return_pct=net_liquidation_return_pct,
    )


def _build_execution_cost_diagnostics(
    rows: list[dict[str, str]],
) -> list[PaperExecutionCostDiagnostic]:
    aggregates: dict[str, dict[str, float | int]] = {}

    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except (KeyError, TypeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        event_type = row.get("event_type", "")

        if event_type == "OPEN":
            symbol = _event_symbol(payload)
            if symbol is None:
                continue
            aggregate = _aggregate_for(aggregates, symbol)
            execution = _object(payload.get("execution"))
            if execution is not None:
                _apply_execution_metrics(aggregate, execution)
            else:
                _apply_legacy_entry_metrics(aggregate, payload)
            continue

        if event_type == "PAIR_OPEN":
            applied = False
            for symbol_key, execution_key in (
                ("first_symbol", "first_execution"),
                ("second_symbol", "second_execution"),
            ):
                symbol = payload.get(symbol_key)
                execution = _object(payload.get(execution_key))
                if isinstance(symbol, str) and symbol and execution is not None:
                    _apply_execution_metrics(_aggregate_for(aggregates, symbol), execution)
                    applied = True
            if not applied:
                symbol = _event_symbol(payload)
                if symbol is not None:
                    _apply_legacy_entry_metrics(_aggregate_for(aggregates, symbol), payload)
            continue

        if event_type in {
            "SIGNAL_CLOSE",
            "STOP_CLOSE",
            "PAIR_SIGNAL_CLOSE",
            "PAIR_STOP_CLOSE",
            "RISK_PROTECTION_CLOSE",
        }:
            _apply_close_event(aggregates, payload)
            continue

        if event_type == "EXECUTION_REJECTED" and _is_liquidity_rejection(payload):
            symbol = _event_symbol(payload) or "UNSPECIFIED"
            aggregate = _aggregate_for(aggregates, symbol)
            aggregate["liquidity_rejections"] = int(aggregate["liquidity_rejections"]) + 1
            continue

        symbol = _event_symbol(payload)
        if symbol is not None:
            aggregate = _aggregate_for(aggregates, symbol)
            _apply_legacy_observed_metrics(aggregate, payload)

    result: list[PaperExecutionCostDiagnostic] = []
    for symbol, aggregate in sorted(aggregates.items()):
        spread_samples = int(aggregate["spread_samples"])
        top_book_samples = int(aggregate["top_book_samples"])
        result.append(
            PaperExecutionCostDiagnostic(
                symbol=symbol,
                recorded_commissions=float(aggregate["recorded_commissions"]),
                realized_pnl=float(aggregate["realized_pnl"]),
                closed_trades=int(aggregate["closed_trades"]),
                spread_cost=(float(aggregate["spread_cost"]) if spread_samples else None),
                spread_samples=spread_samples,
                top_book_utilization_pct=(
                    float(aggregate["top_book_utilization_sum"]) / top_book_samples
                    if top_book_samples
                    else None
                ),
                top_book_samples=top_book_samples,
                liquidity_rejections=int(aggregate["liquidity_rejections"]),
            )
        )
    return result


def _apply_close_event(
    aggregates: dict[str, dict[str, float | int]],
    payload: dict[str, object],
) -> None:
    """Consume canonical single/pair executions before legacy aggregate fields."""

    pair_executions = payload.get("executions")
    applied_pair_metrics = False
    if isinstance(pair_executions, list):
        for raw_execution in pair_executions:
            execution = _object(raw_execution)
            if execution is None:
                continue
            symbol = execution.get("symbol")
            if not isinstance(symbol, str) or not symbol:
                continue
            _apply_execution_metrics(_aggregate_for(aggregates, symbol), execution)
            applied_pair_metrics = True

    if applied_pair_metrics:
        pair_symbol = _event_symbol(payload)
        if pair_symbol is not None:
            _apply_realized_trade(_aggregate_for(aggregates, pair_symbol), payload)
        return

    symbol = _event_symbol(payload)
    if symbol is None:
        return
    aggregate = _aggregate_for(aggregates, symbol)
    execution = _object(payload.get("execution"))
    if execution is not None:
        _apply_execution_metrics(aggregate, execution)
    else:
        _apply_legacy_exit_metrics(aggregate, payload)
    _apply_realized_trade(aggregate, payload)


def _aggregate_for(
    aggregates: dict[str, dict[str, float | int]], symbol: str
) -> dict[str, float | int]:
    return aggregates.setdefault(
        symbol,
        {
            "recorded_commissions": 0.0,
            "realized_pnl": 0.0,
            "closed_trades": 0,
            "spread_cost": 0.0,
            "spread_samples": 0,
            "top_book_utilization_sum": 0.0,
            "top_book_samples": 0,
            "liquidity_rejections": 0,
        },
    )


def _apply_execution_metrics(
    aggregate: dict[str, float | int], execution: dict[str, object]
) -> None:
    commission = _optional_number(execution.get("commission"))
    if commission is not None:
        aggregate["recorded_commissions"] = float(aggregate["recorded_commissions"]) + commission

    spread_cost = _optional_number(execution.get("midpoint_spread_cost"))
    if spread_cost is not None:
        aggregate["spread_cost"] = float(aggregate["spread_cost"]) + spread_cost
        aggregate["spread_samples"] = int(aggregate["spread_samples"]) + 1

    utilization = _optional_number(execution.get("top_book_utilization"))
    if utilization is not None:
        aggregate["top_book_utilization_sum"] = (
            float(aggregate["top_book_utilization_sum"]) + utilization * 100.0
        )
        aggregate["top_book_samples"] = int(aggregate["top_book_samples"]) + 1


def _apply_realized_trade(aggregate: dict[str, float | int], payload: dict[str, object]) -> None:
    realized_pnl = _optional_number(payload.get("realized_pnl"))
    if realized_pnl is None:
        return
    aggregate["realized_pnl"] = float(aggregate["realized_pnl"]) + realized_pnl
    aggregate["closed_trades"] = int(aggregate["closed_trades"]) + 1


def _apply_legacy_entry_metrics(
    aggregate: dict[str, float | int], payload: dict[str, object]
) -> None:
    aggregate["recorded_commissions"] = float(aggregate["recorded_commissions"]) + _number(
        payload.get("entry_fee", payload.get("entry_fees"))
    )
    _apply_legacy_observed_metrics(aggregate, payload)


def _apply_legacy_exit_metrics(
    aggregate: dict[str, float | int], payload: dict[str, object]
) -> None:
    aggregate["recorded_commissions"] = float(aggregate["recorded_commissions"]) + _number(
        payload.get("exit_fee", payload.get("exit_fees"))
    )
    _apply_legacy_observed_metrics(aggregate, payload)


def _apply_legacy_observed_metrics(
    aggregate: dict[str, float | int], payload: dict[str, object]
) -> None:
    for field in ("entry_spread_cost", "exit_spread_cost"):
        value = _optional_number(payload.get(field))
        if value is not None:
            aggregate["spread_cost"] = float(aggregate["spread_cost"]) + value
            aggregate["spread_samples"] = int(aggregate["spread_samples"]) + 1

    utilization = _optional_number(payload.get("top_book_utilization_pct"))
    if utilization is not None:
        aggregate["top_book_utilization_sum"] = (
            float(aggregate["top_book_utilization_sum"]) + utilization
        )
        aggregate["top_book_samples"] = int(aggregate["top_book_samples"]) + 1


def _object(value: object) -> dict[str, object] | None:
    """Normalize an execution payload to a string-keyed mapping."""
    if not isinstance(value, dict):
        return None
    return {str(key): item for key, item in value.items()}


def _event_symbol(payload: dict[str, object]) -> str | None:
    symbol = payload.get("symbol")
    if isinstance(symbol, str) and symbol:
        return symbol
    symbols = payload.get("symbols")
    if isinstance(symbols, list) and all(isinstance(item, str) and item for item in symbols):
        return "~".join(str(item) for item in symbols)
    first_symbol = payload.get("first_symbol")
    second_symbol = payload.get("second_symbol")
    if isinstance(first_symbol, str) and isinstance(second_symbol, str):
        return f"{first_symbol}~{second_symbol}"
    return None


def _is_liquidity_rejection(payload: dict[str, object]) -> bool:
    reason = payload.get("reason")
    return isinstance(reason, str) and "top_book_liquidity" in reason


def _number(value: object) -> float:
    parsed = _optional_number(value)
    return parsed if parsed is not None else 0.0


def _optional_number(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _load_object(raw: str) -> dict[str, Any]:
    value = json.loads(raw)
    return value if isinstance(value, dict) else {}


def _load_string_map(raw: str) -> dict[str, str]:
    value = json.loads(raw)
    if not isinstance(value, dict):
        return {}
    return {str(key): str(item) for key, item in value.items()}


def _as_datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))
