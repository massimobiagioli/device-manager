from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from app.descriptor import parse_robotfile_yaml
from app.fake_device import (
    BrokerGuardError,
    FakeDeviceClient,
    FakeDeviceState,
    check_broker_target,
    cli,
)
from app.fake_device.client import build_enroll_payload

ROOT = Path(__file__).resolve().parents[1]
VALID_ROBOTFILE = ROOT / "examples" / "robotfile.example.yaml"


def test_guard_requires_explicit_test_flag_and_non_production_credentials() -> None:
    with pytest.raises(BrokerGuardError):
        check_broker_target(
            host="magicbox.local",
            port=1883,
            username="device-manager-test",
            password="secret",
            vhost="/device-manager-test",
            allow_test_broker=False,
        )

    with pytest.raises(BrokerGuardError):
        check_broker_target(
            host="magicbox.local",
            port=1883,
            username="device-manager",
            password="secret",
            vhost="/",
            allow_test_broker=True,
        )

    # Test username/vhost/host indicators are accepted with the explicit flag.
    check_broker_target(
        host="magicbox.local",
        port=1883,
        username="device-manager-test",
        password="secret",
        vhost="/",
        allow_test_broker=True,
    )
    check_broker_target(
        host="magicbox.local",
        port=1883,
        username="some-user",
        password="secret",
        vhost="/device-manager-test",
        allow_test_broker=True,
    )
    check_broker_target(
        host="test-broker.magicbox.local",
        port=8883,
        username="some-user",
        password="secret",
        vhost="/",
        allow_test_broker=True,
    )
    check_broker_target(
        host="localhost",
        port=1883,
        username="guest",
        password="",
        vhost="/",
        allow_test_broker=True,
    )


def test_guard_requires_username_password_and_valid_port() -> None:
    with pytest.raises(BrokerGuardError):
        check_broker_target(
            host="localhost",
            port=1883,
            username="",
            password="x",
            allow_test_broker=True,
        )
    with pytest.raises(BrokerGuardError):
        check_broker_target(
            host="magicbox.local",
            port=1883,
            username="device-manager-test",
            password="",
            vhost="/test",
            allow_test_broker=True,
        )
    with pytest.raises(BrokerGuardError):
        check_broker_target(
            host="localhost",
            port=0,
            username="guest",
            password="",
            allow_test_broker=True,
        )


def test_state_file_roundtrip_is_private_and_never_lists_token_publicly(tmp_path) -> None:
    state_path = tmp_path / "state.json"
    state = FakeDeviceState(
        hardware_uid="fake-state-0001",
        device_id="11111111-1111-4111-8111-111111111111",
        device_token="super-secret-token",
        enrolled_at="2026-12-17T12:00:00Z",
        heartbeat_interval_s=30,
    )
    state.save(state_path)
    mode = stat.S_IMODE(os.stat(state_path).st_mode)
    assert mode == 0o600
    loaded = FakeDeviceState.load(state_path)
    assert loaded == state
    assert "device_token" not in state.public_dict()
    assert "super-secret-token" not in json.dumps(state.public_dict())


def test_build_enroll_payload_and_client_uses_state_uid(tmp_path) -> None:
    robotfile = parse_robotfile_yaml(VALID_ROBOTFILE.read_text(encoding="utf-8"))
    envelope = build_enroll_payload(
        hardware_uid="fake-payload-01",
        robotfile=robotfile.canonical,
        name="Fake device",
    )
    assert envelope["type"] == "enroll"
    assert envelope["payload"]["hardware_uid"] == "fake-payload-01"
    assert envelope["payload"]["name"] == "Fake device"
    assert envelope["spec_version"] == "1"

    initial = FakeDeviceState(hardware_uid="fake-loaded-01")
    initial.save(tmp_path / "loaded.json")
    client = FakeDeviceClient(
        transport=None,  # type: ignore[arg-type]
        robotfile=robotfile,
        state_file=tmp_path / "loaded.json",
    )
    assert client.hardware_uid == "fake-loaded-01"


def test_cli_refuses_without_test_flag(monkeypatch, capsys) -> None:
    for name in (
        "FAKE_DEVICE_MQTT_USERNAME",
        "FAKE_DEVICE_MQTT_PASSWORD",
        "TEST_MQTT_USERNAME",
        "TEST_MQTT_PASSWORD",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FAKE_DEVICE_MQTT_USERNAME", "device-manager-test")
    monkeypatch.setenv("FAKE_DEVICE_MQTT_PASSWORD", "secret")
    exit_code = cli.main(
        [
            "normal",
            "--robotfile",
            str(VALID_ROBOTFILE),
            "--host",
            "magicbox.local",
            "--heartbeat-count",
            "1",
        ]
    )
    assert exit_code == 2
    assert "allow-test-broker" in capsys.readouterr().err


def test_guard_accepts_documented_test_users_and_rejects_production_names() -> None:
    check_broker_target(
        host="magicbox.local",
        port=8883,
        username="dm-enroll",
        password="secret",
        vhost="/",
        allow_test_broker=True,
    )
    for username in ("device-manager", "magicbox", "dm-prod"):
        with pytest.raises(BrokerGuardError):
            check_broker_target(
                host="magicbox.local",
                port=8883,
                username=username,
                password="secret",
                vhost="/device-manager-test",
                allow_test_broker=True,
            )


def test_cli_refuses_plaintext_for_non_local_broker(monkeypatch, capsys) -> None:
    monkeypatch.setenv("FAKE_DEVICE_MQTT_USERNAME", "dm-enroll")
    monkeypatch.setenv("FAKE_DEVICE_MQTT_PASSWORD", "secret")
    exit_code = cli.main(
        [
            "normal",
            "--robotfile",
            str(VALID_ROBOTFILE),
            "--host",
            "magicbox.local",
            "--no-tls",
            "--allow-test-broker",
            "--heartbeat-count",
            "1",
        ]
    )
    assert exit_code == 2
    assert "plaintext" in capsys.readouterr().err
