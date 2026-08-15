"""paper runtime persistence

Revision ID: 002
Revises: 001
Create Date: 2026-08-15 07:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "002"
down_revision: str | None = "001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "paper_ledger_events",
        sa.Column("sequence", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("timestamp", sa.String(64), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("previous_hash", sa.String(64), nullable=False),
        sa.Column("record_hash", sa.String(64), nullable=False, unique=True),
    )
    op.create_index(
        "ix_paper_ledger_version_sequence",
        "paper_ledger_events",
        ["version", "sequence"],
    )
    op.create_table(
        "paper_account_state",
        sa.Column("version", sa.String(32), primary_key=True),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.Column("state_json", sa.Text(), nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False),
    )
    op.create_table(
        "paper_market_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("asset_class", sa.String(16), nullable=False),
        sa.Column("bid", sa.Float(), nullable=False),
        sa.Column("ask", sa.Float(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("change_percent_24h", sa.Float(), nullable=False),
        sa.Column("market_open", sa.Boolean(), nullable=False),
        sa.Column("synthetic_spread_bps", sa.Float(), nullable=False),
    )
    op.create_index(
        "ix_paper_snapshot_symbol_time",
        "paper_market_snapshots",
        ["symbol", "captured_at"],
    )
    op.create_table(
        "paper_runtime_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("universe_size", sa.Integer(), nullable=False),
        sa.Column("tradable_quotes", sa.Integer(), nullable=False),
        sa.Column("decisions_json", sa.Text(), nullable=False),
        sa.Column("errors_json", sa.Text(), nullable=False),
    )
    op.create_index("ix_paper_runtime_started_at", "paper_runtime_runs", ["started_at"])


def downgrade() -> None:
    op.drop_index("ix_paper_runtime_started_at", table_name="paper_runtime_runs")
    op.drop_table("paper_runtime_runs")
    op.drop_index("ix_paper_snapshot_symbol_time", table_name="paper_market_snapshots")
    op.drop_table("paper_market_snapshots")
    op.drop_table("paper_account_state")
    op.drop_index("ix_paper_ledger_version_sequence", table_name="paper_ledger_events")
    op.drop_table("paper_ledger_events")
