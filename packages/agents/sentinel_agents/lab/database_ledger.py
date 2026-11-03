from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any, cast

from sqlalchemy import Column, Integer, MetaData, String, Table, Text, create_engine, select, text
from sqlalchemy.engine import Engine

from .ledger import LedgerRecord, SQLiteLedger
from .models import PaperAccount, Position, Side
from .reentry_cooldown import deserialize_v35_cooldowns, serialize_v35_cooldowns

_METADATA = MetaData()
_LEDGER_EVENTS = Table(
    "paper_ledger_events",
    _METADATA,
    Column("sequence", Integer, primary_key=True, autoincrement=True),
    Column("timestamp", String(64), nullable=False),
    Column("version", String(32), nullable=False),
    Column("event_type", String(64), nullable=False),
    Column("payload_json", Text, nullable=False),
    Column("previous_hash", String(64), nullable=False),
    Column("record_hash", String(64), nullable=False, unique=True),
)
_ACCOUNT_STATE = Table(
    "paper_account_state",
    _METADATA,
    Column("version", String(32), primary_key=True),
    Column("updated_at", String(64), nullable=False),
    Column("state_json", Text, nullable=False),
    Column("state_hash", String(64), nullable=False),
)


class DatabaseLedger(SQLiteLedger):
    """SQLiteLedger-compatible persistence backed by the application database.

    Production uses PostgreSQL. SQLite URLs are supported only for deterministic tests.
    Schema creation is delegated to Alembic in production.
    """

    def __init__(self, database_url: str, *, create_schema: bool = False) -> None:
        self.engine: Engine = create_engine(database_url, pool_pre_ping=True)
        if create_schema:
            _METADATA.create_all(self.engine)

    def append(
        self,
        *,
        timestamp: datetime,
        version: str,
        event_type: str,
        payload: Mapping[str, Any],
    ) -> LedgerRecord:
        payload_json = _canonical_payload(payload)
        timestamp_text = timestamp.isoformat()
        with self.engine.begin() as connection:
            if self.engine.dialect.name == "postgresql":
                connection.execute(text("SELECT pg_advisory_xact_lock(842150451)"))
            previous = connection.execute(
                select(_LEDGER_EVENTS.c.record_hash)
                .order_by(_LEDGER_EVENTS.c.sequence.desc())
                .limit(1)
            ).scalar_one_or_none()
            previous_hash = "GENESIS" if previous is None else str(previous)
            digest = _record_hash(
                timestamp=timestamp_text,
                version=version,
                event_type=event_type,
                payload_json=payload_json,
                previous_hash=previous_hash,
            )
            result = connection.execute(
                _LEDGER_EVENTS.insert().values(
                    timestamp=timestamp_text,
                    version=version,
                    event_type=event_type,
                    payload_json=payload_json,
                    previous_hash=previous_hash,
                    record_hash=digest,
                )
            )
            primary_key = cast(Sequence[object] | None, result.inserted_primary_key)
            if not primary_key:
                raise RuntimeError("ledger insert did not return a sequence")
            sequence_value = primary_key[0]
            if not isinstance(sequence_value, int):
                raise RuntimeError("ledger insert returned a non-integer sequence")
            sequence = sequence_value
        return LedgerRecord(
            sequence=sequence,
            timestamp=timestamp_text,
            version=version,
            event_type=event_type,
            payload_json=payload_json,
            previous_hash=previous_hash,
            record_hash=digest,
        )

    def verify_chain(self) -> bool:
        previous_hash = "GENESIS"
        with self.engine.connect() as connection:
            rows = connection.execute(
                select(_LEDGER_EVENTS).order_by(_LEDGER_EVENTS.c.sequence.asc())
            ).mappings()
            for row in rows:
                if str(row["previous_hash"]) != previous_hash:
                    return False
                expected = _record_hash(
                    timestamp=str(row["timestamp"]),
                    version=str(row["version"]),
                    event_type=str(row["event_type"]),
                    payload_json=str(row["payload_json"]),
                    previous_hash=previous_hash,
                )
                if expected != str(row["record_hash"]):
                    return False
                previous_hash = expected
        return True

    def save_account(self, account: PaperAccount, updated_at: datetime) -> str:
        state_json, state_hash = _serialize_account(account)
        with self.engine.begin() as connection:
            exists = connection.execute(
                select(_ACCOUNT_STATE.c.version).where(_ACCOUNT_STATE.c.version == account.version)
            ).scalar_one_or_none()
            values = {
                "updated_at": updated_at.isoformat(),
                "state_json": state_json,
                "state_hash": state_hash,
            }
            if exists is None:
                connection.execute(
                    _ACCOUNT_STATE.insert().values(version=account.version, **values)
                )
            else:
                connection.execute(
                    _ACCOUNT_STATE.update()
                    .where(_ACCOUNT_STATE.c.version == account.version)
                    .values(**values)
                )
        return state_hash

    def load_account(self, version: str) -> PaperAccount | None:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(_ACCOUNT_STATE.c.state_json, _ACCOUNT_STATE.c.state_hash).where(
                        _ACCOUNT_STATE.c.version == version
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return _deserialize_account(str(row["state_json"]), str(row["state_hash"]))

    def latest_record(self) -> LedgerRecord | None:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(_LEDGER_EVENTS).order_by(_LEDGER_EVENTS.c.sequence.desc()).limit(1)
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return LedgerRecord(
            sequence=int(row["sequence"]),
            timestamp=str(row["timestamp"]),
            version=str(row["version"]),
            event_type=str(row["event_type"]),
            payload_json=str(row["payload_json"]),
            previous_hash=str(row["previous_hash"]),
            record_hash=str(row["record_hash"]),
        )

    def close(self) -> None:
        self.engine.dispose()


def _canonical_payload(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _record_hash(
    *, timestamp: str, version: str, event_type: str, payload_json: str, previous_hash: str
) -> str:
    raw = "|".join([timestamp, version, event_type, payload_json, previous_hash])
    return hashlib.sha256(raw.encode()).hexdigest()


def _serialize_account(account: PaperAccount) -> tuple[str, str]:
    positions: dict[str, dict[str, Any]] = {}
    for symbol, position in sorted(account.positions.items()):
        data = asdict(position)
        data["side"] = position.side.value
        data["opened_at"] = position.opened_at.isoformat()
        positions[symbol] = data
    state = {
        "version": account.version,
        "starting_equity": account.starting_equity,
        "cash": account.cash,
        "realized_pnl": account.realized_pnl,
        "fees": account.fees,
        "peak_equity": account.peak_equity,
        "risk_day": account.risk_day,
        "day_start_equity": account.day_start_equity,
        "risk_week": account.risk_week,
        "week_start_equity": account.week_start_equity,
        "protection_state": account.protection_state,
        "positions": positions,
    }
    if account.version == "v3.5":
        state["reentry_cooldown_until"] = serialize_v35_cooldowns(account)
    state_json = _canonical_payload(state)
    return state_json, hashlib.sha256(state_json.encode()).hexdigest()


def _deserialize_account(state_json: str, state_hash: str) -> PaperAccount:
    if hashlib.sha256(state_json.encode()).hexdigest() != state_hash:
        raise RuntimeError("account state hash mismatch")
    data = json.loads(state_json)
    if not isinstance(data, dict):
        raise RuntimeError("invalid account state payload")
    account = PaperAccount(
        version=str(data["version"]),
        starting_equity=float(data["starting_equity"]),
        cash=float(data["cash"]),
        realized_pnl=float(data["realized_pnl"]),
        fees=float(data["fees"]),
        peak_equity=float(data["peak_equity"]),
        risk_day=str(data["risk_day"]) if data.get("risk_day") is not None else None,
        day_start_equity=(
            float(data["day_start_equity"]) if data.get("day_start_equity") is not None else None
        ),
        risk_week=str(data["risk_week"]) if data.get("risk_week") is not None else None,
        week_start_equity=(
            float(data["week_start_equity"]) if data.get("week_start_equity") is not None else None
        ),
        protection_state=(
            str(data["protection_state"]) if data.get("protection_state") is not None else None
        ),
    )
    if account.version == "v3.5":
        account.reentry_cooldown_until = deserialize_v35_cooldowns(
            data.get("reentry_cooldown_until", {})
        )
    raw_positions = data.get("positions", {})
    if not isinstance(raw_positions, dict):
        raise RuntimeError("invalid account positions payload")
    for symbol, raw_position in raw_positions.items():
        if not isinstance(raw_position, dict):
            raise RuntimeError("invalid position payload")
        stop_price = float(raw_position["stop_price"])
        initial_stop = raw_position.get("initial_stop_price")
        initial_risk = raw_position.get("initial_risk_at_stop")
        account.positions[str(symbol)] = Position(
            symbol=str(raw_position["symbol"]),
            side=Side(str(raw_position["side"])),
            quantity=float(raw_position["quantity"]),
            entry_price=float(raw_position["entry_price"]),
            stop_price=stop_price,
            notional=float(raw_position["notional"]),
            opened_at=datetime.fromisoformat(str(raw_position["opened_at"])),
            entry_fee=float(raw_position["entry_fee"]),
            pair_id=(
                str(raw_position["pair_id"]) if raw_position.get("pair_id") is not None else None
            ),
            initial_stop_price=(float(initial_stop) if initial_stop is not None else stop_price),
            initial_risk_at_stop=(float(initial_risk) if initial_risk is not None else None),
            entry_reason=(
                str(raw_position["entry_reason"])
                if raw_position.get("entry_reason") is not None
                else None
            ),
            entry_regime=(
                str(raw_position["entry_regime"])
                if raw_position.get("entry_regime") is not None
                else None
            ),
        )
    return account
