"""server-authoritative watchlist

Revision ID: 003
Revises: 002
Create Date: 2026-08-17 06:47:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "003"
down_revision: str | None = "002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "watchlist_items",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("owner_subject", sa.String(255), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("asset_type", sa.String(32), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_subject", "symbol", name="uq_watchlist_owner_symbol"),
    )
    op.create_index(
        "ix_watchlist_items_owner_subject",
        "watchlist_items",
        ["owner_subject"],
    )


def downgrade() -> None:
    op.drop_index("ix_watchlist_items_owner_subject", table_name="watchlist_items")
    op.drop_table("watchlist_items")
