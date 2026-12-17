"""Command-line interface for the fake-device scenarios."""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import threading
import time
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
from app.fake_device.soak import run_soak_clients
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

    normal = subparsers.add_parser(
        "normal", help="Enroll if needed, send heartbeats/channel data and answer commands"
    )
    _common_options(normal)
    normal.add_argument("--heartbeat-count", type=int, default=None)
    normal.add_argument("--channel-interval", type=float, default=5.0)
    normal.add_argument("--channel-count", type=int, default=0)
    normal.add_argument("--duration", type=float, default=None)
    normal.add_argument("--speed", type=float, default=1.0)
    normal.add_argument("--seed", type=int, default=0)
    normal.add_argument(
        "--command-behavior",
        choices=["normal", "fail", "reject", "silence"],
        default="normal",
    )
    normal.add_argument("--command-delay", type=float, default=0.0)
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

    lossy = subparsers.add_parser(
        "lossy", help="Send channel data dropping/delaying a deterministic subset"
    )
    _common_options(lossy)
    lossy.add_argument("--count", type=int, default=6)
    lossy.add_argument("--seed", type=int, default=0)
    lossy.add_argument("--drop-rate", type=float, default=0.34)
    lossy.add_argument("--delay-rate", type=float, default=0.34)
    lossy.add_argument("--delay-seconds", type=float, default=0.05)

    duplicate = subparsers.add_parser("duplicate", help="Publish the same channel message_id twice")
    _common_options(duplicate)
    duplicate.add_argument("--channel", default=None)
    duplicate.add_argument("--seed", type=int, default=0)

    for name, help_text in (
        ("command-fail", "Answer commands with a failed result"),
        ("command-timeout", "Ignore commands so they time out"),
    ):
        scenario = subparsers.add_parser(name, help=help_text)
        _common_options(scenario)
        scenario.add_argument("--heartbeat-count", type=int, default=None)
        scenario.add_argument("--channel-interval", type=float, default=5.0)
        scenario.add_argument("--channel-count", type=int, default=0)
        scenario.add_argument("--duration", type=float, default=30.0)
        scenario.add_argument("--speed", type=float, default=1.0)
        scenario.add_argument("--seed", type=int, default=0)
        scenario.add_argument("--command-delay", type=float, default=0.0)
        scenario.add_argument("--force-enroll", action="store_true")

    soak = subparsers.add_parser(
        "soak", help="Enroll multiple fake devices and run a deterministic soak"
    )
    _common_options(soak)
    soak.add_argument("--device-count", type=int, default=5)
    soak.add_argument("--interval", type=float, default=1.0)
    soak.add_argument("--duration", type=float, default=10.0)
    soak.add_argument("--seed", type=int, default=0)
    soak.add_argument("--state-dir", default=None)
    soak.add_argument("--force-enroll", action="store_true")

    manual_send = subparsers.add_parser(
        "send", help="Publish a manual channel payload (send <channel> <json>)"
    )
    _common_options(manual_send)
    manual_send.add_argument("channel")
    manual_send.add_argument("payload", help="JSON object payload")
    return parser


