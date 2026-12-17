"""Shared test helpers: clock, in-memory queue/broker and envelope builders."""

from __future__ import annotations

import json
import queue
import uuid
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from app.config import Settings
from app.messaging.rabbitmq import Delivery


class FakeClock:
    def __init__(self, current: datetime | None = None) -> None:
        self.current = current or datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> datetime:
        self.current = self.current + timedelta(seconds=seconds)
        return self.current


class RecordingPublisher:
    def __init__(self) -> None:
        self.published: list[tuple[str, dict[str, Any], int]] = []
        self.closed = False

    def publish(self, topic: str, payload: dict[str, Any], qos: int = 1) -> None:
        self.published.append((topic, payload, qos))

    def close(self) -> None:
        self.closed = True


class MemoryQueue:
    """Durable-queue semantics in memory, with manual ack/retry/DLQ tracking."""

    def __init__(self, settings: Settings, clock: Callable[[], datetime]) -> None:
        self.settings = settings
        self.clock = clock
        self.ready: deque[Delivery] = deque()
        self.retry_scheduled: list[tuple[datetime, Delivery]] = []
        self.dlq: list[Delivery] = []
        self.acked: list[int | None] = []
        self.events: list[tuple[str, Any]] = []
        self._tag = 0

    def _next_tag(self) -> int:
        self._tag += 1
        return self._tag

    def ack(self, delivery_tag: int | None) -> None:
        self.acked.append(delivery_tag)
        self.events.append(("ack", delivery_tag))

    def publish_retry(
        self,
        body: bytes,
        attempt: int,
        headers: dict[str, Any],
    ) -> None:
        backoffs = self.settings.retry_backoffs
        delay = backoffs[max(0, min(attempt, len(backoffs)) - 1)]
        available = self.clock() + timedelta(seconds=delay)
        delivery = Delivery(
            body=body,
            routing_key=str(headers.get("x-dm-original-topic", "")),
            headers=dict(headers),
            delivery_tag=self._next_tag(),
            redelivered=True,
        )
        self.retry_scheduled.append((available, delivery))
        self.events.append(("retry", attempt))

    def publish_dlq(self, body: bytes, headers: dict[str, Any]) -> None:
        delivery = Delivery(
            body=body,
            routing_key=str(headers.get("x-dm-original-topic", "")),
            headers=dict(headers),
            delivery_tag=self._next_tag(),
        )
        self.dlq.append(delivery)
        self.events.append(("dlq", len(self.dlq)))

    def enqueue_raw(
        self,
        body: bytes | str,
        routing_key: str,
        headers: dict[str, Any] | None = None,
    ) -> Delivery:
        raw = body.encode("utf-8") if isinstance(body, str) else body
        delivery = Delivery(
            body=raw,
            routing_key=routing_key,
            headers=dict(headers or {}),
            delivery_tag=self._next_tag(),
        )
        self.ready.append(delivery)
        return delivery

    def enqueue_topic(
        self,
        topic: str,
        payload: dict[str, Any],
        headers: dict[str, Any] | None = None,
    ) -> Delivery:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return self.enqueue_raw(body, topic.replace("/", "."), headers)

    def enqueue_envelope(
        self,
        topic: str,
        envelope: dict[str, Any],
        headers: dict[str, Any] | None = None,
    ) -> Delivery:
        return self.enqueue_topic(topic, envelope, headers)

    def deliver_one(self, worker) -> bool:
        if not self.ready:
            return False
        delivery = self.ready.popleft()
        worker.process_delivery(delivery, self)
        return True

    def drain(self, worker) -> int:
        processed = 0
        while self.ready:
            self.deliver_one(worker)
            processed += 1
        return processed

    def promote_retries(self) -> int:
        current = self.clock()
        remaining: list[tuple[datetime, Delivery]] = []
        promoted = 0
        for available, delivery in self.retry_scheduled:
            if available <= current:
                self.ready.append(delivery)
                promoted += 1
            else:
                remaining.append((available, delivery))
        self.retry_scheduled = remaining
        return promoted


def mqtt_topic_matches(topic_filter: str, topic: str) -> bool:
    filter_parts = topic_filter.strip("/").split("/")
    topic_parts = topic.strip("/").split("/")
    for index, part in enumerate(filter_parts):
        if part == "#":
            return True
        if index >= len(topic_parts):
            return False
        if part != "+" and part != topic_parts[index]:
            return False
    return len(filter_parts) == len(topic_parts)


class InMemoryMqttBroker:
    """Synchronous MQTT broker routing device uplinks into MemoryQueue."""

    def __init__(self, memory_queue: MemoryQueue, worker) -> None:
        self.queue = memory_queue
        self.worker = worker
        self.subscriptions: list[tuple[str, Callable[[str, dict], None]]] = []
        self.published_by_server: list[tuple[str, dict, int]] = []

    def subscribe(self, topic_filter: str, callback: Callable[[str, dict], None]) -> None:
        self.subscriptions.append((topic_filter, callback))

    def publish_server(self, topic: str, payload: dict[str, Any], qos: int = 1) -> None:
        self.published_by_server.append((topic, payload, qos))
        for topic_filter, callback in list(self.subscriptions):
            if mqtt_topic_matches(topic_filter, topic):
                callback(topic, payload)

    def publish_device(self, topic: str, payload: dict[str, Any], qos: int = 1) -> None:
        self.queue.enqueue_topic(topic, payload)
        self.queue.drain(self.worker)


