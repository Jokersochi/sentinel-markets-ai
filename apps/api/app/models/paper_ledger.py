"""Exact SQLAlchemy table mapping for canonical paper-ledger events."""

from sqlalchemy import Column, Integer, String, Table, Text

from app.db.base import Base

paper_ledger_events = Table(
    "paper_ledger_events",
    Base.metadata,
    Column("sequence", Integer, primary_key=True, autoincrement=True),
    Column("timestamp", String(64), nullable=False),
    Column("version", String(32), nullable=False),
    Column("event_type", String(64), nullable=False),
    Column("payload_json", Text, nullable=False),
    Column("previous_hash", String(64), nullable=False),
    Column("record_hash", String(64), nullable=False, unique=True),
)
