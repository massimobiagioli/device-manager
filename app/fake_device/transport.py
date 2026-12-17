"""MQTT transport used by the fake-device (paho-mqtt 3.1.1)."""

from __future__ import annotations

import json
import queue
import threading
import time
from typing import Any, Protocol


class DeviceTransport(Protocol):
    def publish(self, topic: str, payload: dict[str, Any], qos: int = 1) -> None: ...

    def subscribe(self, topic_filter: str, qos: int = 1) -> None: ...

    def wait_for_message(
        self, topic_filter: str, *, timeout: float = 10.0
    ) -> dict[str, Any] | None: ...

    def close(self) -> None: ...


def topic_matches(topic_filter: str, topic: str) -> bool:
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


class PahoDeviceTransport:
    """Small synchronous publish/subscribe wrapper around paho-mqtt."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        tls_enabled: bool = False,
        ca_file: str | None = None,
        username: str = "",
        password: str = "",
        client_id: str = "",
        publish_timeout: float = 5.0,
    ) -> None:
        import paho.mqtt.client as mqtt

        self._publish_timeout = publish_timeout
        self._messages: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue()
        self._lock = threading.Lock()
        self._connected = threading.Event()
        self._connect_error: str | None = None
        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id or f"fake-device-{int(time.time() * 1000)}",
            protocol=mqtt.MQTTv311,
        )
        if username:
            self._client.username_pw_set(username, password)
        if tls_enabled:
            if ca_file:
                self._client.tls_set(ca_certs=ca_file)
            else:
                self._client.tls_set()
        self._client.on_message = self._on_message
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.connect(host, port, keepalive=30)
        self._client.loop_start()
        if not self._connected.wait(timeout=publish_timeout):
            raise RuntimeError(self._connect_error or "MQTT connection was not established")

    def _on_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        if getattr(reason_code, "value", reason_code) == 0:
            self._connect_error = None
            self._connected.set()
        else:
            self._connect_error = f"MQTT connect failed: {reason_code}"

    def _on_disconnect(
        self, client, userdata, disconnect_flags=None, reason_code=None, properties=None
    ) -> None:
        self._connected.clear()

    def _on_message(self, client, userdata, message) -> None:
        try:
            payload = json.loads(message.payload.decode("utf-8"))
        except UnicodeDecodeError, json.JSONDecodeError:
            return
        if isinstance(payload, dict):
            self._messages.put((message.topic, payload))

    def publish(self, topic: str, payload: dict[str, Any], qos: int = 1) -> None:
        data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        with self._lock:
            info = self._client.publish(topic, data, qos=qos, retain=False)
            if getattr(info, "rc", 0) != 0:
                raise RuntimeError(f"MQTT publish to {topic} failed: rc={info.rc}")
            info.wait_for_publish(timeout=self._publish_timeout)
            if not info.is_published():
                raise RuntimeError(f"MQTT publish to {topic} was not acknowledged")

    def subscribe(self, topic_filter: str, qos: int = 1) -> None:
        result, _mid = self._client.subscribe(topic_filter, qos=qos)
        if result != 0:
            raise RuntimeError(f"MQTT subscribe to {topic_filter} failed: {result}")

    def wait_for_message(
        self, topic_filter: str, *, timeout: float = 10.0
    ) -> dict[str, Any] | None:
        deadline = time.monotonic() + timeout
        pending: list[tuple[str, dict[str, Any]]] = []
        found: dict[str, Any] | None = None
        try:
            while time.monotonic() < deadline:
                remaining = max(0.05, deadline - time.monotonic())
                try:
                    topic, payload = self._messages.get(timeout=remaining)
                except queue.Empty:
                    break
                if topic_matches(topic_filter, topic):
                    found = payload
                    break
                pending.append((topic, payload))
        finally:
            for item in pending:
                self._messages.put(item)
        return found

    def close(self) -> None:
        try:
            self._client.disconnect()
            self._client.loop_stop()
        except Exception:
            pass
