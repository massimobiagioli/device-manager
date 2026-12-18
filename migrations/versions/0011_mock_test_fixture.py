"""Add MOCK hardware/firmware fixture and the single MOCK test device.

Revision ID: 0011_mock_test_fixture
Revises: 0010_firmware_code_fixtures
Create Date: 2026-12-18

Adds hardware ``MOCK``, firmware ``MOCK`` (code ``MOCK01``, version ``1.0.0``)
and exactly one seeded test device ``Device test MOCK`` with hardware_uid
``mock-test-001``, an active RobotFile v1 descriptor (telemetry + set_relay /
read_sensor commands) and offline state. The fixture is test-lab only and does
not represent real hardware.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0011_mock_test_fixture"
down_revision: str | None = "0010_firmware_code_fixtures"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MOCK_HARDWARE_ID = uuid.UUID("11111111-1111-4111-8111-111111111104")
MOCK_FIRMWARE_ID = uuid.UUID("22222222-2222-4222-8222-222222222207")
MOCK_DEVICE_ID = uuid.UUID("55555555-5555-4555-8555-555555555501")
MOCK_DESCRIPTOR_ID = uuid.UUID("55555555-5555-4555-8555-555555555502")
MOCK_HARDWARE_UID = "mock-test-001"
MOCK_DESCRIPTION = (
    "Hardware MOCK virtuale per test-lab: nessun hardware reale, usato dal device di test "
    "per verificare l'applicativo."
)
MOCK_FIRMWARE_DESCRIPTION = (
    "Firmware MOCK 1.0.0 (codice MOCK01) C11 bare-metal per il device di test dell'applicativo."
)
MOCK_ROBOTFILE_RAW = """robotfile: "1"
name: mock-test-device
description: Device di test MOCK per verificare l'applicativo (test-lab, nessun hardware reale).
hardware: MOCK
firmware_version: "1.0.0"
heartbeat_interval_s: 30
channels:
  - name: telemetry
    direction: uplink
    qos: 1
    fields:
      - key: temperature
        type: number
        unit: degC
        min: -40
        max: 85
        required: true
      - key: relay_on
        type: boolean
        required: true
commands:
  - name: set_relay
    description: Accende o spegne il relay virtuale del device di test.
    timeout_s: 10
    params:
      - name: on
        type: boolean
        required: true
  - name: read_sensor
    description: Richiede una lettura immediata del sensore simulato.
    timeout_s: 5
    params: []
