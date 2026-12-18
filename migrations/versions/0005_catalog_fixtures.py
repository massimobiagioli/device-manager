"""Seed reliable hardware and firmware catalog fixtures.

Revision ID: 0005_catalog_fixtures
Revises: 0004_hardware_firmware
Create Date: 2026-12-18

Fixture facts verified on official sources (2026-12-18):
- Espressif ESP8266EX Wi-Fi SoC released in 2014; Espressif product page
  https://www.espressif.com/en/products/socs/esp8266
- ESP8266 Arduino Core 2.3.0 published 2016-06-23:
  https://github.com/esp8266/Arduino/releases/tag/2.3.0
- ESP8266 Arduino Core 3.1.2 published 2023-03-20:
  https://github.com/esp8266/Arduino/releases/tag/3.1.2
- Raspberry Pi Pico (RP2040) launched January 2021:
  https://www.raspberrypi.com/products/raspberry-pi-pico/
- Raspberry Pi Pico SDK 1.0.0 published 2021-01-20:
  https://github.com/raspberrypi/pico-sdk/releases/tag/1.0.0
- Raspberry Pi Pico SDK 2.3.1 published 2026-09-04:
  https://github.com/raspberrypi/pico-sdk/releases/tag/2.3.1
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0005_catalog_fixtures"
down_revision: str | None = "0004_hardware_firmware"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ESP8266_HARDWARE_ID = uuid.UUID("11111111-1111-4111-8111-111111111101")
RPI_PICO_HARDWARE_ID = uuid.UUID("11111111-1111-4111-8111-111111111102")

FIXTURE_FIRMWARE_IDS = (
    uuid.UUID("22222222-2222-4222-8222-222222222201"),
    uuid.UUID("22222222-2222-4222-8222-222222222202"),
    uuid.UUID("22222222-2222-4222-8222-222222222203"),
    uuid.UUID("22222222-2222-4222-8222-222222222204"),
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
    sa.column("version", sa.String()),
    sa.column("description", sa.String()),
    sa.column("active", sa.Boolean()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    now = datetime.now(UTC)
    op.bulk_insert(
        hardware_table,
        [
            {
                "id": ESP8266_HARDWARE_ID,
                "code": "ESP8266",
                "description": "Espressif ESP8266EX Wi-Fi SoC (released 2014)",
                "active": True,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": RPI_PICO_HARDWARE_ID,
                "code": "RPI_PICO",
                "description": "Raspberry Pi Pico (RP2040, launched 2021)",
                "active": True,
                "created_at": now,
                "updated_at": now,
            },
        ],
    )
    op.bulk_insert(
        firmware_table,
        [
            {
                "id": FIXTURE_FIRMWARE_IDS[0],
                "hardware_id": ESP8266_HARDWARE_ID,
                "version": "2.3.0",
                "description": "ESP8266 Arduino Core 2.3.0 (released 2016-06-23)",
                "active": True,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": FIXTURE_FIRMWARE_IDS[1],
                "hardware_id": ESP8266_HARDWARE_ID,
                "version": "3.1.2",
                "description": "ESP8266 Arduino Core 3.1.2 (released 2023-03-20)",
                "active": True,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": FIXTURE_FIRMWARE_IDS[2],
                "hardware_id": RPI_PICO_HARDWARE_ID,
                "version": "1.0.0",
                "description": "Raspberry Pi Pico SDK 1.0.0 (released 2021-01-20)",
                "active": True,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": FIXTURE_FIRMWARE_IDS[3],
                "hardware_id": RPI_PICO_HARDWARE_ID,
                "version": "2.3.1",
                "description": "Raspberry Pi Pico SDK 2.3.1 (released 2026-09-04)",
                "active": True,
                "created_at": now,
                "updated_at": now,
            },
        ],
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.delete(firmware_table).where(firmware_table.c.id.in_(FIXTURE_FIRMWARE_IDS)))
    bind.execute(
        sa.delete(hardware_table).where(
            hardware_table.c.id.in_((ESP8266_HARDWARE_ID, RPI_PICO_HARDWARE_ID))
        )
    )
