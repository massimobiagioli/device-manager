"""Add immutable is_virtual classification to devices.

Revision ID: 0012_device_is_virtual
Revises: 0011_mock_test_fixture
Create Date: 2026-12-19

Adds ``devices.is_virtual`` (boolean, not null, default false), backfills
existing simulator devices as virtual, leaves every other registry device
(including MQTT enrolled and fixture devices) as real, and indexes the column.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_device_is_virtual"
down_revision: str | None = "0011_mock_test_fixture"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "devices",
        sa.Column("is_virtual", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_devices_is_virtual", "devices", ["is_virtual"], unique=False)
    devices = sa.table("devices", sa.column("id", sa.Uuid()), sa.column("is_virtual", sa.Boolean()))
    simulator_devices = sa.table("simulator_devices", sa.column("device_id", sa.Uuid()))
    op.get_bind().execute(
        sa.update(devices)
        .where(devices.c.id.in_(sa.select(simulator_devices.c.device_id)))
        .values(is_virtual=True)
    )


def downgrade() -> None:
    op.drop_index("ix_devices_is_virtual", table_name="devices")
    op.drop_column("devices", "is_virtual")
