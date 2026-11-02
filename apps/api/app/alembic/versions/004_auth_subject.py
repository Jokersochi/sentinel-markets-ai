"""bind users to external authenticated subjects

Revision ID: 004
Revises: 003
Create Date: 2026-08-17 07:08:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "004"
down_revision: str | None = "003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        # SQLite cannot ALTER TABLE to add a unique constraint; batch mode
        # recreates the table while retaining the existing user rows.
        with op.batch_alter_table("users") as batch:
            batch.add_column(sa.Column("auth_subject", sa.String(255), nullable=True))
            batch.create_unique_constraint("uq_users_auth_subject", ["auth_subject"])
    else:
        op.add_column("users", sa.Column("auth_subject", sa.String(255), nullable=True))
        op.create_unique_constraint("uq_users_auth_subject", "users", ["auth_subject"])


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("users") as batch:
            batch.drop_constraint("uq_users_auth_subject", type_="unique")
            batch.drop_column("auth_subject")
    else:
        op.drop_constraint("uq_users_auth_subject", "users", type_="unique")
        op.drop_column("users", "auth_subject")
