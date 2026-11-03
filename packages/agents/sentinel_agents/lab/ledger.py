from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import PaperAccount, Position, Side
from .reentry_cooldown import deserialize_v35_cooldowns, serialize_v35_cooldowns


@dataclass(frozen=True, slots=True)
class LedgerRecord:
    sequence: int
    timestamp: str
    version: str
    event_type: str
    payload_json: str
    previous_hash: str
    record_hash: str


class SQLiteLedger:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS ledger_events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    version TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    record_hash TEXT NOT NULL UNIQUE
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS account_state (
                    version TEXT PRIMARY KEY,
                    updated_at TEXT NOT NULL,
                    state_json TEXT NOT NULL,
                    state_hash TEXT NOT NULL
                )
                """
            )

    def append(
        self,
        *,
        timestamp: datetime,
        version: str,
        event_type: str,
        payload: Mapping[str, Any],
    ) -> LedgerRecord:
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        with self._connect() as connection:
            row = connection.execute(
                "SELECT record_hash FROM ledger_events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            previous_hash = "GENESIS" if row is None else str(row["record_hash"])
            raw = "|".join(
                [timestamp.isoformat(), version, event_type, payload_json, previous_hash]
            )
            record_hash = hashlib.sha256(raw.encode()).hexdigest()
            cursor = connection.execute(
                """
                INSERT INTO ledger_events(
                    timestamp, version, event_type, payload_json, previous_hash, record_hash
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp.isoformat(),
                    version,
                    event_type,
                    payload_json,
                    previous_hash,
                    record_hash,
                ),
            )
            lastrowid = cursor.lastrowid
            if lastrowid is None:
                raise RuntimeError("ledger insert did not return a sequence")
            sequence = int(lastrowid)
        return LedgerRecord(
            sequence=sequence,
            timestamp=timestamp.isoformat(),
            version=version,
            event_type=event_type,
            payload_json=payload_json,
            previous_hash=previous_hash,
            record_hash=record_hash,
        )

    def verify_chain(self) -> bool:
        previous_hash = "GENESIS"
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM ledger_events ORDER BY sequence ASC"
            ).fetchall()
        for row in rows:
            if str(row["previous_hash"]) != previous_hash:
                return False
            raw = "|".join(
                [
                    str(row["timestamp"]),
                    str(row["version"]),
                    str(row["event_type"]),
                    str(row["payload_json"]),
                    previous_hash,
                ]
            )
            expected = hashlib.sha256(raw.encode()).hexdigest()
            if expected != str(row["record_hash"]):
                return False
            previous_hash = expected
        return True

    def save_account(self, account: PaperAccount, updated_at: datetime) -> str:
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
            "positions": {
                symbol: self._position_to_json(position)
                for symbol, position in sorted(account.positions.items())
            },
        }
        if account.version == "v3.5":
            state["reentry_cooldown_until"] = serialize_v35_cooldowns(account)
        state_json = json.dumps(state, sort_keys=True, separators=(",", ":"))
        state_hash = hashlib.sha256(state_json.encode()).hexdigest()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO account_state(version, updated_at, state_json, state_hash)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(version) DO UPDATE SET
                    updated_at=excluded.updated_at,
                    state_json=excluded.state_json,
                    state_hash=excluded.state_hash
                """,
                (account.version, updated_at.isoformat(), state_json, state_hash),
            )
        return state_hash

    def load_account(self, version: str) -> PaperAccount | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT state_json, state_hash FROM account_state WHERE version = ?", (version,)
            ).fetchone()
        if row is None:
            return None
        state_json = str(row["state_json"])
        expected_hash = hashlib.sha256(state_json.encode()).hexdigest()
        if expected_hash != str(row["state_hash"]):
            raise RuntimeError("account state hash mismatch")
        data = json.loads(state_json)
        account = PaperAccount(
            version=str(data["version"]),
            starting_equity=float(data["starting_equity"]),
            cash=float(data["cash"]),
            realized_pnl=float(data["realized_pnl"]),
            fees=float(data["fees"]),
            peak_equity=float(data["peak_equity"]),
            risk_day=str(data["risk_day"]) if data.get("risk_day") is not None else None,
            day_start_equity=(
                float(data["day_start_equity"])
                if data.get("day_start_equity") is not None
                else None
            ),
            risk_week=str(data["risk_week"]) if data.get("risk_week") is not None else None,
            week_start_equity=(
                float(data["week_start_equity"])
                if data.get("week_start_equity") is not None
                else None
            ),
            protection_state=(
                str(data["protection_state"]) if data.get("protection_state") is not None else None
            ),
        )
        if account.version == "v3.5":
            account.reentry_cooldown_until = deserialize_v35_cooldowns(
                data.get("reentry_cooldown_until", {})
            )
        positions = data.get("positions", {})
        if not isinstance(positions, dict):
            raise RuntimeError("invalid account positions payload")
        for symbol, position_data in positions.items():
            if not isinstance(position_data, dict):
                raise RuntimeError("invalid position payload")
            account.positions[str(symbol)] = self._position_from_json(position_data)
        return account

    def latest_record(self) -> LedgerRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM ledger_events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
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

    @staticmethod
    def _position_to_json(position: Position) -> dict[str, Any]:
        data = asdict(position)
        data["side"] = position.side.value
        data["opened_at"] = position.opened_at.isoformat()
        return data

    @staticmethod
    def _position_from_json(data: Mapping[str, Any]) -> Position:
        stop_price = float(data["stop_price"])
        initial_stop = data.get("initial_stop_price")
        initial_risk = data.get("initial_risk_at_stop")
        return Position(
            symbol=str(data["symbol"]),
            side=Side(str(data["side"])),
            quantity=float(data["quantity"]),
            entry_price=float(data["entry_price"]),
            stop_price=stop_price,
            notional=float(data["notional"]),
            opened_at=datetime.fromisoformat(str(data["opened_at"])),
            entry_fee=float(data["entry_fee"]),
            pair_id=str(data["pair_id"]) if data.get("pair_id") is not None else None,
            initial_stop_price=(float(initial_stop) if initial_stop is not None else stop_price),
            initial_risk_at_stop=(float(initial_risk) if initial_risk is not None else None),
            entry_reason=(
                str(data["entry_reason"]) if data.get("entry_reason") is not None else None
            ),
            entry_regime=(
                str(data["entry_regime"]) if data.get("entry_regime") is not None else None
            ),
        )
