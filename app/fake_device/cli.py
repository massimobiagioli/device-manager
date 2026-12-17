"""Command-line interface for the fake-device scenarios."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

from app.descriptor import RobotFileError, parse_robotfile
from app.fake_device.client import (
    DEFAULT_STATE_FILE,
    FakeDeviceClient,
    parse_robotfile_file,
    run_offline_scenario,
)
from app.fake_device.guard import BrokerGuardError, check_broker_target
from app.fake_device.transport import PahoDeviceTransport

BROKEN_ROBOTFILE = """robotfile: "1"
name: broken-robotfile
hardware: not-a-board
firmware_version: "not-semver"
heartbeat_interval_s: 1
channels: []
commands: []
"""

# Used only to construct a local client for the invalid-robotfile scenario;
# the raw BROKEN_ROBOTFILE (or --robotfile content) is what gets published.
FALLBACK_ROBOTFILE = """robotfile: "1"
name: fallback-device
hardware: esp32
firmware_version: "1.0.0"
heartbeat_interval_s: 30
channels:
  - name: telemetry
    direction: uplink
    qos: 1
    fields:
      - key: temperature
        type: number
        required: true
commands:
  - name: set_relay
    timeout_s: 10
    params:
      - name: on
        type: boolean
        required: true
"""


def _common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--robotfile", required=True, help="Path to RobotFile YAML")
    parser.add_argument("--hardware-uid", default=None)
    parser.add_argument("--state-file", default=DEFAULT_STATE_FILE)
    parser.add_argument(
        "--host",
        default=os.environ.get("FAKE_DEVICE_MQTT_HOST")
        or os.environ.get("MQTT_HOST")
        or "magicbox.local",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("FAKE_DEVICE_MQTT_PORT") or os.environ.get("MQTT_PORT") or 8883),
    )
    parser.add_argument(
        "--no-tls",
        action="store_true",
        help="Disable TLS (allowed only for localhost test brokers)",
    )
    parser.add_argument(
        "--ca-file",
        default=os.environ.get("FAKE_DEVICE_MQTT_CA_FILE")
        or os.environ.get("FAKE_DEVICE_MQTT_TLS_CA_PATH")
        or os.environ.get("MQTT_CA_CERT")
        or os.environ.get("MQTT_TLS_CA_PATH"),
    )
    parser.add_argument("--vhost", default=None)
    parser.add_argument("--allow-test-broker", action="store_true")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--name", default=None)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.fake_device",
        description="Device Manager fake-device for M1 lifecycle testing.",
    )
    subparsers = parser.add_subparsers(dest="scenario", required=True)

    normal = subparsers.add_parser("normal", help="Enroll if needed and send heartbeats")
    _common_options(normal)
    normal.add_argument("--heartbeat-count", type=int, default=None)
    normal.add_argument("--duration", type=float, default=None)
    normal.add_argument("--speed", type=float, default=1.0)
    normal.add_argument("--force-enroll", action="store_true")

    offline = subparsers.add_parser("offline", help="Stop heartbeats for a while, then resume")
    _common_options(offline)
    offline.add_argument("--offline-seconds", type=float, default=70.0)
    offline.add_argument("--heartbeat-count", type=int, default=2)

    invalid = subparsers.add_parser("invalid-robotfile", help="Send a broken descriptor")
    _common_options(invalid)
    invalid.add_argument(
        "--broken-file",
        action="store_true",
        help="Ignore --robotfile and send the built-in broken descriptor",
    )

    reregister = subparsers.add_parser("re-register", help="Send register with a new RobotFile")
    _common_options(reregister)
    return parser


def _credentials(args: argparse.Namespace, *, enroll: bool = False) -> tuple[str, str, str]:
    if enroll:
        username = (
            os.environ.get("MQTT_ENROLL_USERNAME")
            or os.environ.get("FAKE_DEVICE_MQTT_USERNAME")
            or os.environ.get("TEST_MQTT_USERNAME")
            or ""
        )
        password = (
            os.environ.get("MQTT_ENROLL_PASSWORD")
            or os.environ.get("FAKE_DEVICE_MQTT_PASSWORD")
            or os.environ.get("TEST_MQTT_PASSWORD")
            or ""
        )
    else:
        username = (
            os.environ.get("FAKE_DEVICE_MQTT_USERNAME")
            or os.environ.get("MQTT_ENROLL_USERNAME")
            or os.environ.get("TEST_MQTT_USERNAME")
            or ""
        )
        password = (
            os.environ.get("FAKE_DEVICE_MQTT_PASSWORD")
            or os.environ.get("MQTT_ENROLL_PASSWORD")
            or os.environ.get("TEST_MQTT_PASSWORD")
            or ""
        )
    vhost = (
        args.vhost
        or os.environ.get("FAKE_DEVICE_MQTT_VHOST")
        or os.environ.get("RABBITMQ_VHOST")
        or "/"
    )
    return username, password, vhost


def _has_separate_enroll_credentials() -> bool:
    enroll_user = os.environ.get("MQTT_ENROLL_USERNAME") or ""
    device_user = (
        os.environ.get("FAKE_DEVICE_MQTT_USERNAME") or os.environ.get("MQTT_ENROLL_USERNAME") or ""
    )
    enroll_pass = os.environ.get("MQTT_ENROLL_PASSWORD") or ""
    device_pass = (
        os.environ.get("FAKE_DEVICE_MQTT_PASSWORD") or os.environ.get("MQTT_ENROLL_PASSWORD") or ""
    )
    return bool(enroll_user) and (enroll_user != device_user or enroll_pass != device_pass)


def _build_transport(
    args: argparse.Namespace, client_id: str, *, enroll: bool = False
) -> PahoDeviceTransport:
    if enroll:
        client_id = f"{client_id}-enroll"
    username, password, vhost = _credentials(args, enroll=enroll)
    if args.no_tls and args.host.lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise BrokerGuardError("Refusing plaintext MQTT for a non-local broker")
    check_broker_target(
        host=args.host,
        port=args.port,
        username=username,
        password=password,
        vhost=vhost,
        allow_test_broker=args.allow_test_broker,
    )
    return PahoDeviceTransport(
        host=args.host,
        port=args.port,
        tls_enabled=not args.no_tls,
        ca_file=args.ca_file,
        username=username,
        password=password,
        client_id=client_id,
        publish_timeout=args.timeout,
    )


def _safe_reply(reply: dict[str, Any]) -> dict[str, Any]:
    """Return a printable reply summary without ever including the device token."""
    cleaned = dict(reply)
    cleaned.pop("device_token", None)
    return cleaned


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.scenario == "invalid-robotfile":
            raw = (
                BROKEN_ROBOTFILE
                if args.broken_file
                else Path(args.robotfile).read_text(encoding="utf-8")
            )
            # Use a dummy valid descriptor for client construction only; raw payload is sent.
            fallback = parse_robotfile(FALLBACK_ROBOTFILE)
            client = FakeDeviceClient(
                transport=None,  # type: ignore[arg-type]
                robotfile=fallback,
                hardware_uid=args.hardware_uid,
                state_file=args.state_file,
                timeout_s=args.timeout,
            )
            transport = _build_transport(args, client.hardware_uid, enroll=True)
            client.transport = transport
            try:
                reply = client.enroll_raw(raw, hardware_uid=client.hardware_uid)
                print(json.dumps(_safe_reply(reply), sort_keys=True))
            finally:
                transport.close()
            return 0 if reply.get("status") == "accepted" else 2

        robotfile = parse_robotfile_file(args.robotfile)
        client = FakeDeviceClient(
            transport=None,  # type: ignore[arg-type]
            robotfile=robotfile,
            hardware_uid=args.hardware_uid,
            state_file=args.state_file,
            name=args.name,
            timeout_s=args.timeout,
        )
        transport = _build_transport(args, client.device_id or client.hardware_uid)
        client.transport = transport
        try:
            if args.scenario == "re-register":
                if not client.device_id:
                    raise SystemExit("State file has no enrolled device_id; enroll first")
                reply = client.re_register(robotfile)
                print(json.dumps(_safe_reply(reply), sort_keys=True))
                return 0

            if args.scenario == "normal":
                if args.force_enroll or not client.device_id:
                    device_transport = transport
                    enroll_transport = None
                    if _has_separate_enroll_credentials():
                        enroll_transport = _build_transport(
                            args,
                            client.device_id or client.hardware_uid,
                            enroll=True,
                        )
                        client.transport = enroll_transport
                    try:
                        reply = client.enroll()
                    finally:
                        if enroll_transport is not None:
                            enroll_transport.close()
                            client.transport = device_transport
                    if reply.get("status") != "accepted":
                        print(json.dumps(_safe_reply(reply), sort_keys=True))
                        return 2
                    print(
                        json.dumps(
                            {"status": "enrolled", **client.state.public_dict()},
                            sort_keys=True,
                        )
                    )
                speed = max(0.01, args.speed)
                interval = max(0.01, robotfile.heartbeat_interval_s / speed)
                stop = threading.Event()
                try:
                    client.send_heartbeats(
                        count=args.heartbeat_count,
                        interval_s=interval,
                        duration_s=args.duration,
                        stop_event=stop,
                    )
                except KeyboardInterrupt:
                    stop.set()
                print(
                    json.dumps(
                        {"status": "ok", **client.state.public_dict()},
                        sort_keys=True,
                    )
                )
                return 0

            if args.scenario == "offline":
                if not client.device_id and _has_separate_enroll_credentials():
                    device_transport = transport
                    enroll_transport = _build_transport(args, client.hardware_uid, enroll=True)
                    client.transport = enroll_transport
                    try:
                        reply = client.enroll()
                    finally:
                        enroll_transport.close()
                        client.transport = device_transport
                    if reply.get("status") != "accepted":
                        print(json.dumps(_safe_reply(reply), sort_keys=True))
                        return 2
                result = run_offline_scenario(
                    client,
                    offline_seconds=args.offline_seconds,
                    heartbeat_count=args.heartbeat_count,
                )
                print(json.dumps(_safe_reply(result), sort_keys=True))
                return 0
        finally:
            transport.close()
    except (BrokerGuardError, RobotFileError, TimeoutError, OSError) as exc:
        print(f"fake-device error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
