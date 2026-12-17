#!/usr/bin/env python3
"""M1-US-01 smoke test: publish MQTT over TLS and confirm it lands in dm.ingest.

Uses only the Python standard library (TLS MQTT 3.1.1 client + management API).
Environment (from .env.local or the process environment; never committed):

    MQTT_HOST, MQTT_PORT, MQTT_CA_CERT, MQTT_CLIENT_ID,
    MQTT_USERNAME, MQTT_PASSWORD, MQTT_TOPIC
    RABBITMQ_MGMT_URL, RABBITMQ_MGMT_USER, RABBITMQ_MGMT_PASSWORD,
    RABBITMQ_QUEUE, RABBITMQ_VHOST

Usage:
    python3 scripts/mqtt_smoke.py [--env-file PATH] [--timeout SECONDS]
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import ssl
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env_file(path: Path, override: bool = False) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if override or key not in os.environ:
            os.environ[key] = value


def env(name: str, default: str | None = None) -> str:
    # .env.example uses SMOKE_* names so it can coexist with app/worker variables;
    # .env.local may use either the SMOKE_* or the short MQTT_*/RABBITMQ_* names.
    value = os.environ.get("SMOKE_" + name) or os.environ.get(name) or default
    if not value:
        sys.exit(
            f"ERROR: SMOKE_{name} or {name} is not set "
            "(copy .env.example to .env.local and fill it)"
        )
    return value


def enc_len(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n % 128
        n //= 128
        if n:
            b |= 0x80
        out.append(b)
        if not n:
            break
    return bytes(out)


def enc_str(s: str) -> bytes:
    b = s.encode()
    return struct.pack(">H", len(b)) + b


class MqttTlsClient:
    def __init__(
        self,
        host: str,
        port: int,
        ca_file: str,
        client_id: str,
        username: str,
        password: str,
    ):
        self.sock = socket.create_connection((host, port), timeout=10)
        ctx = ssl.create_default_context(cafile=ca_file)
        # The MagicBox certificate is issued for magicbox.local; verify it.
        self.sock = ctx.wrap_socket(self.sock, server_hostname=host)
        flags = 0xC2  # clean session + username + password
        vh = enc_str("MQTT") + bytes([4, flags]) + struct.pack(">H", 30)
        payload = enc_str(client_id) + enc_str(username) + enc_str(password)
        packet = b"\x10" + enc_len(len(vh) + len(payload)) + vh + payload
        self.sock.sendall(packet)
        self.sock.settimeout(5)
        data = self._read_packet()
        if data[0] != 0x20:
            raise RuntimeError(f"unexpected CONNACK packet 0x{data[0]:02x}")
        if len(data) < 3 or data[2] != 0:
            code = data[2] if len(data) >= 3 else "missing"
            raise RuntimeError(f"CONNECT rejected (return code {code})")
        self.pid = 1

    def _read_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("broker closed the connection")
            buf += chunk
        return buf

    def _read_packet(self) -> bytes:
        first = self._read_exact(1)[0]
        mult = 1
        length = 0
        while True:
            b = self._read_exact(1)[0]
            length += (b & 0x7F) * mult
            if not (b & 0x80):
                break
            mult *= 128
        payload = self._read_exact(length) if length else b""
        return bytes([first]) + payload

    def publish_qos1(self, topic: str, payload: bytes) -> bool:
        pid = self.pid
        self.pid = (self.pid % 65535) + 1
        vh = enc_str(topic) + struct.pack(">H", pid)
        packet = bytes([0x32]) + enc_len(len(vh) + len(payload)) + vh + payload
        self.sock.sendall(packet)
        response = self._read_packet()
        return response[0] == 0x40 and len(response) >= 3

    def disconnect(self) -> None:
        try:
            self.sock.sendall(b"\xe0\x00")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


def management_request(method: str, path: str, body: dict | None = None) -> tuple[int, object]:
    base = env("RABBITMQ_MGMT_URL").rstrip("/")
    vhost = urllib.parse.quote(env("RABBITMQ_VHOST", "/"), safe="")
    url = f"{base}{path.format(vhost=vhost)}"
    auth = base64.b64encode(
        f"{env('RABBITMQ_MGMT_USER')}:{env('RABBITMQ_MGMT_PASSWORD')}".encode()
    ).decode()
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Authorization": "Basic " + auth, "Content-Type": "application/json"},
        method=method,
    )
    context = (
        ssl.create_default_context(cafile=env("MQTT_CA_CERT"))
        if url.startswith("https://")
        else None
    )
    try:
        with urllib.request.urlopen(request, context=context, timeout=15) as response:
            raw = response.read()
            if not raw:
                return response.status, None
            try:
                return response.status, json.loads(raw)
            except Exception:
                return response.status, raw.decode(errors="replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(errors="replace")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--env-file", default=str(ROOT / ".env.local"))
    parser.add_argument("--timeout", type=int, default=15)
    args = parser.parse_args()
    load_env_file(Path(args.env_file))

    host = env("MQTT_HOST", "magicbox.local")
    port = int(env("MQTT_PORT", "8883"))
    ca_file = env("MQTT_CA_CERT")
    topic = env("MQTT_TOPIC", "dm/v1/test-device/up/heartbeat")
    queue = env("RABBITMQ_QUEUE", "dm.ingest")
    marker = f"smoke-{uuid.uuid4().hex[:12]}"
    message = {
        "spec_version": "1",
        "message_id": str(uuid.uuid4()),
        "type": "heartbeat",
        "device_id": "test-device",
        "sent_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "payload": {"smoke_marker": marker},
    }
    payload = json.dumps(message).encode()

    print(f"-> connecting to mqtts://{host}:{port} as {env('MQTT_USERNAME')}")
    client = MqttTlsClient(
        host,
        port,
        ca_file,
        env("MQTT_CLIENT_ID", "dm-test-device-cli"),
        env("MQTT_USERNAME"),
        env("MQTT_PASSWORD"),
    )
    try:
        if not client.publish_qos1(topic, payload):
            sys.exit("ERROR: broker did not acknowledge the QoS 1 publish")
    finally:
        client.disconnect()
    print(f"-> published QoS 1 message marker={marker} on {topic}")

    deadline = time.time() + args.timeout
    while time.time() < deadline:
        status, messages = management_request(
            "POST",
            "/api/queues/{vhost}/" + queue + "/get",
            {"count": 50, "ackmode": "ack_requeue_true", "encoding": "auto"},
        )
        if status == 200 and isinstance(messages, list):
            for item in messages:
                text = str(item.get("payload", ""))
                if marker in text:
                    routing_key = item.get("routing_key")
                    print(
                        f"OK: MQTT message reached queue {queue} "
                        f"(routing_key={routing_key}, marker={marker})"
                    )
                    return
            if messages:
                # Not ours; keep looking briefly, the queue may be busy.
                pass
        elif status in (401, 403):
            user = env("RABBITMQ_MGMT_USER")
            sys.exit(f"ERROR: management API denied access for {user} (HTTP {status})")
        time.sleep(1)
    sys.exit(
        f"ERROR: message marker {marker} not found in queue {queue} within {args.timeout}s "
        f"(management API status {status})"
    )


if __name__ == "__main__":
    main()
