"""Renumber seeded firmware fixtures so each hardware starts at 1.0.0.

Revision ID: 0007_firmware_versions_1_0_0
Revises: 0006_newer_espressif_fixture
Create Date: 2026-12-18

Catalog firmware numbering is owned by Device Manager and starts at 1.0.0
for every hardware, with 1.1.0 as the second fixture. The upstream release
provenance recorded in descriptions/docs remains:

- ESP8266 1.0.0 <- ESP8266 Arduino Core 2.3.0, released 2016-06-23
  https://github.com/esp8266/Arduino/releases/tag/2.3.0
- ESP8266 1.1.0 <- ESP8266 Arduino Core 3.1.2, released 2023-03-20
  https://github.com/esp8266/Arduino/releases/tag/3.1.2
- RPI_PICO 1.0.0 <- Raspberry Pi Pico SDK 1.0.0, released 2021-01-20
  https://github.com/raspberrypi/pico-sdk/releases/tag/1.0.0
- RPI_PICO 1.1.0 <- Raspberry Pi Pico SDK 2.3.1, released 2026-09-04
  https://github.com/raspberrypi/pico-sdk/releases/tag/2.3.1
- ESP32_C3 1.0.0 <- ESP-IDF v5.5.1, released 2025-09-01
  https://github.com/espressif/esp-idf/releases/tag/v5.5.1
- ESP32_C3 1.1.0 <- ESP-IDF v6.1.1, released 2026-11-16
  https://github.com/espressif/esp-idf/releases/tag/v6.1.1
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0007_firmware_versions_1_0_0"
down_revision: str | None = "0006_newer_espressif_fixture"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FIXTURE_ROWS = (
    (
        uuid.UUID("22222222-2222-4222-8222-222222222201"),
        "1.0.0",
        "ESP8266 firmware 1.0.0 (Arduino Core release 2016-06-23)",
        "2.3.0",
        "ESP8266 Arduino Core 2.3.0 (released 2016-06-23)",
    ),
    (
        uuid.UUID("22222222-2222-4222-8222-222222222202"),
        "1.1.0",
        "ESP8266 firmware 1.1.0 (Arduino Core release 2023-03-20)",
        "3.1.2",
        "ESP8266 Arduino Core 3.1.2 (released 2023-03-20)",
    ),
    (
        uuid.UUID("22222222-2222-4222-8222-222222222203"),
        "1.0.0",
        "Raspberry Pi Pico firmware 1.0.0 (Pico SDK release 2021-01-20)",
        "1.0.0",
        "Raspberry Pi Pico SDK 1.0.0 (released 2021-01-20)",
    ),
    (
        uuid.UUID("22222222-2222-4222-8222-222222222204"),
        "1.1.0",
        "Raspberry Pi Pico firmware 1.1.0 (Pico SDK release 2026-09-04)",
        "2.3.1",
        "Raspberry Pi Pico SDK 2.3.1 (released 2026-09-04)",
    ),
    (
        uuid.UUID("22222222-2222-4222-8222-222222222205"),
        "1.0.0",
        "ESP32-C3 firmware 1.0.0 (ESP-IDF release 2025-09-01)",
        "5.5.1",
        "ESP-IDF v5.5.1 (released 2025-09-01)",
    ),
    (
        uuid.UUID("22222222-2222-4222-8222-222222222206"),
        "1.1.0",
        "ESP32-C3 firmware 1.1.0 (ESP-IDF release 2026-11-16)",
        "6.1.1",
        "ESP-IDF v6.1.1 (released 2026-11-16)",
    ),
)

firmware_table = sa.table(
    "firmware",
    sa.column("id", sa.Uuid()),
    sa.column("version", sa.String()),
    sa.column("description", sa.String()),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    now = datetime.now(UTC)
    bind = op.get_bind()
    for row_id, catalog_version, catalog_description, _, _ in FIXTURE_ROWS:
        bind.execute(
            sa.update(firmware_table)
            .where(firmware_table.c.id == row_id)
            .values(
                version=catalog_version,
                description=catalog_description,
                updated_at=now,
            )
        )


def downgrade() -> None:
    now = datetime.now(UTC)
    bind = op.get_bind()
    for row_id, _, _, upstream_version, upstream_description in FIXTURE_ROWS:
        bind.execute(
            sa.update(firmware_table)
            .where(firmware_table.c.id == row_id)
            .values(
                version=upstream_version,
                description=upstream_description,
                updated_at=now,
            )
        )