class MemoryDeviceTransport:
    """DeviceTransport routed through InMemoryMqttBroker (synchronous tests)."""

    def __init__(self, broker: InMemoryMqttBroker) -> None:
        self.broker = broker
        self._messages: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue()
        self._subscribed: set[str] = set()

    def publish(self, topic: str, payload: dict[str, Any], qos: int = 1) -> None:
        self.broker.publish_device(topic, payload, qos=qos)

    def subscribe(self, topic_filter: str, qos: int = 1) -> None:
        if topic_filter in self._subscribed:
            return
        self._subscribed.add(topic_filter)

        def _callback(topic: str, payload: dict[str, Any]) -> None:
            self._messages.put((topic, payload))

        self.broker.subscribe(topic_filter, _callback)

    def wait_for_message(
        self, topic_filter: str, *, timeout: float = 10.0
    ) -> dict[str, Any] | None:
        pending: list[tuple[str, dict[str, Any]]] = []
        found: dict[str, Any] | None = None
        while True:
            try:
                topic, payload = self._messages.get_nowait()
            except queue.Empty:
                break
            if mqtt_topic_matches(topic_filter, topic):
                found = payload
                break
            pending.append((topic, payload))
        for item in pending:
            self._messages.put(item)
        return found

    def close(self) -> None:
        pass


class MemoryCommandQueue:
    """In-memory dm.commands queue with manual ack/nack/requeue semantics."""

    def __init__(self, settings: Settings, clock: Callable[[], datetime]) -> None:
        self.settings = settings
        self.clock = clock
        self.ready: deque[Delivery] = deque()
        self.acked: list[int | None] = []
        self.nacked: list[tuple[int | None, bool]] = []
        self._tag = 0
        self._active: dict[int, Delivery] = {}

    def _next_tag(self) -> int:
        self._tag += 1
        return self._tag

    def enqueue_command(self, command_id: uuid.UUID | str) -> Delivery:
        body = json.dumps({"command_id": str(command_id)}, separators=(",", ":")).encode("utf-8")
        delivery = Delivery(
            body=body,
            routing_key=self.settings.commands_queue,
            headers={},
            delivery_tag=self._next_tag(),
        )
        self.ready.append(delivery)
        return delivery

    def ack(self, delivery_tag: int | None) -> None:
        self.acked.append(delivery_tag)
        if delivery_tag is not None:
            self._active.pop(delivery_tag, None)

    def nack(self, delivery_tag: int | None, *, requeue: bool = True) -> None:
        self.nacked.append((delivery_tag, requeue))
        if delivery_tag is None:
            return
        delivery = self._active.pop(delivery_tag, None)
        if delivery is None:
            return
        if requeue:
            delivery.redelivered = True
            self.ready.append(delivery)

    def deliver_one(self, dispatcher) -> bool:
        if not self.ready:
            return False
        delivery = self.ready.popleft()
        if delivery.delivery_tag is not None:
            self._active[delivery.delivery_tag] = delivery
        dispatcher.process_delivery(delivery, self)
        return True

    def drain(self, dispatcher) -> int:
        processed = 0
        while self.ready:
            self.deliver_one(dispatcher)
            processed += 1
        return processed


class MemoryCommandPublisher:
    """API-side command publisher that writes command_id messages to MemoryCommandQueue."""

    def __init__(self, queue: MemoryCommandQueue) -> None:
        self.queue = queue
        self.fail_next = False
        self.closed = False

    def publish_command(self, command_id: uuid.UUID) -> None:
        if self.fail_next:
            raise RuntimeError("command queue unavailable")
        self.queue.enqueue_command(command_id)

    def close(self) -> None:
        self.closed = True


class BusPublisher:
    def __init__(self, broker: InMemoryMqttBroker) -> None:
        self.broker = broker
        self.closed = False

    def publish(self, topic: str, payload: dict[str, Any], qos: int = 1) -> None:
        self.broker.publish_server(topic, payload, qos=qos)

    def close(self) -> None:
        self.closed = True


def utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def enroll_envelope(
    hardware_uid: str,
    robotfile: Any,
    *,
    message_id: str | None = None,
    name: str | None = "Greenhouse thermostat",
    sent_at: datetime | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"hardware_uid": hardware_uid, "robotfile": robotfile}
    if name is not None:
        payload["name"] = name
    return {
        "spec_version": "1",
        "message_id": message_id or str(uuid.uuid4()),
        "type": "enroll",
        "sent_at": utc_iso(sent_at or datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)),
        "payload": payload,
    }


def heartbeat_envelope(
    device_id: str | uuid.UUID,
    *,
    message_id: str | None = None,
    sent_at: datetime | None = None,
    firmware_version: str = "1.0.0",
    uptime_s: int = 10,
    device_token: str | None = None,
) -> dict[str, Any]:
    return {
        "spec_version": "1",
        "message_id": message_id or str(uuid.uuid4()),
        "type": "heartbeat",
        "device_id": str(device_id),
        **({"device_token": device_token} if device_token else {}),
        "sent_at": utc_iso(sent_at or datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)),
        "payload": {"uptime_s": uptime_s, "firmware_version": firmware_version},
    }


def register_envelope(
    device_id: str | uuid.UUID,
    robotfile: Any,
    *,
    message_id: str | None = None,
    sent_at: datetime | None = None,
    name: str | None = None,
    device_token: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"robotfile": robotfile}
    if name is not None:
        payload["name"] = name
    return {
        "spec_version": "1",
        "message_id": message_id or str(uuid.uuid4()),
        "type": "register",
        "device_id": str(device_id),
        **({"device_token": device_token} if device_token else {}),
        "sent_at": utc_iso(sent_at or datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)),
        "payload": payload,
    }
