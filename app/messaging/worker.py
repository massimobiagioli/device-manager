"""Ingest worker: durable consumer handler with retry and DLQ semantics."""

from __future__ import annotations

import uuid
from collections import OrderedDict
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.channels.service import ingest_channel_data
from app.clock import Clock, ensure_utc, utcnow
from app.commands.service import apply_command_ack, apply_command_result
from app.config import Settings
from app.descriptor import RobotFileError
from app.logging import get_logger, sanitize_text
from app.messaging.envelope import (
    Envelope,
    enroll_ack_accepted,
    enroll_ack_rejected,
    parse_envelope,
    register_ack,
)
from app.messaging.errors import EnvelopeError
from app.messaging.mqtt import MqttPublisher
from app.messaging.rabbitmq import Delivery, QueueOps
from app.mqtt_monitor import record_mqtt_event
from app.persistence.models import Device
from app.registry.service import enroll, heartbeat, register_device
from app.registry.tokens import verify_device_token

logger = get_logger(__name__)


class IngestRateLimiter:
    """Token-bucket limiter with bounded O(1) LRU-style bucket eviction."""

    def __init__(
        self,
        *,
        rate_per_second: float,
        burst: int,
        max_buckets: int = 10_000,
    ) -> None:
        self.rate = max(0.0, float(rate_per_second))
        self.burst = max(1, int(burst))
        self.max_buckets = max(1, int(max_buckets))
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()

    def allow(self, key: str, now: datetime) -> bool:
        if self.rate <= 0:
            return True
        timestamp = ensure_utc(now)
        assert timestamp is not None
        ts = timestamp.timestamp()
        if key in self._buckets:
            tokens, last = self._buckets.pop(key)
        else:
            while len(self._buckets) >= self.max_buckets:
                self._buckets.popitem(last=False)
            tokens, last = float(self.burst), ts
        elapsed = max(0.0, ts - last)
        tokens = min(float(self.burst), tokens + elapsed * self.rate)
        allowed = tokens >= 1.0
        if allowed:
            tokens -= 1.0
        self._buckets[key] = (tokens, ts)
        return allowed


class UnknownMessageType(Exception):
    """A valid M1 envelope type whose handler is not part of Milestone 1."""


