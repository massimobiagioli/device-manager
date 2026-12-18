"""Add simulator_devices table for promoted circuit simulator devices.

Revision ID: 0008_simulator_devices
Revises: 0007_firmware_versions_1_0_0
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_simulator_devices"
down_revision: str | None = "0007_firmware_versions_1_0_0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "simulator_devices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("hardware", sa.String(length=64), nullable=False),
        sa.Column("firmware_version", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False, server_default="cpp"),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("circuit", sa.JSON(), nullable=False),
        sa.Column("compiled_checksum", sa.String(length=64), nullable=True),
        sa.Column("compiled_size_bytes", sa.Integer(), nullable=True),
        sa.Column("flashed_checksum", sa.String(length=64), nullable=True),
        sa.Column("flashed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name="fk_simulator_devices_device_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", name="uq_simulator_devices_device_id"),
    )
    op.create_index(
        "ix_simulator_devices_device_id", "simulator_devices", ["device_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_simulator_devices_device_id", table_name="simulator_devices")
    op.drop_table("simulator_devices")
