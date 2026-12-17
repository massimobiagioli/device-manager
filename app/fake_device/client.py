"""Fake-device core: enroll, heartbeat, re-register and local test state."""

from __future__ import annotations

import json
import os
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
            robotfile_payload = self.robotfile.canonical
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
            "sent_at": self._now_iso(),
            "payload": {
                **({"name": self.name} if self.name else {}),
                "robotfile": descriptor.canonical,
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
