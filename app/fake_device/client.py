"""Fake-device core: enroll, heartbeat, re-register and local test state."""

from __future__ import annotations

import json
import os
import random
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.descriptor import RobotFile, parse_robotfile
from app.fake_device.guard import check_broker_target
from app.fake_device.transport import DeviceTransport
from app.messaging.envelope import (
    SPEC_VERSION,
    enroll_reply_topic,
    register_ack_topic,
)

STATE_VERSION = 1
DEFAULT_STATE_FILE = (
    os.environ.get("FAKE_DEV_STATE_FILE")
    or os.environ.get("FAKE_DEVICE_STATE_FILE")
    or str(Path.home() / ".local/share/fake-device/state.json")
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def new_hardware_uid() -> str:
    return f"fake-{uuid.uuid4().hex[:12]}"


@dataclass
class FakeDeviceState:
    """Local test-only state file content; the token never gets logged."""

    hardware_uid: str
    device_id: str | None = None
    device_token: str | None = None
    enrolled_at: str | None = None
    heartbeat_interval_s: int | None = None
    state_version: int = STATE_VERSION

    @classmethod
    def load(cls, path: str | Path) -> FakeDeviceState | None:
        file_path = Path(path)
        if not file_path.exists():
            return None
        data = json.loads(file_path.read_text(encoding="utf-8"))
        return cls(
            hardware_uid=data["hardware_uid"],
            device_id=data.get("device_id"),
            device_token=data.get("device_token"),
            enrolled_at=data.get("enrolled_at"),
            heartbeat_interval_s=data.get("heartbeat_interval_s"),
            state_version=int(data.get("state_version", STATE_VERSION)),
        )

    def save(self, path: str | Path) -> None:
        file_path = Path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = file_path.with_suffix(file_path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(asdict(self), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.chmod(temporary, 0o600)
        os.replace(temporary, file_path)

    def public_dict(self) -> dict[str, Any]:
        return {
            "hardware_uid": self.hardware_uid,
            "device_id": self.device_id,
            "enrolled_at": self.enrolled_at,
            "heartbeat_interval_s": self.heartbeat_interval_s,
        }


def build_enroll_payload(
    *,
    hardware_uid: str,
    robotfile: Any,
    name: str | None = None,
    message_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"hardware_uid": hardware_uid, "robotfile": robotfile}
    if name is not None:
        payload["name"] = name
    return {
        "spec_version": SPEC_VERSION,
        "message_id": message_id or str(uuid.uuid4()),
        "type": "enroll",
        "sent_at": _utc_now_iso(),
        "payload": payload,
    }


class FakeDeviceClient:
    """Device-side protocol client used by scenarios and integration tests."""

    def __init__(
        self,
        transport: DeviceTransport,
        robotfile: RobotFile,
        *,
        hardware_uid: str | None = None,
        state_file: str | Path = DEFAULT_STATE_FILE,
        name: str | None = None,
        timeout_s: float = 10.0,
        now_iso: Callable[[], str] = _utc_now_iso,
    ) -> None:
        self.transport = transport
        self.robotfile = robotfile
        self.state_file = Path(state_file)
        self.name = name
        self.timeout_s = timeout_s
        self._now_iso = now_iso
        self._processed_commands: set[str] = set()
        loaded = FakeDeviceState.load(self.state_file)
        resolved_uid = (
            hardware_uid or (loaded.hardware_uid if loaded else None) or new_hardware_uid()
        )
        if loaded is not None and loaded.hardware_uid != resolved_uid:
            loaded = None
        self.state = loaded or FakeDeviceState(hardware_uid=resolved_uid)

    @property
    def device_id(self) -> str | None:
        return self.state.device_id

    @property
    def hardware_uid(self) -> str:
        return self.state.hardware_uid

    def enroll(
        self,
        *,
        message_id: str | None = None,
        hardware_uid: str | None = None,
        robotfile_payload: Any | None = None,
    ) -> dict[str, Any]:
        target_uid = hardware_uid or self.state.hardware_uid
        if robotfile_payload is None:
            robotfile_payload = self.robotfile.raw_source
        topic = "dm/v1/enroll"
        reply_topic = enroll_reply_topic(target_uid)
        self.transport.subscribe(reply_topic, qos=1)
        envelope = build_enroll_payload(
            hardware_uid=target_uid,
            name=self.name,
            robotfile=robotfile_payload,
            message_id=message_id,
        )
        self.transport.publish(topic, envelope, qos=1)
        reply = self.transport.wait_for_message(reply_topic, timeout=self.timeout_s)
        if reply is None:
            raise TimeoutError(f"No enroll reply on {reply_topic} within {self.timeout_s}s")
        if reply.get("status") == "accepted":
            device_id = reply.get("device_id")
            token = reply.get("device_token")
            if not isinstance(device_id, str) or not isinstance(token, str):
                raise ValueError("Malformed accepted enroll_ack")
            self.state = FakeDeviceState(
                hardware_uid=target_uid,
                device_id=device_id,
                device_token=token,
                enrolled_at=self._now_iso(),
                heartbeat_interval_s=int(
                    reply.get("heartbeat_interval_s", self.robotfile.heartbeat_interval_s)
                ),
            )
            self.state.save(self.state_file)
            # Real devices subscribe to their downlink command topic after enrollment.
            self.subscribe_commands()
        return reply

    def enroll_raw(
        self,
        robotfile_payload: Any,
        *,
        hardware_uid: str | None = None,
        message_id: str | None = None,
    ) -> dict[str, Any]:
        """Send an arbitrary RobotFile payload (used by invalid-robotfile scenario)."""
        target_uid = hardware_uid or self.state.hardware_uid
        topic = "dm/v1/enroll"
        reply_topic = enroll_reply_topic(target_uid)
        self.transport.subscribe(reply_topic, qos=1)
        envelope = build_enroll_payload(
            hardware_uid=target_uid,
            name=self.name,
            robotfile=robotfile_payload,
            message_id=message_id,
        )
        self.transport.publish(topic, envelope, qos=1)
        reply = self.transport.wait_for_message(reply_topic, timeout=self.timeout_s)
        if reply is None:
            raise TimeoutError(f"No enroll reply on {reply_topic} within {self.timeout_s}s")
        return reply

    def send_heartbeat(self, *, uptime_s: int = 0) -> dict[str, Any]:
        if not self.state.device_id:
            raise RuntimeError("Device is not enrolled: no device_id in state file")
        envelope = {
            "spec_version": SPEC_VERSION,
            "message_id": str(uuid.uuid4()),
            "type": "heartbeat",
            "device_id": self.state.device_id,
            **self._token_field(),
            "sent_at": self._now_iso(),
            "payload": {
                "uptime_s": max(0, int(uptime_s)),
                "firmware_version": self.robotfile.firmware_version,
            },
        }
        self.transport.publish(f"dm/v1/{self.state.device_id}/up/heartbeat", envelope, qos=0)
        return envelope

    def re_register(self, robotfile: RobotFile | None = None) -> dict[str, Any]:
        if not self.state.device_id:
            raise RuntimeError("Device is not enrolled: no device_id in state file")
        descriptor = robotfile or self.robotfile
        reply_topic = register_ack_topic(self.state.device_id)
        self.transport.subscribe(reply_topic, qos=1)
        envelope = {
            "spec_version": SPEC_VERSION,
            "message_id": str(uuid.uuid4()),
            "type": "register",
            "device_id": self.state.device_id,
            **self._token_field(),
            "sent_at": self._now_iso(),
            "payload": {
                **({"name": self.name} if self.name else {}),
                "robotfile": descriptor.raw_source,
            },
        }
        self.transport.publish(f"dm/v1/{self.state.device_id}/up/register", envelope, qos=1)
        reply = self.transport.wait_for_message(reply_topic, timeout=self.timeout_s)
        if reply is None:
            raise TimeoutError(f"No register ack on {reply_topic} within {self.timeout_s}s")
        if reply.get("status") == "accepted":
            self.robotfile = descriptor
            self.state.heartbeat_interval_s = descriptor.heartbeat_interval_s
            self.state.save(self.state_file)
        return reply

    def _require_device_id(self) -> str:
        if not self.state.device_id:
            raise RuntimeError("Device is not enrolled: no device_id in state file")
        return self.state.device_id

    def _token_field(self) -> dict[str, Any]:
        if self.state.device_token:
            return {"device_token": self.state.device_token}
        return {}

    def rotate_token(self, new_token: str) -> None:
        """Update the local test state after an operator rotates the token."""
        self.state.device_token = new_token
        self.state.save(self.state_file)

    def send_channel_data(
        self,
        channel: str,
        payload: dict[str, Any],
        *,
        message_id: str | None = None,
        qos: int | None = None,
        publish: bool = True,
    ) -> dict[str, Any]:
        device_id = self._require_device_id()
        channel_def = self.robotfile.channel(channel)
        effective_qos = qos if qos is not None else (channel_def.qos if channel_def else 1)
        envelope = {
            "spec_version": SPEC_VERSION,
            "message_id": message_id or str(uuid.uuid4()),
            "type": "channel_data",
            "device_id": device_id,
            "channel": channel,
            **self._token_field(),
            "sent_at": self._now_iso(),
            "payload": payload,
        }
        if publish:
            self.transport.publish(
                f"dm/v1/{device_id}/up/channel/{channel}", envelope, qos=effective_qos
            )
        return envelope

    def send_channel_duplicate(
        self,
        channel: str,
        payload: dict[str, Any],
        *,
        message_id: str | None = None,
        qos: int | None = None,
    ) -> dict[str, Any]:
        fixed_id = message_id or str(uuid.uuid4())
        envelope = self.send_channel_data(channel, payload, message_id=fixed_id, qos=qos)
        self.send_channel_data(channel, payload, message_id=fixed_id, qos=qos)
        return envelope

    def generate_channel_payload(
        self, channel: str, *, rng: random.Random | None = None
    ) -> dict[str, Any]:
        generator = rng or random.Random(0)
        channel_def = self.robotfile.channel(channel)
        if channel_def is None:
            raise ValueError(f"Undeclared channel: {channel}")
        payload: dict[str, Any] = {}
        for field in channel_def.fields:
            if field.type == "boolean":
                payload[field.key] = bool(generator.getrandbits(1))
            elif field.type == "integer":
                low = int(field.min_value) if field.min_value is not None else 0
                high = int(field.max_value) if field.max_value is not None else low + 100
                payload[field.key] = generator.randint(low, high)
            elif field.type == "number":
                low = float(field.min_value) if field.min_value is not None else 0.0
                high = float(field.max_value) if field.max_value is not None else low + 100.0
                value = low + (high - low) * generator.random()
                payload[field.key] = round(value, 3)
            elif field.type == "enum":
                payload[field.key] = generator.choice(list(field.values))
            else:
                low_len = field.min_length if field.min_length is not None else 1
                high_len = field.max_length if field.max_length is not None else max(low_len, 8)
                length = generator.randint(low_len, min(high_len, max(low_len, 12)))
                alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
                payload[field.key] = "".join(generator.choice(alphabet) for _ in range(length))
        return payload

    def send_simulated_channels(
        self,
        *,
        channels: list[str] | None = None,
        seed: int = 0,
    ) -> list[dict[str, Any]]:
        rng = random.Random(seed)
        selected = channels or [channel.name for channel in self.robotfile.channels]
        sent: list[dict[str, Any]] = []
        for channel_name in selected:
            payload = self.generate_channel_payload(channel_name, rng=rng)
            sent.append(self.send_channel_data(channel_name, payload))
        return sent

    def run_lossy_channels(
        self,
        *,
        count: int = 6,
        seed: int = 0,
        drop_rate: float = 0.34,
        delay_rate: float = 0.34,
        delay_s: float = 0.01,
        channels: list[str] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> dict[str, int]:
        rng = random.Random(seed)
        selected = channels or [channel.name for channel in self.robotfile.channels]
        sent = dropped = delayed = 0
        for index in range(count):
            channel_name = selected[index % len(selected)]
            payload = self.generate_channel_payload(channel_name, rng=rng)
            roll = rng.random()
            if roll < drop_rate:
                dropped += 1
                continue
            if roll < drop_rate + delay_rate:
                delayed += 1
                sleep_fn(delay_s)
            self.send_channel_data(channel_name, payload)
            sent += 1
        return {"sent": sent, "dropped": dropped, "delayed": delayed}

    def run_duplicate_channel(self, *, channel: str | None = None, seed: int = 0) -> dict[str, Any]:
        channel_name = channel or self.robotfile.channels[0].name
        payload = self.generate_channel_payload(channel_name, rng=random.Random(seed))
        envelope = self.send_channel_duplicate(channel_name, payload)
        return {
            "channel": channel_name,
            "message_id": envelope["message_id"],
            "payload": payload,
            "sent": 2,
        }

    def command_topic(self) -> str:
        return f"dm/v1/{self._require_device_id()}/down/command"

    def subscribe_commands(self) -> None:
        self.transport.subscribe(self.command_topic(), qos=1)

    def send_command_ack(
        self,
        command_id: str,
        status: str,
        *,
        reason: str | None = None,
    ) -> dict[str, Any]:
        device_id = self._require_device_id()
        payload: dict[str, Any] = {"command_id": str(command_id), "status": status}
        if reason is not None:
            payload["reason"] = reason
        envelope = {
            "spec_version": SPEC_VERSION,
            "message_id": str(uuid.uuid4()),
            "type": "command_ack",
            "device_id": device_id,
            **self._token_field(),
            "sent_at": self._now_iso(),
            "payload": payload,
        }
        self.transport.publish(f"dm/v1/{device_id}/up/command-ack", envelope, qos=1)
        return envelope

    def send_command_result(
        self,
        command_id: str,
        status: str,
        *,
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        device_id = self._require_device_id()
        payload: dict[str, Any] = {"command_id": str(command_id), "status": status}
        if result is not None:
            payload["result"] = result
        if error is not None:
            payload["error"] = error
        envelope = {
            "spec_version": SPEC_VERSION,
            "message_id": str(uuid.uuid4()),
            "type": "command_result",
            "device_id": device_id,
            **self._token_field(),
            "sent_at": self._now_iso(),
            "payload": payload,
        }
        self.transport.publish(f"dm/v1/{device_id}/up/command-result", envelope, qos=1)
        return envelope

    def handle_command(
        self,
        command: dict[str, Any],
        *,
        behavior: str = "normal",
        delay_s: float = 0.0,
        result: dict[str, Any] | None = None,
        error: str | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> dict[str, Any]:
        command_id = str(command.get("command_id", ""))
        if not command_id:
            return {"status": "rejected", "reason": "missing command_id"}
        if command_id in self._processed_commands:
            return {
                "status": "duplicate",
                "command_id": command_id,
                "executed": False,
            }
        self._processed_commands.add(command_id)
        command_name = command.get("name")
        if not isinstance(command_name, str) or self.robotfile.command(command_name) is None:
            self.send_command_ack(command_id, "rejected", reason="unknown command")
            return {"status": "rejected", "command_id": command_id, "executed": False}
        normalized_behavior = {
            "command-fail": "fail",
            "command-timeout": "silence",
            "timeout": "silence",
        }.get(behavior, behavior)
        if delay_s > 0:
            sleep_fn(delay_s)
        if normalized_behavior == "silence":
            return {"status": "silent", "command_id": command_id, "executed": True}
        if normalized_behavior == "reject":
            self.send_command_ack(command_id, "rejected", reason=error or "simulated rejection")
            return {"status": "rejected", "command_id": command_id, "executed": True}
        self.send_command_ack(command_id, "accepted")
        if normalized_behavior == "fail":
            self.send_command_result(
                command_id,
                "failed",
                result=result or {},
                error=error or "simulated command failure",
            )
            return {"status": "failed", "command_id": command_id, "executed": True}
        self.send_command_result(
            command_id,
            "succeeded",
            result=result if result is not None else {"ok": True},
        )
        return {"status": "succeeded", "command_id": command_id, "executed": True}

    def handle_pending_commands(
        self,
        *,
        behavior: str = "normal",
        delay_s: float = 0.0,
        result: dict[str, Any] | None = None,
        error: str | None = None,
        timeout: float = 0.05,
        max_messages: int = 10,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> list[dict[str, Any]]:
        self.subscribe_commands()
        handled: list[dict[str, Any]] = []
        topic = self.command_topic()
        for _ in range(max_messages):
            message = self.transport.wait_for_message(topic, timeout=timeout)
            if message is None:
                break
            outcome = self.handle_command(
                message,
                behavior=behavior,
                delay_s=delay_s,
                result=result,
                error=error,
                sleep_fn=sleep_fn,
            )
            outcome["command"] = message
            handled.append(outcome)
        return handled

    def send_heartbeats(
        self,
        *,
        count: int | None = None,
        interval_s: float | None = None,
        duration_s: float | None = None,
        stop_event=None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> int:
        interval = float(
            interval_s if interval_s is not None else self.robotfile.heartbeat_interval_s
        )
        started = time.monotonic()
        sent = 0
        uptime = 0
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            if count is not None and sent >= count:
                break
            if duration_s is not None and time.monotonic() - started >= duration_s:
                break
            self.send_heartbeat(uptime_s=uptime)
            sent += 1
            uptime += int(interval)
            if count is not None and sent >= count:
                break
            if duration_s is not None and time.monotonic() - started >= duration_s:
                break
            sleep_fn(interval)
        return sent


def parse_robotfile_file(path: str | Path) -> RobotFile:
    return parse_robotfile(Path(path).read_text(encoding="utf-8"))


def run_offline_scenario(
    client: FakeDeviceClient,
    *,
    offline_seconds: float = 70.0,
    heartbeat_count: int | None = 1,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Enroll if needed, heartbeat, stop heartbeats for offline_seconds, resume."""
    if not client.device_id:
        reply = client.enroll()
        if reply.get("status") != "accepted":
            return reply
    client.send_heartbeat(uptime_s=0)
    sleep_fn(offline_seconds)
    client.send_heartbeat(uptime_s=int(offline_seconds))
    if heartbeat_count is None or heartbeat_count > 1:
        remaining = None if heartbeat_count is None else heartbeat_count - 1
        client.send_heartbeats(count=remaining)
    return {"status": "offline-scenario-complete", "device_id": client.device_id}


__all__ = [
    "DEFAULT_STATE_FILE",
    "FakeDeviceClient",
    "FakeDeviceState",
    "build_enroll_payload",
    "check_broker_target",
    "new_hardware_uid",
    "parse_robotfile_file",
    "run_offline_scenario",
]
