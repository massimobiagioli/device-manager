"""Hardware and firmware catalogs with device compatibility state.

Revision ID: 0004_hardware_firmware
Revises: 0003_m3_ops
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_hardware_firmware"
down_revision: str | None = "0003_m3_ops"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "hardware",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=512), nullable=False, server_default=""),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_hardware_code"),
    )
    op.create_index("ix_hardware_code", "hardware", ["code"], unique=True)
    op.create_table(
        "firmware",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("hardware_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=512), nullable=False, server_default=""),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["hardware_id"], ["hardware.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("hardware_id", "version", name="uq_firmware_hardware_version"),
    )
    op.create_index("ix_firmware_hardware_id", "firmware", ["hardware_id"])
    with op.batch_alter_table("devices") as batch_op:
        batch_op.add_column(
            sa.Column(
                "compatibility_disabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("devices") as batch_op:
        batch_op.drop_column("compatibility_disabled")
    op.drop_index("ix_firmware_hardware_id", table_name="firmware")
    op.drop_table("firmware")
    op.drop_index("ix_hardware_code", table_name="hardware")
    op.drop_table("hardware")