class IngestWorker:
    """Processes one queue delivery at a time and publishes replies via MQTT."""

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
        self.rate_limiter = IngestRateLimiter(
            rate_per_second=settings.ingest_rate_limit_per_second,
            burst=settings.ingest_rate_limit_burst,
            max_buckets=settings.rate_limit_max_buckets,
        )
        self.enrollment_limiter = IngestRateLimiter(
            rate_per_second=settings.enroll_rate_limit_per_second,
            burst=settings.enroll_rate_limit_burst,
            max_buckets=settings.rate_limit_max_buckets,
        )
        self.enrollment_global_limiter = IngestRateLimiter(
            rate_per_second=settings.enroll_global_rate_limit_per_second,
            burst=settings.enroll_global_rate_limit_burst,
            max_buckets=1,
        )

    def process_delivery(self, delivery: Delivery, ops: QueueOps) -> None:
        attempt = self._attempt_from_headers(delivery.headers)
        try:
            self.handle_message(delivery)
        except EnvelopeError as exc:
            # Permanent validation failure: log and acknowledge, never loop.
            logger.info(
                "message rejected: invalid envelope",
                extra={
                    "event": "message_rejected",
                    "routing_key": delivery.routing_key,
                    "error_code": exc.code,
                    "error_path": exc.path,
                    "error": exc.message,
                },
            )
            ops.ack(delivery.delivery_tag)
            return
        except RobotFileError as exc:
            logger.info(
                "message rejected: invalid RobotFile",
                extra={
                    "event": "message_rejected",
                    "routing_key": delivery.routing_key,
                    "error_code": exc.code,
                    "error_path": exc.path,
                    "error": exc.message,
                },
            )
            ops.ack(delivery.delivery_tag)
            return
        except Exception as exc:
            self._retry_or_dlq(delivery, ops, attempt, exc)
            return

        ops.ack(delivery.delivery_tag)

    @staticmethod
    def _attempt_from_headers(headers: dict[str, Any]) -> int:
        raw = headers.get("x-dm-retry-count", headers.get("x-retry-count", 0))
        try:
            return max(0, int(raw))
        except TypeError, ValueError:
            return 0

    def _topic_for(self, delivery: Delivery) -> str:
        return str(
            delivery.headers.get("x-dm-original-topic")
            or delivery.headers.get("x-mqtt-topic")
            or delivery.routing_key
        )

    def handle_message(self, delivery: Delivery) -> None:
        topic = self._topic_for(delivery)
        envelope = parse_envelope(
            delivery.body,
            topic,
            max_payload_bytes=self.settings.max_normal_payload_bytes,
            max_descriptor_payload_bytes=self.settings.max_descriptor_payload_bytes,
        )
        now = self.clock()
        if envelope.type == "enroll":
            hardware_uid = str(envelope.payload.get("hardware_uid", ""))
            per_device_allowed = self.enrollment_limiter.allow(f"uid:{hardware_uid}", now)
            global_allowed = self.enrollment_global_limiter.allow("enroll:global", now)
            if not (per_device_allowed and global_allowed):
                logger.info(
                    "message rejected: rate limited",
                    extra={
                        "event": "message_rejected",
                        "message_id": str(envelope.message_id),
                        "hardware_uid": hardware_uid,
                        "message_type": envelope.type,
                        "error_code": "rate_limited",
                    },
                )
                self._record_inbound_rejection(
                    envelope, now, "rate_limited: enrollment rate limit exceeded"
                )
                return
        elif envelope.device_id is not None and self._token_authentic(envelope):
            # Only authenticated uplinks consume the device bucket; invalid or
            # missing tokens are still handled/recorded as unauthorized by the
            # services but cannot drain another device's quota.
            if not self.rate_limiter.allow(str(envelope.device_id), now):
                logger.info(
                    "message rejected: rate limited",
                    extra={
                        "event": "message_rejected",
                        "message_id": str(envelope.message_id),
                        "device_id": str(envelope.device_id),
                        "message_type": envelope.type,
                        "error_code": "rate_limited",
                    },
                )
                self._record_inbound_rejection(
                    envelope, now, "rate_limited: device rate limit exceeded"
                )
                return
        if envelope.type == "enroll":
            self._handle_enroll(envelope, now)
        elif envelope.type == "register":
            self._handle_register(envelope, now)
        elif envelope.type == "heartbeat":
            self._handle_heartbeat(envelope, now)
        elif envelope.type == "channel_data":
            self._handle_channel(envelope, now)
        elif envelope.type == "command_ack":
            self._handle_command_event("command_ack", envelope, now)
        elif envelope.type == "command_result":
            self._handle_command_event("command_result", envelope, now)
        else:
            logger.info(
                "message type unsupported",
                extra={
                    "event": "message_rejected",
                    "message_id": str(envelope.message_id),
                    "device_id": str(envelope.device_id) if envelope.device_id else None,
                    "message_type": envelope.type,
                    "error_code": "unsupported_message_type",
                },
            )
            self._record_inbound_rejection(
                envelope, now, f"unsupported_message_type: {envelope.type}"
            )

    def _token_authentic(self, envelope: Envelope) -> bool:
        """Check device token before charging its rate-limit bucket."""
        if not self.settings.require_device_token:
            return True
        if envelope.device_id is None or not envelope.device_token:
            return False
        with self.session_factory() as session:
            return verify_device_token(session, envelope.device_id, envelope.device_token)

    def _record_outbound(
        self,
        *,
        device_id: Any,
        topic: str,
        kind: str,
        payload: dict[str, Any],
        message_id: Any,
        outcome: str,
        error: Exception | None = None,
    ) -> None:
        with self.session_factory() as session:
            resolved_device_id = None
            if isinstance(device_id, uuid.UUID) or isinstance(device_id, str):
                try:
                    candidate = uuid.UUID(str(device_id))
                except ValueError:
                    candidate = None
                if candidate is not None and session.get(Device, candidate) is not None:
                    resolved_device_id = candidate
            record_mqtt_event(
                session,
                device_id=resolved_device_id,
                direction="out",
                topic=topic,
                kind=kind,
                payload=payload,
                outcome=outcome,
                error=f"{type(error).__name__}: {error}" if error is not None else None,
                message_id=message_id if isinstance(message_id, uuid.UUID) else None,
                recorded_at=self.clock(),
            )
            session.commit()

    def _record_inbound_rejection(self, envelope: Envelope, now: datetime, message: str) -> None:
        with self.session_factory() as session:
            device_id = envelope.device_id
            if device_id is not None and session.get(Device, device_id) is None:
                device_id = None
            record_mqtt_event(
                session,
                device_id=device_id,
                direction="in",
                topic=envelope.topic,
                kind=envelope.type,
                channel=envelope.channel,
                payload=envelope.payload,
                outcome="rejected",
                error=message,
                message_id=envelope.message_id,
                recorded_at=now,
            )
            session.commit()

    def _handle_enroll(self, envelope: Envelope, now: datetime) -> None:
        with self.session_factory() as session:
            try:
                result = enroll(session, envelope, self.settings, now=now)
            except Exception:
                session.rollback()
                raise

        if result.reply_topic is None:
            return
        if result.status == "accepted":
            payload = enroll_ack_accepted(
                device_id=result.device_id,
                device_token=result.device_token or "",
                heartbeat_interval_s=result.heartbeat_interval_s or 30,
            )
        elif (
            result.status == "duplicate"
            and result.error
            and result.error.get("code") == "already_enrolled"
        ):
            payload = enroll_ack_rejected(result.error)
        elif result.error is not None:
            payload = enroll_ack_rejected(result.error)
        else:
            return
        try:
            self.publisher.publish(result.reply_topic, payload, qos=1)
        except Exception as exc:
            self._record_outbound(
                device_id=result.device_id,
                topic=result.reply_topic,
                kind="enroll_ack",
                payload=payload,
                message_id=envelope.message_id,
                outcome="failed",
                error=exc,
            )
            raise
        self._record_outbound(
            device_id=result.device_id,
            topic=result.reply_topic,
            kind="enroll_ack",
            payload=payload,
            message_id=envelope.message_id,
            outcome="sent",
        )
        logger.info(
            "enrollment handled",
            extra={
                "event": "enrollment_handled",
                "message_id": str(envelope.message_id),
                "device_id": str(result.device_id) if result.device_id else None,
                "hardware_uid": result.hardware_uid,
                "status": result.status,
                "outcome": result.outcome,
            },
        )

    def _handle_register(self, envelope: Envelope, now: datetime) -> None:
        with self.session_factory() as session:
            try:
                result = register_device(session, envelope, self.settings, now=now)
            except Exception:
                session.rollback()
                raise
        topic = result.reply_topic or f"dm/v1/{envelope.device_id}/down/register-ack"
        if result.status == "accepted":
            payload = register_ack(status="accepted", descriptor_id=result.descriptor_id)
        else:
            payload = register_ack(status="rejected", error=result.error)
        try:
            self.publisher.publish(topic, payload, qos=1)
        except Exception as exc:
            self._record_outbound(
                device_id=result.device_id or envelope.device_id,
                topic=topic,
                kind="register_ack",
                payload=payload,
                message_id=envelope.message_id,
                outcome="failed",
                error=exc,
            )
            raise
        self._record_outbound(
            device_id=result.device_id or envelope.device_id,
            topic=topic,
            kind="register_ack",
            payload=payload,
            message_id=envelope.message_id,
            outcome="sent",
        )
        logger.info(
            "registration handled",
            extra={
                "event": "registration_handled",
                "message_id": str(envelope.message_id),
                "device_id": str(result.device_id) if result.device_id else None,
                "descriptor_id": str(result.descriptor_id) if result.descriptor_id else None,
                "created_new_descriptor": result.created_new_descriptor,
                "status": result.status,
                "outcome": result.outcome,
            },
        )

    def _handle_heartbeat(self, envelope: Envelope, now: datetime) -> None:
        with self.session_factory() as session:
            try:
                result = heartbeat(session, envelope, self.settings, now=now)
            except Exception:
                session.rollback()
                raise
        logger.info(
            "heartbeat handled",
            extra={
                "event": "heartbeat_handled",
                "message_id": str(envelope.message_id),
                "device_id": str(envelope.device_id) if envelope.device_id else None,
                "status": result.status,
                "outcome": result.outcome,
            },
        )

    def _handle_channel(self, envelope: Envelope, now: datetime) -> None:
        with self.session_factory() as session:
            try:
                result = ingest_channel_data(session, envelope, self.settings, now=now)
            except Exception:
                session.rollback()
                raise
        logger.info(
            "channel message handled",
            extra={
                "event": "channel_handled",
                "message_id": str(envelope.message_id),
                "device_id": str(envelope.device_id) if envelope.device_id else None,
                "channel": envelope.channel,
                "status": result.status,
                "outcome": result.outcome,
                "error_code": result.error.get("code") if result.error else None,
            },
        )

    def _handle_command_event(self, event_kind: str, envelope: Envelope, now: datetime) -> None:
        with self.session_factory() as session:
            try:
                if event_kind == "command_ack":
                    result = apply_command_ack(session, envelope, self.settings, now=now)
                else:
                    result = apply_command_result(session, envelope, self.settings, now=now)
            except Exception:
                session.rollback()
                raise
        logger.info(
            "command event handled",
            extra={
                "event": "command_event_handled",
                "message_id": str(envelope.message_id),
                "device_id": str(envelope.device_id) if envelope.device_id else None,
                "message_type": envelope.type,
                "command_id": str(result.command_id) if result.command_id else None,
                "command_status": result.command_status,
                "status": result.status,
                "outcome": result.outcome,
                "late": result.late,
            },
        )

    @staticmethod
    def _safe_error(exc: Exception) -> str:
        return sanitize_text(f"{type(exc).__name__}: {exc}")[:300]

    def _retry_or_dlq(
        self,
        delivery: Delivery,
        ops: QueueOps,
        attempt: int,
        exc: Exception,
    ) -> None:
        next_attempt = attempt + 1
        headers = dict(delivery.headers)
        if "x-dm-original-topic" not in headers:
            headers["x-dm-original-topic"] = self._topic_for(delivery)
        headers["x-dm-retry-count"] = next_attempt
        safe_error = self._safe_error(exc)
        headers["x-dm-last-error"] = safe_error
        if next_attempt < self.settings.worker_max_attempts:
            ops.publish_retry(delivery.body, next_attempt, headers)
            logger.warning(
                "message scheduled for retry",
                extra={
                    "event": "message_retry",
                    "attempt": next_attempt,
                    "routing_key": self._topic_for(delivery),
                    "error": safe_error,
                },
            )
        else:
            headers["x-dm-attempts"] = next_attempt
            headers["x-dm-dlq-reason"] = safe_error
            ops.publish_dlq(delivery.body, headers)
            logger.error(
                "message moved to DLQ",
                extra={
                    "event": "message_dlq",
                    "attempts": next_attempt,
                    "routing_key": self._topic_for(delivery),
                    "error": safe_error,
                },
            )
        try:
            ops.ack(delivery.delivery_tag)
        except Exception as ack_exc:
            logger.error(
                "failed to ack message after retry/DLQ scheduling",
                extra={"event": "ack_failed", "error": self._safe_error(ack_exc)},
            )