def _ensure_enrolled(client: FakeDeviceClient, args: argparse.Namespace) -> int | None:
    if client.device_id and not getattr(args, "force_enroll", False):
        return None
    device_transport = client.transport
    enroll_transport = None
    if _has_separate_enroll_credentials():
        enroll_transport = _build_transport(
            args, client.device_id or client.hardware_uid, enroll=True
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
    return None


def _run_live_session(
    client: FakeDeviceClient,
    args: argparse.Namespace,
    *,
    command_behavior: str,
) -> dict[str, Any]:
    client.subscribe_commands()
    speed = max(0.01, args.speed)
    heartbeat_interval = max(0.01, client.robotfile.heartbeat_interval_s / speed)
    channel_interval = max(0.01, args.channel_interval / speed)
    started = time.monotonic()
    next_heartbeat = started
    next_channel = started if args.channel_count else None
    heartbeats = 0
    channel_messages = 0
    commands = 0
    stop = threading.Event()
    try:
        while not stop.is_set():
            handled = client.handle_pending_commands(
                behavior=command_behavior,
                delay_s=args.command_delay,
                timeout=0.02,
            )
            commands += len(handled)
            now = time.monotonic()
            if args.duration is not None and now - started >= args.duration:
                break
            if args.heartbeat_count is not None and heartbeats >= args.heartbeat_count:
                if not args.channel_count or channel_messages >= args.channel_count:
                    if args.duration is None:
                        break
            if next_heartbeat is not None and now >= next_heartbeat:
                if args.heartbeat_count is None or heartbeats < args.heartbeat_count:
                    client.send_heartbeat(uptime_s=heartbeats * int(heartbeat_interval))
                    heartbeats += 1
                next_heartbeat = now + heartbeat_interval
                if args.heartbeat_count is not None and heartbeats >= args.heartbeat_count:
                    next_heartbeat = None
            if next_channel is not None and now >= next_channel:
                if channel_messages < args.channel_count:
                    for channel in client.robotfile.channels:
                        if channel_messages >= args.channel_count:
                            break
                        rng = random.Random(args.seed + channel_messages)
                        payload = client.generate_channel_payload(channel.name, rng=rng)
                        client.send_channel_data(channel.name, payload)
                        channel_messages += 1
                next_channel = now + channel_interval
                if channel_messages >= args.channel_count:
                    next_channel = None
            time.sleep(0.02)
    except KeyboardInterrupt:
        stop.set()
    return {
        "status": "ok",
        "heartbeats": heartbeats,
        "channel_messages": channel_messages,
        "commands_handled": commands,
        **client.state.public_dict(),
    }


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
                enroll_code = _ensure_enrolled(client, args)
                if enroll_code is not None:
                    return enroll_code
                result = _run_live_session(client, args, command_behavior=args.command_behavior)
                print(json.dumps(result, sort_keys=True))
                return 0

            if args.scenario in ("command-fail", "command-timeout"):
                enroll_code = _ensure_enrolled(client, args)
                if enroll_code is not None:
                    return enroll_code
                result = _run_live_session(
                    client,
                    args,
                    command_behavior=("fail" if args.scenario == "command-fail" else "silence"),
                )
                print(json.dumps(result, sort_keys=True))
                return 0

            if args.scenario == "soak":
                count = max(1, int(args.device_count))
                state_dir = Path(args.state_dir) if args.state_dir else Path(args.state_file).parent
                state_dir.mkdir(parents=True, exist_ok=True)
                clients: list[FakeDeviceClient] = []
                transports: list[PahoDeviceTransport] = []
                try:
                    for index in range(count):
                        uid = f"{(args.hardware_uid or 'fake-soak')[:48]}-{index:03d}"
                        dev_state = state_dir / f"soak-{index:03d}.json"
                        dev_client = FakeDeviceClient(
                            transport=None,  # type: ignore[arg-type]
                            robotfile=robotfile,
                            hardware_uid=uid,
                            state_file=dev_state,
                            name=args.name,
                            timeout_s=args.timeout,
                        )
                        dev_args = argparse.Namespace(**vars(args))
                        dev_args.hardware_uid = uid
                        dev_args.state_file = str(dev_state)
                        dev_transport = _build_transport(args, dev_client.hardware_uid)
                        dev_client.transport = dev_transport
                        transports.append(dev_transport)
                        enroll_code = _ensure_enrolled(dev_client, dev_args)
                        if enroll_code is not None:
                            return enroll_code
                        clients.append(dev_client)
                    summary = run_soak_clients(
                        clients,
                        interval_s=args.interval,
                        duration_s=args.duration,
                        seed=args.seed,
                    )
                    print(json.dumps({"status": "ok", **summary.as_dict()}, sort_keys=True))
                    return 0
                finally:
                    for transport_item in transports:
                        transport_item.close()

            if args.scenario == "lossy":
                if not client.device_id:
                    raise SystemExit("State file has no enrolled device_id; enroll first")
                result = client.run_lossy_channels(
                    count=args.count,
                    seed=args.seed,
                    drop_rate=args.drop_rate,
                    delay_rate=args.delay_rate,
                    delay_s=args.delay_seconds,
                )
                print(json.dumps(result, sort_keys=True))
                return 0

            if args.scenario == "duplicate":
                if not client.device_id:
                    raise SystemExit("State file has no enrolled device_id; enroll first")
                result = client.run_duplicate_channel(channel=args.channel, seed=args.seed)
                print(json.dumps(result, sort_keys=True))
                return 0

            if args.scenario == "send":
                if not client.device_id:
                    raise SystemExit("State file has no enrolled device_id; enroll first")
                try:
                    payload = json.loads(args.payload)
                except json.JSONDecodeError as exc:
                    print(f"fake-device error: invalid JSON payload: {exc}", file=sys.stderr)
                    return 2
                if not isinstance(payload, dict):
                    print("fake-device error: payload must be a JSON object", file=sys.stderr)
                    return 2
                envelope = client.send_channel_data(args.channel, payload)
                print(
                    json.dumps(
                        {
                            "status": "sent",
                            "channel": args.channel,
                            "message_id": envelope["message_id"],
                        },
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
