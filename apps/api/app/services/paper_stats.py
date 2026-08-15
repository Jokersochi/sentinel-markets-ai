"""Read-only paper runtime statistics."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.paper import PaperRunStatus, PaperStatusResponse, PaperStrategyStatus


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

        strategies = [
            _build_strategy_status(
                version=str(row["version"]),
                updated_at=datetime.fromisoformat(str(row["updated_at"])),
                state=_load_object(str(row["state_json"])),
                latest_prices=latest_prices,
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
        return PaperStatusResponse(latest_run=latest_run, strategies=strategies)


def _build_strategy_status(
    *,
    version: str,
    updated_at: datetime,
    state: dict[str, Any],
    latest_prices: dict[str, tuple[float, float]],
) -> PaperStrategyStatus:
    cash = float(state.get("cash", 0.0))
    starting_equity = float(state.get("starting_equity", 1000.0))
    peak_equity = float(state.get("peak_equity", starting_equity))
    equity = cash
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
            continue
        bid, ask = latest
        exit_price = bid if side == "long" else ask
        direction = 1.0 if side == "long" else -1.0
        equity += notional + direction * quantity * (exit_price - entry_price)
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
    )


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
