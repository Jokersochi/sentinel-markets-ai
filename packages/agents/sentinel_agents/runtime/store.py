from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    select,
)
from sqlalchemy.engine import Engine

from sentinel_agents.lab import AssetClass

from .models import MarketObservation, RuntimeRunSummary

_METADATA = MetaData()
_MARKET_SNAPSHOTS = Table(
    "paper_market_snapshots",
    _METADATA,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("captured_at", DateTime(timezone=True), nullable=False),
    Column("symbol", String(32), nullable=False),
    Column("asset_class", String(16), nullable=False),
    Column("bid", Float, nullable=False),
    Column("ask", Float, nullable=False),
    Column("source", String(32), nullable=False),
    Column("change_percent_24h", Float, nullable=False),
    Column("market_open", Boolean, nullable=False),
    Column("synthetic_spread_bps", Float, nullable=False),
)
_RUNTIME_RUNS = Table(
    "paper_runtime_runs",
    _METADATA,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True), nullable=False),
    Column("status", String(24), nullable=False),
    Column("universe_size", Integer, nullable=False),
    Column("tradable_quotes", Integer, nullable=False),
    Column("decisions_json", Text, nullable=False),
    Column("errors_json", Text, nullable=False),
)


class RuntimeStore(Protocol):
    def save_observations(self, observations: Sequence[MarketObservation]) -> None: ...

    def load_history(self, symbol: str, *, limit: int = 72) -> list[MarketObservation]: ...

    def record_run(self, summary: RuntimeRunSummary) -> None: ...


class InMemoryRuntimeStore:
    def __init__(self) -> None:
        self.observations: list[MarketObservation] = []
        self.runs: list[RuntimeRunSummary] = []

    def save_observations(self, observations: Sequence[MarketObservation]) -> None:
        self.observations.extend(observations)

    def load_history(self, symbol: str, *, limit: int = 72) -> list[MarketObservation]:
        matching = sorted(
            (item for item in self.observations if item.symbol == symbol),
            key=lambda item: item.captured_at,
        )
        return matching[-limit:]

    def record_run(self, summary: RuntimeRunSummary) -> None:
        self.runs.append(summary)


class DatabaseRuntimeStore:
    """Snapshot/run persistence. Production uses PostgreSQL via DATABASE_URL."""

    def __init__(self, database_url: str, *, create_schema: bool = False) -> None:
        self.engine: Engine = create_engine(database_url, pool_pre_ping=True)
        if create_schema:
            _METADATA.create_all(self.engine)

    def save_observations(self, observations: Sequence[MarketObservation]) -> None:
        if not observations:
            return
        values = [
            {
                "captured_at": item.captured_at,
                "symbol": item.symbol,
                "asset_class": item.asset_class.value,
                "bid": item.bid,
                "ask": item.ask,
                "source": item.source,
                "change_percent_24h": item.change_percent_24h,
                "market_open": item.market_open,
                "synthetic_spread_bps": item.synthetic_spread_bps,
            }
            for item in observations
        ]
        with self.engine.begin() as connection:
            connection.execute(_MARKET_SNAPSHOTS.insert(), values)

    def load_history(self, symbol: str, *, limit: int = 72) -> list[MarketObservation]:
        with self.engine.connect() as connection:
            rows = list(
                connection.execute(
                    select(_MARKET_SNAPSHOTS)
                    .where(_MARKET_SNAPSHOTS.c.symbol == symbol)
                    .order_by(_MARKET_SNAPSHOTS.c.captured_at.desc())
                    .limit(limit)
                ).mappings()
            )
        rows.reverse()
        return [
            MarketObservation(
                captured_at=_as_datetime(row["captured_at"]),
                symbol=str(row["symbol"]),
                asset_class=AssetClass(str(row["asset_class"])),
                bid=float(row["bid"]),
                ask=float(row["ask"]),
                source=str(row["source"]),
                change_percent_24h=float(row["change_percent_24h"]),
                market_open=bool(row["market_open"]),
                synthetic_spread_bps=float(row["synthetic_spread_bps"]),
            )
            for row in rows
        ]

    def record_run(self, summary: RuntimeRunSummary) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                _RUNTIME_RUNS.insert().values(
                    started_at=summary.started_at,
                    finished_at=summary.finished_at,
                    status=summary.status,
                    universe_size=summary.universe_size,
                    tradable_quotes=summary.tradable_quotes,
                    decisions_json=json.dumps(summary.decisions, sort_keys=True),
                    errors_json=json.dumps(summary.errors, sort_keys=True),
                )
            )

    def close(self) -> None:
        self.engine.dispose()


def _as_datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))
