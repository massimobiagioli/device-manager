"""M3 operations: command retry link, rejected count and retention indexes.

Revision ID: 0003_m3_ops
Revises: 0002_m2_commands
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_m3_ops"
down_revision: str | None = "0002_m2_commands"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("commands") as batch_op:
        batch_op.add_column(
            sa.Column("dispatch_attempts", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(sa.Column("retry_of_id", sa.Uuid(), nullable=True))
        batch_op.create_index("ix_commands_issued_at", ["issued_at"])
        batch_op.create_index("ix_commands_retry_of", ["retry_of_id"])
        batch_op.create_foreign_key(
            "fk_commands_retry_of_id",
            "commands",
            ["retry_of_id"],
            ["id"],
            ondelete="SET NULL",
        )
    with op.batch_alter_table("fleet_samples_minute") as batch_op:
        batch_op.add_column(
            sa.Column("rejected_count", sa.Integer(), nullable=False, server_default="0")
        )
    op.create_index("ix_messages_received_at", "messages", ["received_at"])


def downgrade() -> None:
    op.drop_index("ix_messages_received_at", table_name="messages")
    with op.batch_alter_table("fleet_samples_minute") as batch_op:
        batch_op.drop_column("rejected_count")
    with op.batch_alter_table("commands") as batch_op:
        batch_op.drop_constraint("fk_commands_retry_of_id", type_="foreignkey")
        batch_op.drop_index("ix_commands_retry_of")
        batch_op.drop_index("ix_commands_issued_at")
        batch_op.drop_column("retry_of_id")
        batch_op.drop_column("dispatch_attempts")
