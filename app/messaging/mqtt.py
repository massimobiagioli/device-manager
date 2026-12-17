"""MQTT publisher used by the worker for enrollment/registration replies."""

from __future__ import annotations

import json
import threading
from typing import Any, Protocol

from app.config import Settings
from app.logging import get_logger

logger = get_logger(__name__)


class MqttPublisher(Protocol):
    def publish(self, topic: str, payload: dict[str, Any], qos: int = 1) -> None: ...

    def close(self) -> None: ...


class PahoMqttPublisher:
    """Paho MQTT 3.1.1 publisher with TLS and credential support."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: Any | None = None
        self._lock = threading.Lock()

    def _ensure_connected(self) -> Any:
        if self._client is not None and self._client.is_connected():
            return self._client
        import paho.mqtt.client as mqtt

        settings = self._settings
        password = settings.mqtt_password.get_secret_value()
        if not settings.mqtt_username or not password:
            raise RuntimeError("MQTT publisher credentials are not configured")
        if settings.mqtt_requires_tls and not settings.mqtt_tls_enabled:
            raise RuntimeError("MQTT TLS is required for non-local brokers")
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=settings.mqtt_client_id,
            protocol=mqtt.MQTTv311,
        )
        client.username_pw_set(settings.mqtt_username, password)
        if settings.mqtt_tls_enabled:
            client.tls_set(ca_certs=settings.mqtt_tls_ca_path)
        client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=30)
        client.loop_start()
        self._client = client
        return client

    def publish(self, topic: str, payload: dict[str, Any], qos: int = 1) -> None:
        data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        with self._lock:
            try:
                client = self._ensure_connected()
                info = client.publish(topic, data, qos=qos, retain=False)
                info.wait_for_publish(timeout=self._settings.mqtt_publish_timeout_s)
                if not info.is_published():
                    raise RuntimeError("MQTT publish was not acknowledged")
            except Exception:
                self.close()
                raise
        logger.info(
            "mqtt message published",
            extra={"event": "mqtt_publish", "topic": topic, "qos": qos},
        )

    def close(self) -> None:
        client = self._client
        self._client = None
        if client is not None:
            try:
                client.disconnect()
                client.loop_stop()
            except Exception:
                logger.debug("error while closing MQTT client", exc_info=True)
