"""Worker-side command dispatcher: dm.commands -> MQTT down/command."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy.orm import Session, sessionmaker

from app.clock import Clock, ensure_utc, utcnow
from app.commands.service import command_payload
from app.config import Settings
from app.logging import get_logger, sanitize_text
from app.messaging.mqtt import MqttPublisher
from app.messaging.rabbitmq import Delivery
from app.persistence.models import Command, Device

logger = get_logger(__name__)


class CommandQueueOps(Protocol):
    def ack(self, delivery_tag: int | None) -> None: ...

    def nack(self, delivery_tag: int | None, *, requeue: bool = True) -> None: ...


@dataclass
class CommandDispatchResult:
    status: str  # sent | skipped | not_found | timeout | failed
    command_id: uuid.UUID | None = None
    command_status: str | None = None


def command_topic(device_id: uuid.UUID | str) -> str:
    return f"dm/v1/{device_id}/down/command"


def dispatch_command(
    session: Session,
    command_id: uuid.UUID,
    publisher: MqttPublisher,
    *,
    now: datetime | None = None,
) -> CommandDispatchResult:
    """Publish a pending command to the device and mark it sent.

    If the process crashes after the MQTT publish and before the DB commit, the
    queue delivery is retried and the device may see the same command_id twice;
    the device deduplicates by command_id.
    """
    current = ensure_utc(now or utcnow())
    assert current is not None
    command = session.get(Command, command_id)
    if command is None:
        return CommandDispatchResult(status="not_found", command_id=command_id)
    if command.status != "pending":
        return CommandDispatchResult(
            status="skipped",
            command_id=command_id,
            command_status=command.status,
        )
    if ensure_utc(command.expires_at) <= current:
        command.status = "timeout"
        command.completed_at = current
        if not command.error:
            command.error = "Command expired before dispatch"
        session.commit()
        logger.info(
            "command expired before dispatch",
            extra={
                "event": "command_timeout",
                "command_id": str(command.id),
                "device_id": str(command.device_id),
            },
        )
        return CommandDispatchResult(
            status="timeout",
            command_id=command_id,
            command_status=command.status,
        )
    device = session.get(Device, command.device_id)
    if device is None or device.status == "disabled":
        command.status = "failed"
        command.completed_at = current
        command.error = "Device unavailable before dispatch"
        session.commit()
        logger.warning(
            "command not dispatched: device unavailable",
            extra={
                "event": "command_dispatch_failed",
                "command_id": str(command.id),
                "device_id": str(command.device_id),
            },
        )
        return CommandDispatchResult(
            status="failed",
            command_id=command_id,
            command_status=command.status,
        )

    payload = command_payload(command)
    try:
        publisher.publish(command_topic(command.device_id), payload, qos=1)
        command.status = "sent"
        command.sent_at = current
        command.attempts = max(0, command.attempts) + 1
        session.commit()
    except Exception:
        session.rollback()
        raise
    logger.info(
        "command sent",
        extra={
            "event": "command_sent",
            "command_id": str(command.id),
            "device_id": str(command.device_id),
            "command_name": command.name,
            "attempt": command.attempts,
        },
    )
    return CommandDispatchResult(
        status="sent",
        command_id=command_id,
        command_status=command.status,
    )


class CommandDispatcher:
    """Consumes command_id messages from dm.commands with ack/nack semantics."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings: Settings,
        publisher: MqttPublisher,
        *,
        clock: Clock = utcnow,
    ) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self.publisher = publisher
        self.clock = clock

    def process_delivery(self, delivery: Delivery, ops: CommandQueueOps) -> None:
        try:
            document = json.loads(delivery.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.info(
                "command queue message rejected: invalid JSON",
                extra={
                    "event": "command_dispatch_rejected",
                    "error": sanitize_text(str(exc))[:200],
                },
            )
            ops.ack(delivery.delivery_tag)
            return
        raw_command_id = document.get("command_id") if isinstance(document, dict) else None
        try:
            command_id = uuid.UUID(str(raw_command_id))
        except ValueError, TypeError, AttributeError:
            logger.info(
                "command queue message rejected: invalid command_id",
                extra={
                    "event": "command_dispatch_rejected",
                },
            )
            ops.ack(delivery.delivery_tag)
            return
        try:
            with self.session_factory() as session:
                result = dispatch_command(
                    session,
                    command_id,
                    self.publisher,
                    now=self.clock(),
                )
        except Exception as exc:
            logger.warning(
                "command dispatch failed; requeueing",
                extra={
                    "event": "command_dispatch_retry",
                    "command_id": str(command_id),
                    "error": sanitize_text(f"{type(exc).__name__}: {exc}")[:300],
                },
            )
            ops.nack(delivery.delivery_tag, requeue=True)
            return
        ops.ack(delivery.delivery_tag)
        logger.info(
            "command queue delivery handled",
            extra={
                "event": "command_dispatched",
                "command_id": str(command_id),
                "status": result.status,
                "command_status": result.command_status,
            },
        )
