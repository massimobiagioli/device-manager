"""Add simulator_playbooks table for stored Playbook snapshots (HTML/PDF/manifest).

Revision ID: 0009_simulator_playbooks
Revises: 0008_simulator_devices
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_simulator_playbooks"
down_revision: str | None = "0008_simulator_devices"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "simulator_playbooks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_key", sa.String(length=128), nullable=False),
        sa.Column("simulator_device_id", sa.Uuid(), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("project_name", sa.String(length=128), nullable=False),
        sa.Column("hardware", sa.String(length=64), nullable=False),
        sa.Column("firmware_version", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False, server_default="python"),
        sa.Column("robotfile_hash", sa.String(length=64), nullable=True),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("html_text", sa.Text(), nullable=False),
        sa.Column("html_checksum", sa.String(length=64), nullable=False),
        sa.Column("pdf_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("pdf_checksum", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("storage_path", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["simulator_device_id"],
            ["simulator_devices.id"],
            name="fk_simulator_playbooks_simulator_device_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_key", "revision", name="uq_simulator_playbooks_project_revision"
        ),
    )
    op.create_index(
        "ix_simulator_playbooks_project_key", "simulator_playbooks", ["project_key"], unique=False
    )
    op.create_index(
        "ix_simulator_playbooks_project_created",
        "simulator_playbooks",
        ["project_key", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_simulator_playbooks_project_created", table_name="simulator_playbooks")
    op.drop_index("ix_simulator_playbooks_project_key", table_name="simulator_playbooks")
    op.drop_table("simulator_playbooks")
