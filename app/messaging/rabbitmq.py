"""RabbitMQ durable ingest queue transport (AMQP 0-9-1 via pika)."""

from __future__ import annotations

import json
import ssl
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

import pika
from pika.exceptions import AMQPError

from app.config import Settings
from app.logging import get_logger, sanitize_text

logger = get_logger(__name__)


@dataclass
class Delivery:
    body: bytes
    routing_key: str
    headers: dict[str, Any] = field(default_factory=dict)
    delivery_tag: int | None = None
    redelivered: bool = False


class QueueOps(Protocol):
    def ack(self, delivery_tag: int | None) -> None: ...

    def publish_retry(
        self,
        body: bytes,
        attempt: int,
        headers: dict[str, Any],
    ) -> None: ...

    def publish_dlq(self, body: bytes, headers: dict[str, Any]) -> None: ...


class RabbitMQTransport:
    """Durable queue topology, consumer callback and retry/DLQ publishing."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._connection: pika.BlockingConnection | None = None
        self._channel: pika.adapters.blocking_connection.BlockingChannel | None = None

    def _parameters(self, *, timeout: float | None = None) -> pika.ConnectionParameters:
        settings = self.settings
        password = settings.queue_password.get_secret_value()
        if not settings.queue_username or not password:
            raise RuntimeError("RabbitMQ credentials are not configured")
        if settings.queue_requires_tls and not settings.queue_tls_enabled:
            raise RuntimeError("RabbitMQ TLS is required for non-local brokers")
        credentials = pika.PlainCredentials(settings.queue_username, password)
        ssl_options = None
        if settings.queue_tls_enabled:
            context = ssl.create_default_context(cafile=settings.queue_tls_ca_path)
            context.check_hostname = True
            context.verify_mode = ssl.CERT_REQUIRED
            ssl_options = pika.SSLOptions(context, settings.queue_host)
        return pika.ConnectionParameters(
            host=settings.queue_host,
            port=settings.queue_port,
            virtual_host=settings.queue_vhost,
            credentials=credentials,
            ssl_options=ssl_options,
            socket_timeout=timeout or 5.0,
            stack_timeout=timeout or 5.0,
            connection_attempts=1,
            retry_delay=1,
            heartbeat=30,
        )

    def connect(self, *, timeout: float | None = None) -> None:
        self._connection = pika.BlockingConnection(self._parameters(timeout=timeout))
        self._channel = self._connection.channel()

    @property
    def channel(self):
        if self._channel is None:
            raise RuntimeError("RabbitMQ channel is not connected")
        return self._channel

    def close(self) -> None:
        connection = self._connection
        channel = self._channel
        self._channel = None
        self._connection = None
        if channel is not None and channel.is_open:
            try:
                channel.close()
            except Exception:
                pass
        if connection is not None and connection.is_open:
            try:
                connection.close()
            except Exception:
                pass

    def declare_topology(self) -> None:
        if not self.settings.queue_declare_topology:
            return
        settings = self.settings
        channel = self.channel
        channel.queue_declare(queue=settings.ingest_queue, durable=True)
        exchange = settings.ingest_exchange
        if exchange != "amq.topic":
            channel.exchange_declare(exchange=exchange, exchange_type="topic", durable=True)
        for binding_key in settings.ingest_binding_key_list:
            channel.queue_bind(
                queue=settings.ingest_queue,
                exchange=exchange,
                routing_key=binding_key,
            )
        channel.queue_declare(queue=settings.ingest_dlq, durable=True)
        channel.queue_declare(queue=settings.commands_queue, durable=True)
        for index, delay_s in enumerate(settings.retry_backoffs, start=1):
            retry_queue = f"{settings.retry_queue_prefix}.{index}"
            channel.queue_declare(
                queue=retry_queue,
                durable=True,
                arguments={
                    "x-message-ttl": int(delay_s * 1000),
                    "x-dead-letter-exchange": "",
                    "x-dead-letter-routing-key": settings.ingest_queue,
                },
            )
        logger.info(
            "queue topology declared",
            extra={
                "event": "queue_topology_declared",
                "ingest_queue": settings.ingest_queue,
                "dlq": settings.ingest_dlq,
                "commands_queue": settings.commands_queue,
                "exchange": exchange,
                "binding_keys": list(settings.ingest_binding_key_list),
            },
        )

    def _delivery_callback(self, callback):
        def _callback(ch, method, properties, body) -> None:
            headers = dict(properties.headers or {})
            delivery = Delivery(
                body=body,
                routing_key=method.routing_key,
                headers=headers,
                delivery_tag=method.delivery_tag,
                redelivered=bool(method.redelivered),
            )
            callback(delivery, self)

        return _callback

    def start_consuming(self, on_message, on_command=None) -> None:
        channel = self.channel
        channel.basic_qos(prefetch_count=self.settings.worker_prefetch)
        channel.basic_consume(
            queue=self.settings.ingest_queue,
            on_message_callback=self._delivery_callback(on_message),
            auto_ack=False,
        )
        if on_command is not None:
            channel.basic_consume(
                queue=self.settings.commands_queue,
                on_message_callback=self._delivery_callback(on_command),
                auto_ack=False,
            )

    def process_events(self, timeout: float = 1.0) -> None:
        if self._connection is not None and self._connection.is_open:
            self._connection.process_data_events(time_limit=timeout)

    def ack(self, delivery_tag: int | None) -> None:
        if delivery_tag is None:
            return
        self.channel.basic_ack(delivery_tag=delivery_tag)

    def nack(self, delivery_tag: int | None, *, requeue: bool = True) -> None:
        if delivery_tag is None:
            return
        self.channel.basic_nack(delivery_tag=delivery_tag, requeue=requeue)

    def publish_command_id(self, command_id: uuid.UUID) -> None:
        body = json.dumps({"command_id": str(command_id)}, separators=(",", ":")).encode("utf-8")
        self.channel.basic_publish(
            exchange="",
            routing_key=self.settings.commands_queue,
            body=body,
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
            ),
        )

    def _publish(self, routing_key: str, body: bytes, headers: dict[str, Any]) -> None:
        safe_headers = {
            key: (None if value is None else str(value))
            for key, value in headers.items()
            if isinstance(value, (str, int, float, bool)) or value is None
        }
        self.channel.basic_publish(
            exchange="",
            routing_key=routing_key,
            body=body,
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                headers=safe_headers,
            ),
        )

    def publish_retry(
        self,
        body: bytes,
        attempt: int,
        headers: dict[str, Any],
    ) -> None:
        backoffs = self.settings.retry_backoffs
        queue_index = max(1, min(attempt, len(backoffs)))
        retry_queue = f"{self.settings.retry_queue_prefix}.{queue_index}"
        self._publish(retry_queue, body, headers)

    def publish_dlq(self, body: bytes, headers: dict[str, Any]) -> None:
        self._publish(self.settings.ingest_dlq, body, headers)

    @staticmethod
    def queue_depth(settings: Settings, queue_name: str) -> int:
        transport = RabbitMQTransport(settings)
        try:
            transport.connect(timeout=settings.queue_health_timeout_s)
            declared = transport.channel.queue_declare(queue=queue_name, passive=True)
            return int(declared.method.message_count or 0)
        finally:
            transport.close()

    @staticmethod
    def check_health(settings: Settings) -> tuple[bool, str]:
        transport = RabbitMQTransport(settings)
        try:
            transport.connect(timeout=settings.queue_health_timeout_s)
            channel = transport.channel
            if not channel.is_open:
                return False, "queue channel is closed"
            return True, "ok"
        except (AMQPError, OSError, RuntimeError) as exc:
            logger.warning(
                "queue health check failed",
                extra={"event": "queue_health_failed", "error": sanitize_text(str(exc))[:200]},
            )
            return False, "unavailable"
        finally:
            transport.close()


class RabbitCommandPublisher:
    """Publishes command ids to dm.commands from the API process."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def publish_command(self, command_id: uuid.UUID) -> None:
        transport = RabbitMQTransport(self.settings)
        try:
            transport.connect(timeout=self.settings.queue_health_timeout_s)
            transport.publish_command_id(command_id)
        finally:
            transport.close()

    def close(self) -> None:
        return None