"""
MOCK_ROBOTFILE_PARSED = json.loads(
    '{"channels":[{"direction":"uplink","fields":[{"key":"temperature","max":85,'
    '"min":-40,"required":true,"type":"number","unit":"degC"},{"key":"relay_on",'
    '"required":true,"type":"boolean"}],"name":"telemetry","qos":1}],"commands":['
    '{"description":"Accende o spegne il relay virtuale del device di test.","name":'
    '"set_relay","params":[{"name":"on","required":true,"type":"boolean"}],'
    '"timeout_s":10},{"description":"Richiede una lettura immediata del sensore '
    'simulato.","name":"read_sensor","params":[],"timeout_s":5}],"description":'
    "\"Device di test MOCK per verificare l'applicativo (test-lab, nessun hardware "
    'reale).","firmware_version":"1.0.0","hardware":"MOCK","heartbeat_interval_s":30,'
    '"name":"mock-test-device","robotfile":"1"}'
)
MOCK_ROBOTFILE_HASH = "d8dc59ef03cb87d8c9cdc51c4e25720230a8eee3d0658140c4175327594eb5f9"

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

device_table = sa.table(
    "devices",
    sa.column("id", sa.Uuid()),
    sa.column("hardware_uid", sa.String()),
    sa.column("name", sa.String()),
    sa.column("hardware", sa.String()),
    sa.column("firmware_version", sa.String()),
    sa.column("status", sa.String()),
    sa.column("active_descriptor_id", sa.Uuid()),
    sa.column("enrolled_at", sa.DateTime(timezone=True)),
    sa.column("last_seen_at", sa.DateTime(timezone=True)),
    sa.column("compatibility_disabled", sa.Boolean()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)

robotfile_table = sa.table(
    "robotfiles",
    sa.column("id", sa.Uuid()),
    sa.column("device_id", sa.Uuid()),
    sa.column("version", sa.Integer()),
    sa.column("schema_version", sa.String()),
    sa.column("hardware", sa.String()),
    sa.column("firmware_version", sa.String()),
    sa.column("content_hash", sa.String()),
    sa.column("parsed", sa.JSON()),
    sa.column("raw_yaml", sa.Text()),
    sa.column("created_at", sa.DateTime(timezone=True)),
)

state_table = sa.table(
    "device_state",
    sa.column("device_id", sa.Uuid()),
    sa.column("online", sa.Boolean()),
    sa.column("last_seen_at", sa.DateTime(timezone=True)),
    sa.column("last_heartbeat_at", sa.DateTime(timezone=True)),
    sa.column("contact_required_from", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def _exists(bind, table, *conditions) -> bool:
    key = table.c.id if "id" in table.c.keys() else table.c.device_id
    return bind.execute(sa.select(key).where(*conditions)).first() is not None


def upgrade() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC)

    if not _exists(bind, hardware_table, hardware_table.c.code == "MOCK"):
        op.bulk_insert(
            hardware_table,
            [
                {
                    "id": MOCK_HARDWARE_ID,
                    "code": "MOCK",
                    "description": MOCK_DESCRIPTION,
                    "active": True,
                    "created_at": now,
                    "updated_at": now,
                }
            ],
        )
    hardware_id = bind.execute(
        sa.select(hardware_table.c.id).where(hardware_table.c.code == "MOCK")
    ).scalar_one()

    if not _exists(bind, firmware_table, firmware_table.c.hardware_id == hardware_id):
        op.bulk_insert(
            firmware_table,
            [
                {
                    "id": MOCK_FIRMWARE_ID,
                    "hardware_id": hardware_id,
                    "code": "MOCK01",
                    "version": "1.0.0",
                    "description": MOCK_FIRMWARE_DESCRIPTION,
                    "active": True,
                    "created_at": now,
                    "updated_at": now,
                }
            ],
        )

    if not _exists(bind, device_table, device_table.c.hardware_uid == MOCK_HARDWARE_UID):
        op.bulk_insert(
            device_table,
            [
                {
                    "id": MOCK_DEVICE_ID,
                    "hardware_uid": MOCK_HARDWARE_UID,
                    "name": "Device test MOCK",
                    "hardware": "MOCK",
                    "firmware_version": "1.0.0",
                    "status": "active",
                    "active_descriptor_id": MOCK_DESCRIPTOR_ID,
                    "enrolled_at": now,
                    "last_seen_at": None,
                    "compatibility_disabled": False,
                    "created_at": now,
                    "updated_at": now,
                }
            ],
        )
        op.bulk_insert(
            robotfile_table,
            [
                {
                    "id": MOCK_DESCRIPTOR_ID,
                    "device_id": MOCK_DEVICE_ID,
                    "version": 1,
                    "schema_version": "1",
                    "hardware": "MOCK",
                    "firmware_version": "1.0.0",
                    "content_hash": MOCK_ROBOTFILE_HASH,
                    "parsed": MOCK_ROBOTFILE_PARSED,
                    "raw_yaml": MOCK_ROBOTFILE_RAW,
                    "created_at": now,
                }
            ],
        )
        op.bulk_insert(
            state_table,
            [
                {
                    "device_id": MOCK_DEVICE_ID,
                    "online": False,
                    "last_seen_at": None,
                    "last_heartbeat_at": None,
                    "contact_required_from": None,
                    "updated_at": now,
                }
            ],
        )


def _device_ref_table(name: str) -> sa.Table:
    return sa.table(name, sa.column("device_id", sa.Uuid()))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.delete(state_table).where(state_table.c.device_id == MOCK_DEVICE_ID))
    for name in (
        "device_credentials",
        "robotfiles",
        "commands",
        "simulator_devices",
        "messages",
    ):
        table = _device_ref_table(name)
        bind.execute(sa.delete(table).where(table.c.device_id == MOCK_DEVICE_ID))
    bind.execute(sa.delete(device_table).where(device_table.c.id == MOCK_DEVICE_ID))
    bind.execute(
        sa.delete(firmware_table).where(
            sa.or_(
                firmware_table.c.id == MOCK_FIRMWARE_ID,
                firmware_table.c.code == "MOCK01",
            )
        )
    )
    bind.execute(
        sa.delete(hardware_table).where(
            sa.or_(hardware_table.c.id == MOCK_HARDWARE_ID, hardware_table.c.code == "MOCK")
        )
    )
