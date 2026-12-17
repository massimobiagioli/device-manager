"""DLQ inspection and requeue operations for the ingest dead-letter queue."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import pika

from app.config import Settings
from app.logging import get_logger

logger = get_logger(__name__)


@dataclass
class DLQSummary:
    routing_key: str = ""
    headers: dict[str, Any] = field(default_factory=dict)
    body_size: int = 0
    message_id: str | None = None


class DLQStore(Protocol):
    def inspect(self, limit: int) -> tuple[int, list[DLQSummary]]: ...

    def requeue(self, max_messages: int) -> int: ...


class RabbitDLQStore:
    """Inspect/requeue RabbitMQ dead letters using the worker AMQP connection."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _connect(self):
        from app.messaging.rabbitmq import RabbitMQTransport

        transport = RabbitMQTransport(self.settings)
        transport.connect(timeout=self.settings.queue_health_timeout_s)
        return transport

    @staticmethod
    def _summary(method, properties, body: bytes) -> DLQSummary:
        safe_headers: dict[str, Any] = {
            str(key): value
            for key, value in (properties.headers or {}).items()
            if isinstance(value, (str, int, float, bool)) or value is None
        }
        message_id = str(properties.message_id) if properties.message_id else None
        if message_id is None:
            try:
                parsed = json.loads(body.decode("utf-8"))
                if isinstance(parsed, dict) and parsed.get("message_id"):
                    message_id = str(parsed["message_id"])
            except Exception:
                message_id = None
        return DLQSummary(
            routing_key=str(method.routing_key or ""),
            headers=safe_headers,
            body_size=len(body),
            message_id=message_id,
        )

    def inspect(self, limit: int) -> tuple[int, list[DLQSummary]]:
        transport = self._connect()
        summaries: list[DLQSummary] = []
        depth = 0
        try:
            channel = transport.channel
            declared = channel.queue_declare(queue=self.settings.ingest_dlq, passive=True)
            depth = int(declared.method.message_count or 0)
            for _ in range(max(0, limit)):
                method, properties, body = channel.basic_get(
                    queue=self.settings.ingest_dlq, auto_ack=False
                )
                if method is None:
                    break
                summaries.append(self._summary(method, properties, body))
            # Closing without ack returns inspected messages to the queue.
        finally:
            transport.close()
        return depth, summaries

    def requeue(self, max_messages: int) -> int:
        transport = self._connect()
        requeued = 0
        try:
            channel = transport.channel
            for _ in range(max(0, max_messages)):
                method, properties, body = channel.basic_get(
                    queue=self.settings.ingest_dlq, auto_ack=False
                )
                if method is None:
                    break
                headers = {
                    str(key): value
                    for key, value in (properties.headers or {}).items()
                    if isinstance(value, (str, int, float, bool)) or value is None
                }
                headers["x-dm-retry-count"] = 0
                headers.pop("x-dm-attempts", None)
                headers["x-dm-requeued-from-dlq"] = True
                channel.basic_publish(
                    exchange="",
                    routing_key=self.settings.ingest_queue,
                    body=body,
                    properties=pika.BasicProperties(
                        content_type="application/json",
                        delivery_mode=2,
                        message_id=properties.message_id,
                        headers=headers,
                    ),
                )
                channel.basic_ack(delivery_tag=method.delivery_tag)
                requeued += 1
        finally:
            transport.close()
        logger.info(
            "dlq requeue completed",
            extra={"event": "dlq_requeued", "count": requeued},
        )
        return requeued


class MemoryDLQStore:
    """Small in-memory DLQ store used by tests and local tooling."""

    def __init__(self, messages: list[DLQSummary] | None = None) -> None:
        self.messages = list(messages or [])
        self.requeued: list[DLQSummary] = []

    def inspect(self, limit: int) -> tuple[int, list[DLQSummary]]:
        return len(self.messages), self.messages[: max(0, limit)]

    def requeue(self, max_messages: int) -> int:
        count = min(len(self.messages), max(0, max_messages))
        self.requeued.extend(self.messages[:count])
        self.messages = self.messages[count:]
        return count


__all__ = ["DLQStore", "DLQSummary", "MemoryDLQStore", "RabbitDLQStore"]
