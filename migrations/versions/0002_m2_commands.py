"""M2 command late-result fields and timeout sweep index.

Revision ID: 0002_m2_commands
Revises: 0001_initial
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_m2_commands"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("commands") as batch_op:
        batch_op.add_column(sa.Column("late_result", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("late_result_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index("ix_commands_status_expires", ["status", "expires_at"])
    with op.batch_alter_table("device_state") as batch_op:
        batch_op.add_column(
            sa.Column("contact_required_from", sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("device_state") as batch_op:
        batch_op.drop_column("contact_required_from")
    with op.batch_alter_table("commands") as batch_op:
        batch_op.drop_index("ix_commands_status_expires")
        batch_op.drop_column("late_result_at")
        batch_op.drop_column("late_result")
