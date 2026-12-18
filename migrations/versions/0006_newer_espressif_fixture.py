"""Seed a newer Espressif Wi-Fi SoC fixture alongside the 2014 ESP8266EX.

Revision ID: 0006_newer_espressif_fixture
Revises: 0005_catalog_fixtures
Create Date: 2026-12-18

ESP8266EX is still Espressif's current ESP8266 part; there is no newer
ESP8266EX silicon revision with a published release date. This migration adds
a newer Espressif Wi-Fi SoC family fixture to the starter catalog:

- Espressif ESP32-C3: single-core 32-bit RISC-V Wi-Fi 4 + Bluetooth 5 (LE)
  MCU SoC, official product page:
  https://www.espressif.com/en/products/socs/esp32-c3
- ESP-IDF v5.5.1 published 2025-09-01:
  https://github.com/espressif/esp-idf/releases/tag/v5.5.1
- ESP-IDF v6.1.1 published 2026-11-16:
  https://github.com/espressif/esp-idf/releases/tag/v6.1.1
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0006_newer_espressif_fixture"
down_revision: str | None = "0005_catalog_fixtures"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ESP32_C3_HARDWARE_ID = uuid.UUID("11111111-1111-4111-8111-111111111103")
FIXTURE_FIRMWARE_IDS = (
    uuid.UUID("22222222-2222-4222-8222-222222222205"),
    uuid.UUID("22222222-2222-4222-8222-222222222206"),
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
                "id": ESP32_C3_HARDWARE_ID,
                "code": "ESP32_C3",
                "description": (
                    "Espressif ESP32-C3 RISC-V Wi-Fi 4 + Bluetooth 5 (LE) SoC "
                    "(current Espressif Wi-Fi MCU family)"
                ),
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
                "hardware_id": ESP32_C3_HARDWARE_ID,
                "version": "5.5.1",
                "description": "ESP-IDF v5.5.1 (released 2025-09-01)",
                "active": True,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": FIXTURE_FIRMWARE_IDS[1],
                "hardware_id": ESP32_C3_HARDWARE_ID,
                "version": "6.1.1",
                "description": "ESP-IDF v6.1.1 (released 2026-11-16)",
                "active": True,
                "created_at": now,
                "updated_at": now,
            },
        ],
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.delete(firmware_table).where(firmware_table.c.id.in_(FIXTURE_FIRMWARE_IDS)))
    bind.execute(sa.delete(hardware_table).where(hardware_table.c.id == ESP32_C3_HARDWARE_ID))
