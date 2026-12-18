"""Add firmware mnemonic code and trim seeded catalog to two hardware/firmware rows.

Revision ID: 0010_firmware_code_fixtures
Revises: 0009_simulator_playbooks
Create Date: 2026-12-18

Owner directive: keep only two hardware fixtures (ESP8266 and Raspberry Pi
Pico), one firmware 1.0.0 per hardware, and add an immutable 6-character
alphanumeric mnemonic ``code`` to the firmware table. The ESP8266 is the real
Espressif ESP8266EX part (the owner's "ESP8286" spelling is an accepted typo).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0010_firmware_code_fixtures"
down_revision: str | None = "0009_simulator_playbooks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

HARDWARE_FIXTURE_CODES = ("ESP8266", "RPI_PICO")
FIRMWARE_FIXTURE_CODES = {
    "ESP8266": "ESP826",
    "RPI_PICO": "RPICO1",
}

ESP8266_HARDWARE_ID = uuid.UUID("11111111-1111-4111-8111-111111111101")
RPI_PICO_HARDWARE_ID = uuid.UUID("11111111-1111-4111-8111-111111111102")
ESP32_C3_HARDWARE_ID = uuid.UUID("11111111-1111-4111-8111-111111111103")

REMOVED_FIRMWARE_FIXTURES = (
    (
        uuid.UUID("22222222-2222-4222-8222-222222222202"),
        ESP8266_HARDWARE_ID,
        "1.1.0",
        "ESP8266 firmware 1.1.0 (Arduino Core release 2023-03-20)",
    ),
    (
        uuid.UUID("22222222-2222-4222-8222-222222222204"),
        RPI_PICO_HARDWARE_ID,
        "1.1.0",
        "Raspberry Pi Pico firmware 1.1.0 (Pico SDK release 2026-09-04)",
    ),
    (
        uuid.UUID("22222222-2222-4222-8222-222222222205"),
        ESP32_C3_HARDWARE_ID,
        "1.0.0",
        "ESP32-C3 firmware 1.0.0 (ESP-IDF release 2025-09-01)",
    ),
    (
        uuid.UUID("22222222-2222-4222-8222-222222222206"),
        ESP32_C3_HARDWARE_ID,
        "1.1.0",
        "ESP32-C3 firmware 1.1.0 (ESP-IDF release 2026-11-16)",
    ),
)

hardware_table = sa.table(
    "hardware",
    sa.column("id", sa.Uuid()),
    sa.column("code", sa.String()),
    sa.column("description", sa.String()),
    sa.column("active", sa.Boolean()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)

firmware_table = sa.table(
    "firmware",
    sa.column("id", sa.Uuid()),
    sa.column("hardware_id", sa.Uuid()),
    sa.column("code", sa.String()),
    sa.column("version", sa.String()),
    sa.column("description", sa.String()),
    sa.column("active", sa.Boolean()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    with op.batch_alter_table("firmware") as batch_op:
        batch_op.add_column(sa.Column("code", sa.String(length=6), nullable=True))

    bind = op.get_bind()
    now = datetime.now(UTC)
    kept_ids = select_hardware_ids(bind)
    if kept_ids:
        bind.execute(
            sa.delete(firmware_table).where(
                sa.or_(
                    firmware_table.c.hardware_id.not_in(kept_ids),
                    firmware_table.c.version != "1.0.0",
                )
            )
        )
    else:
        bind.execute(sa.delete(firmware_table))
    bind.execute(
        sa.delete(hardware_table).where(hardware_table.c.code.not_in(HARDWARE_FIXTURE_CODES))
    )

    for hardware_code, firmware_code in FIRMWARE_FIXTURE_CODES.items():
        hardware_id = bind.execute(
            sa.select(hardware_table.c.id).where(hardware_table.c.code == hardware_code)
        ).scalar_one_or_none()
        if hardware_id is None:
            continue
        bind.execute(
            sa.update(firmware_table)
            .where(
                firmware_table.c.hardware_id == hardware_id,
                firmware_table.c.version == "1.0.0",
            )
            .values(code=firmware_code, updated_at=now)
        )

    with op.batch_alter_table("firmware") as batch_op:
        batch_op.alter_column("code", existing_type=sa.String(length=6), nullable=False)
        batch_op.create_unique_constraint("uq_firmware_code", ["code"])
    op.create_index("ix_firmware_code", "firmware", ["code"], unique=True)


def select_hardware_ids(bind) -> list[uuid.UUID]:
    rows = bind.execute(
        sa.select(hardware_table.c.id).where(hardware_table.c.code.in_(HARDWARE_FIXTURE_CODES))
    ).all()
    return [row[0] for row in rows]


def downgrade() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC)
    op.drop_index("ix_firmware_code", table_name="firmware")
    with op.batch_alter_table("firmware") as batch_op:
        batch_op.drop_constraint("uq_firmware_code", type_="unique")
        batch_op.drop_column("code")

    existing_hardware = bind.execute(
        sa.select(hardware_table.c.id).where(hardware_table.c.id == ESP32_C3_HARDWARE_ID)
    ).scalar_one_or_none()
    if existing_hardware is None:
        op.bulk_insert(
            hardware_table,
            [
                {
                    "id": ESP32_C3_HARDWARE_ID,
                    "code": "ESP32_C3",
                    "description": (
                        "Espressif ESP32-C3 RISC-V Wi-Fi 4 + Bluetooth 5 (LE) SoC "
                        "(current Espressif Wi-Fi MCU family)"
                    ),
                    "active": True,
                    "created_at": now,
                    "updated_at": now,
                }
            ],
        )
    for row_id, hardware_id, version, description in REMOVED_FIRMWARE_FIXTURES:
        if (
            bind.execute(
                sa.select(firmware_table.c.id).where(firmware_table.c.id == row_id)
            ).scalar_one_or_none()
            is not None
        ):
            continue
        if (
            bind.execute(
                sa.select(firmware_table.c.id).where(
                    firmware_table.c.hardware_id == hardware_id,
                    firmware_table.c.version == version,
                )
            ).scalar_one_or_none()
            is not None
        ):
            continue
        op.bulk_insert(
            firmware_table,
            [
                {
                    "id": row_id,
                    "hardware_id": hardware_id,
                    "version": version,
                    "description": description,
                    "active": True,
                    "created_at": now,
                    "updated_at": now,
                }
            ],
        )
