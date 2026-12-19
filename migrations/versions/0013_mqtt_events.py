"""Add append-only mqtt_events log for the MQTT monitor widget.

Revision ID: 0013_mqtt_events
Revises: 0012_device_is_virtual
Create Date: 2026-12-19

Backfills existing inbound ``messages`` and issued ``commands`` into the new
unified event log. Historical acknowledgements are not reconstructed.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0013_mqtt_events"
down_revision: str | None = "0012_device_is_virtual"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SENSITIVE = ("password", "token", "secret", "authorization", "credential")


def _decode(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _sanitize(value: Any, *, depth: int = 0) -> Any:
    if depth > 10:
        return "…"
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            text = str(key)
            lowered = text.lower()
            if any(part in lowered for part in _SENSITIVE):
                result[text] = "********"
            elif lowered == "robotfile":
                result[text] = "…[RobotFile omesso]"
            else:
                result[text] = _sanitize(item, depth=depth + 1)
        return result
    if isinstance(value, list):
        return [_sanitize(item, depth=depth + 1) for item in value[:200]]
    if isinstance(value, str):
        return value[:4000] + ("…" if len(value) > 4000 else "")
    return value


def _sanitize_error(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            code = str(parsed.get("code") or "invalid_payload")
            message = str(parsed.get("message") or raw)
            return _sanitize(f"{code}: {message}")[:500]
    except json.JSONDecodeError:
        pass
    return _sanitize(raw)[:500] if isinstance(raw, str) else None


def upgrade() -> None:
    op.create_table(
        "mqtt_events",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column(
            "device_id",
            sa.Uuid(),
            sa.ForeignKey("devices.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("direction", sa.String(length=3), nullable=False),
        sa.Column("topic", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=True),
        sa.Column("channel", sa.String(length=64), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        sa.Column("command_id", sa.String(length=64), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("direction IN ('in', 'out')", name="ck_mqtt_events_direction"),
        sa.CheckConstraint(
            "outcome IN ('ok', 'rejected', 'sent', 'failed')",
            name="ck_mqtt_events_outcome",
        ),
    )
    op.create_index("ix_mqtt_events_device_id_id", "mqtt_events", ["device_id", "id"])
    op.create_index("ix_mqtt_events_recorded_at", "mqtt_events", ["recorded_at"])
    op.create_index(
        "uq_mqtt_events_inbound_message",
        "mqtt_events",
        ["device_id", "message_id", "direction"],
        unique=True,
        sqlite_where=sa.text("message_id IS NOT NULL AND direction = 'in'"),
        postgresql_where=sa.text("message_id IS NOT NULL AND direction = 'in'"),
    )
    op.create_index(
        "uq_mqtt_events_out_command",
        "mqtt_events",
        ["command_id", "direction", "kind"],
        unique=True,
        sqlite_where=sa.text("command_id IS NOT NULL AND direction = 'out'"),
        postgresql_where=sa.text("command_id IS NOT NULL AND direction = 'out'"),
    )

    connection = op.get_bind()
    messages = sa.table(
        "messages",
        sa.column("id", sa.BigInteger()),
        sa.column("device_id", sa.Uuid()),
        sa.column("message_id", sa.Uuid()),
        sa.column("kind", sa.String()),
        sa.column("channel", sa.String()),
        sa.column("topic", sa.String()),
        sa.column("payload", sa.JSON()),
        sa.column("received_at", sa.DateTime(timezone=True)),
        sa.column("outcome", sa.String()),
        sa.column("error", sa.Text()),
    )
    commands = sa.table(
        "commands",
        sa.column("id", sa.Uuid()),
        sa.column("device_id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("params", sa.JSON()),
        sa.column("status", sa.String()),
        sa.column("issued_at", sa.DateTime(timezone=True)),
        sa.column("expires_at", sa.DateTime(timezone=True)),
        sa.column("error", sa.Text()),
    )
    events = sa.table(
        "mqtt_events",
        sa.column("device_id", sa.Uuid()),
        sa.column("direction", sa.String()),
        sa.column("topic", sa.String()),
        sa.column("kind", sa.String()),
        sa.column("channel", sa.String()),
        sa.column("payload", sa.JSON()),
        sa.column("outcome", sa.String()),
        sa.column("error", sa.Text()),
        sa.column("message_id", sa.Uuid()),
        sa.column("command_id", sa.String()),
        sa.column("recorded_at", sa.DateTime(timezone=True)),
    )
    inbound_rows = []
    for row in connection.execute(
        sa.select(messages).order_by(messages.c.received_at.asc(), messages.c.id.asc())
    ).mappings():
        inbound_rows.append(
            {
                "device_id": row["device_id"],
                "direction": "in",
                "topic": (row["topic"] or "")[:255],
                "kind": row["kind"],
                "channel": row["channel"],
                "payload": _sanitize(_decode(row["payload"])),
                "outcome": row["outcome"] if row["outcome"] in ("ok", "rejected") else "rejected",
                "error": _sanitize_error(row["error"]),
                "message_id": row["message_id"],
                "command_id": None,
                "recorded_at": row["received_at"],
            }
        )
    if inbound_rows:
        connection.execute(events.insert(), inbound_rows)

    outbound_rows = []
    for row in connection.execute(
        sa.select(commands).order_by(commands.c.issued_at.asc(), commands.c.id.asc())
    ).mappings():
        issued_at = row["issued_at"]
        expires_at = row["expires_at"]
        payload = {
            "spec_version": "1",
            "command_id": str(row["id"]),
            "device_id": str(row["device_id"]),
            "name": row["name"],
            "params": _sanitize(_decode(row["params"])),
            "issued_at": _iso(issued_at),
            "expires_at": _iso(expires_at),
        }
        outbound_rows.append(
            {
                "device_id": row["device_id"],
                "direction": "out",
                "topic": f"dm/v1/{row['device_id']}/down/command",
                "kind": "command",
                "channel": None,
                "payload": _sanitize(payload),
                "outcome": "sent",
                "error": _sanitize_error(row["error"]),
                "message_id": None,
                "command_id": str(row["id"])[:64],
                "recorded_at": issued_at,
            }
        )
    if outbound_rows:
        connection.execute(events.insert(), outbound_rows)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    text = value.isoformat()
    return text.replace("+00:00", "Z")


def downgrade() -> None:
    op.drop_index("uq_mqtt_events_out_command", table_name="mqtt_events")
    op.drop_index("uq_mqtt_events_inbound_message", table_name="mqtt_events")
    op.drop_index("ix_mqtt_events_recorded_at", table_name="mqtt_events")
    op.drop_index("ix_mqtt_events_device_id_id", table_name="mqtt_events")
    op.drop_table("mqtt_events")
