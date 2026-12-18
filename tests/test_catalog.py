from __future__ import annotations

import copy
import uuid
from pathlib import Path

from sqlalchemy import func, select

from app.catalog.service import reconcile_device_compatibility
from app.descriptor import parse_robotfile_yaml
from app.messaging.worker import IngestWorker
from app.persistence.models import Device, Firmware, Hardware, Message, RobotFileVersion
from tests.support import (
    MemoryQueue,
    RecordingPublisher,
    enroll_envelope,
    register_envelope,
)

ROOT = Path(__file__).resolve().parents[1]
VALID_PATH = ROOT / "tests" / "fixtures" / "robotfiles" / "valid_example.yaml"


def _robotfile(*, hardware: str = "esp32", firmware_version: str = "1.0.0"):
    document = parse_robotfile_yaml(VALID_PATH.read_text(encoding="utf-8")).canonical
    document = copy.deepcopy(document)
    document["hardware"] = hardware
    document["firmware_version"] = firmware_version
    return document


def _create_hardware(client, code: str, *, active: bool = True):
    response = client.post(
        "/api/v1/hardware",
        json={"code": code, "description": f"{code} description", "active": active},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_firmware(
    client,
    hardware_id: str,
    version: str,
    *,
    code: str | None = None,
    active: bool = True,
):
    firmware_code = code or ("FW" + uuid.uuid4().hex[:4]).upper()
    response = client.post(
        "/api/v1/firmware",
        json={
            "hardware_id": hardware_id,
            "code": firmware_code,
            "version": version,
            "description": f"{version} firmware",
            "active": active,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _enroll_via_worker(
    client,
    session_factory,
    settings,
    clock,
    *,
    hardware_uid: str,
    robotfile_doc,
):
    publisher = RecordingPublisher()
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope(hardware_uid, robotfile_doc))
    queue.drain(worker)
    reply = publisher.published[-1][1]
    return reply


def test_catalog_crud_validation_and_compatible_is_readonly(client) -> None:
    hardware = _create_hardware(client, "ESP32_2018")
    assert hardware["code"] == "ESP32_2018"
    assert hardware["description"] == "ESP32_2018 description"
    assert hardware["active"] is True
    assert "compatible" not in hardware

    duplicate = client.post(
        "/api/v1/hardware",
        json={"code": "ESP32_2018", "description": "dup", "active": True},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "hardware_exists"

    bad_code = client.post("/api/v1/hardware", json={"code": "bad code!"})
    assert bad_code.status_code == 422
    assert bad_code.json()["code"] == "invalid_code"

    readonly = client.patch(f"/api/v1/hardware/{hardware['id']}", json={"compatible": True})
    assert readonly.status_code == 422
    assert readonly.json()["code"] == "invalid_request"

    immutable_code = client.patch(
        f"/api/v1/hardware/{hardware['id']}", json={"code": "RENAMED_BOARD"}
    )
    assert immutable_code.status_code == 422
    assert immutable_code.json()["code"] == "invalid_request"
    keep = client.get("/api/v1/hardware").json()["items"]
    keep_row = next(row for row in keep if row["code"] == "ESP32_2018")
    assert keep_row["code"] == "ESP32_2018"

    updated = client.patch(
        f"/api/v1/hardware/{hardware['id']}",
        json={"description": "updated description", "active": False},
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "updated description"
    assert updated.json()["active"] is False

    firmware = _create_firmware(client, hardware["id"], "1.0.0")
    assert firmware["hardware_id"] == hardware["id"]
    assert firmware["hardware_code"] == "ESP32_2018"
    assert len(firmware["code"]) == 6
    assert firmware["code"].isalnum()
    assert firmware["version"] == "1.0.0"
    assert firmware["active"] is True
    assert "compatible" not in firmware

    firmware_dup = client.post(
        "/api/v1/firmware",
        json={
            "hardware_id": hardware["id"],
            "code": "DUP100",
            "version": "1.0.0",
            "description": "dup",
            "active": True,
        },
    )
    assert firmware_dup.status_code == 409
    assert firmware_dup.json()["code"] == "firmware_exists"

    code_dup = client.post(
        "/api/v1/firmware",
        json={
            "hardware_id": hardware["id"],
            "code": firmware["code"],
            "version": "2.0.0",
            "description": "duplicate code",
            "active": True,
        },
    )
    assert code_dup.status_code == 409
    assert code_dup.json()["code"] == "firmware_code_exists"

    bad_code = client.post(
        "/api/v1/firmware",
        json={
            "hardware_id": hardware["id"],
            "code": "BAD!",
            "version": "2.0.0",
            "description": "bad code",
        },
    )
    assert bad_code.status_code == 422
    assert bad_code.json()["code"] == "invalid_firmware_code"

    missing_code = client.post(
        "/api/v1/firmware",
        json={"hardware_id": hardware["id"], "version": "2.0.0", "description": "no code"},
    )
    assert missing_code.status_code == 422

    lowercase = client.post(
        "/api/v1/firmware",
        json={
            "hardware_id": hardware["id"],
            "code": "ab12cd",
            "version": "2.0.0",
            "description": "lowercase accepted and normalized",
            "active": True,
        },
    )
    assert lowercase.status_code == 201
    assert lowercase.json()["code"] == "AB12CD"

    bad_version = client.post(
        "/api/v1/firmware",
        json={
            "hardware_id": hardware["id"],
            "code": "VER100",
            "version": "1.0",
            "description": "bad",
        },
    )
    assert bad_version.status_code == 422
    assert bad_version.json()["code"] == "invalid_version"

    missing_hardware = client.post(
        "/api/v1/firmware",
        json={
            "hardware_id": "00000000-0000-4000-8000-000000000000",
            "code": "MIS100",
            "version": "1.0.0",
            "description": "missing",
        },
    )
    assert missing_hardware.status_code == 404
    assert missing_hardware.json()["code"] == "hardware_not_found"

    readonly_firmware = client.patch(
        f"/api/v1/firmware/{firmware['id']}", json={"compatible": False}
    )
    assert readonly_firmware.status_code == 422
    assert readonly_firmware.json()["code"] == "invalid_request"

    immutable_version = client.patch(
        f"/api/v1/firmware/{firmware['id']}", json={"version": "2.0.0"}
    )
    assert immutable_version.status_code == 422
    assert immutable_version.json()["code"] == "invalid_request"

    immutable_firmware_code = client.patch(
        f"/api/v1/firmware/{firmware['id']}", json={"code": "NEW100"}
    )
    assert immutable_firmware_code.status_code == 422
    assert immutable_firmware_code.json()["code"] == "invalid_request"

    patched_firmware = client.patch(f"/api/v1/firmware/{firmware['id']}", json={"active": False})
    assert patched_firmware.status_code == 200
    assert patched_firmware.json()["active"] is False
    assert patched_firmware.json()["version"] == "1.0.0"

    listed = client.get("/api/v1/firmware", params={"hardware_id": hardware["id"]})
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    listed_by_code = {item["code"]: item for item in listed.json()["items"]}
    assert listed_by_code[firmware["code"]]["active"] is False
    assert listed_by_code["AB12CD"]["active"] is True

    assert client.get("/api/v1/hardware").status_code == 200
    assert (
        client.patch(
            "/api/v1/hardware/00000000-0000-4000-8000-000000000000", json={"active": True}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            "/api/v1/firmware/00000000-0000-4000-8000-000000000000", json={"active": True}
        ).status_code
        == 404
    )


def test_enrollment_rejects_unknown_inactive_or_mismatched_catalog_rows(
    client, settings, session_factory, clock
) -> None:
    # Unknown hardware code -> rejected, no device row and no implicit catalog row.
    reply = _enroll_via_worker(
        client,
        session_factory,
        settings,
        clock,
        hardware_uid="cat-unknown-hw-01",
        robotfile_doc=_robotfile(hardware="UNKNOWN_BOARD", firmware_version="1.0.0"),
    )
    assert reply["status"] == "rejected"
    assert reply["error"]["code"] == "invalid_robotfile"
    assert reply["error"]["path"] == "hardware"
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Device)) == 0
        assert (
            session.scalar(
                select(func.count()).select_from(Hardware).where(Hardware.code == "UNKNOWN_BOARD")
            )
            == 0
        )
        rejected = session.scalars(select(Message).where(Message.outcome == "rejected")).all()
        assert len(rejected) == 1
        assert rejected[0].device_id is None

    # Known active hardware without firmware row -> rejected on firmware_version.
    hardware = _create_hardware(client, "ESP32_2018")
    reply = _enroll_via_worker(
        client,
        session_factory,
        settings,
        clock,
        hardware_uid="cat-missing-fw-01",
        robotfile_doc=_robotfile(hardware="ESP32_2018", firmware_version="9.9.9"),
    )
    assert reply["status"] == "rejected"
    assert reply["error"]["code"] == "invalid_robotfile"
    assert reply["error"]["path"] == "firmware_version"
    assert client.get("/api/v1/devices").json()["total"] == 0

    # Inactive hardware -> rejected.
    firmware = _create_firmware(client, hardware["id"], "1.0.0")
    client.patch(f"/api/v1/hardware/{hardware['id']}", json={"active": False})
    reply = _enroll_via_worker(
        client,
        session_factory,
        settings,
        clock,
        hardware_uid="cat-inactive-hw-01",
        robotfile_doc=_robotfile(hardware="ESP32_2018", firmware_version="1.0.0"),
    )
    assert reply["status"] == "rejected"
    assert reply["error"]["path"] == "hardware"

    # Active hardware but inactive firmware -> rejected.
    client.patch(f"/api/v1/hardware/{hardware['id']}", json={"active": True})
    client.patch(f"/api/v1/firmware/{firmware['id']}", json={"active": False})
    reply = _enroll_via_worker(
        client,
        session_factory,
        settings,
        clock,
        hardware_uid="cat-inactive-fw-01",
        robotfile_doc=_robotfile(hardware="ESP32_2018", firmware_version="1.0.0"),
    )
    assert reply["status"] == "rejected"
    assert reply["error"]["path"] == "firmware_version"
    assert client.get("/api/v1/devices").json()["total"] == 0

    # Re-activating allows enrollment.
    client.patch(f"/api/v1/firmware/{firmware['id']}", json={"active": True})
    accepted = _enroll_via_worker(
        client,
        session_factory,
        settings,
        clock,
        hardware_uid="cat-accepted-01",
        robotfile_doc=_robotfile(hardware="ESP32_2018", firmware_version="1.0.0"),
    )
    assert accepted["status"] == "accepted"
    assert client.get("/api/v1/devices").json()["total"] == 1


def test_re_registration_with_unknown_firmware_is_rejected_without_new_descriptor(
    client, settings, session_factory, clock
) -> None:
    reply = _enroll_via_worker(
        client,
        session_factory,
        settings,
        clock,
        hardware_uid="cat-register-01",
        robotfile_doc=_robotfile(),
    )
    assert reply["status"] == "accepted"
    device_id = reply["device_id"]
    device_uuid = uuid.UUID(device_id)

    publisher = RecordingPublisher()
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/register",
        register_envelope(device_id, _robotfile(firmware_version="9.9.9")),
    )
    queue.drain(worker)
    register_reply = publisher.published[-1][1]
    assert register_reply["status"] == "rejected"
    assert register_reply["error"]["code"] == "invalid_robotfile"
    assert register_reply["error"]["path"] == "firmware_version"
    with session_factory() as session:
        descriptors = session.scalars(
            select(RobotFileVersion).where(RobotFileVersion.device_id == device_uuid)
        ).all()
        assert len(descriptors) == 1
        device = session.get(Device, device_uuid)
        assert device is not None
        assert device.firmware_version == "1.0.0"


def test_toggling_hardware_or_firmware_disables_and_restores_devices_and_filters(
    client, settings, session_factory, clock
) -> None:
    hardware = _create_hardware(client, "ESP32_2018")
    firmware = _create_firmware(client, hardware["id"], "1.0.0")
    accepted = _enroll_via_worker(
        client,
        session_factory,
        settings,
        clock,
        hardware_uid="cat-toggle-01",
        robotfile_doc=_robotfile(hardware="ESP32_2018", firmware_version="1.0.0"),
    )
    assert accepted["status"] == "accepted"
    device_id = accepted["device_id"]
    baseline = _enroll_via_worker(
        client,
        session_factory,
        settings,
        clock,
        hardware_uid="cat-baseline-01",
        robotfile_doc=_robotfile(),
    )
    assert baseline["status"] == "accepted"
    baseline_id = baseline["device_id"]

    detail = client.get(f"/api/v1/devices/{device_id}").json()
    assert detail["status"] == "active"
    assert detail["compatible"] is True

    # Disable hardware -> incompatible device disabled and present in compatible=false filter.
    response = client.patch(f"/api/v1/hardware/{hardware['id']}", json={"active": False})
    assert response.status_code == 200
    disabled_detail = client.get(f"/api/v1/devices/{device_id}").json()
    assert disabled_detail["status"] == "disabled"
    assert disabled_detail["compatible"] is False
    assert disabled_detail["online"] is False
    assert client.get(f"/api/v1/devices/{baseline_id}").json()["status"] == "active"
    incompatible_list = client.get("/api/v1/devices", params={"compatible": "false"}).json()
    assert {item["id"] for item in incompatible_list["items"]} == {device_id}
    compatible_list = client.get("/api/v1/devices", params={"compatible": "true"}).json()
    assert {item["id"] for item in compatible_list["items"]} == {baseline_id}

    # User cannot enable an incompatible device manually or send it commands.
    blocked = client.patch(f"/api/v1/devices/{device_id}", json={"status": "active"})
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "device_incompatible"
    refused_command = client.post(
        f"/api/v1/devices/{device_id}/commands",
        json={"name": "set_relay", "params": {"on": True}},
    )
    assert refused_command.status_code == 409
    assert refused_command.json()["code"] == "device_incompatible"
    readonly_device = client.patch(
        f"/api/v1/devices/{device_id}", json={"status": "active", "compatible": True}
    )
    assert readonly_device.status_code == 422

    # Re-enable hardware -> device restored active, waits for fresh contact.
    client.patch(f"/api/v1/hardware/{hardware['id']}", json={"active": True})
    restored = client.get(f"/api/v1/devices/{device_id}").json()
    assert restored["status"] == "active"
    assert restored["compatible"] is True
    assert restored["online"] is False

    # Disable firmware -> disabled; re-enable -> restored.
    client.patch(f"/api/v1/firmware/{firmware['id']}", json={"active": False})
    assert client.get(f"/api/v1/devices/{device_id}").json()["status"] == "disabled"
    client.patch(f"/api/v1/firmware/{firmware['id']}", json={"active": True})
    assert client.get(f"/api/v1/devices/{device_id}").json()["status"] == "active"

    # A manually disabled compatible device stays disabled across catalog sweeps.
    manual = client.patch(f"/api/v1/devices/{device_id}", json={"status": "disabled"})
    assert manual.status_code == 200
    other = _create_hardware(client, "OTHER_BOARD")
    _create_firmware(client, other["id"], "1.0.0")
    assert client.get(f"/api/v1/devices/{device_id}").json()["status"] == "disabled"
    assert client.get(f"/api/v1/devices/{device_id}").json()["compatible"] is True


def test_compatibility_reconcile_is_idempotent_and_handles_missing_firmware(
    session_factory, clock
) -> None:
    with session_factory() as session:
        hardware = Hardware(code="TEST_BOARD", description="test", active=True)
        session.add(hardware)
        session.flush()
        session.add(
            Firmware(
                hardware_id=hardware.id,
                code="TEST01",
                version="1.0.0",
                description="",
                active=True,
            )
        )
        device = Device(
            hardware_uid="cat-direct-01",
            name="Direct",
            hardware="TEST_BOARD",
            firmware_version="1.0.0",
            status="active",
            compatibility_disabled=False,
        )
        session.add(device)
        session.commit()
        device_id = device.id
        first = reconcile_device_compatibility(session, now=clock.current)
        assert first.disabled == []
        assert first.enabled == []
        firmware = session.scalar(
            select(Firmware).where(Firmware.hardware_id == hardware.id, Firmware.version == "1.0.0")
        )
        assert firmware is not None
        firmware.active = False
        second = reconcile_device_compatibility(session, now=clock.current)
        assert str(device_id) in second.disabled
        third = reconcile_device_compatibility(session, now=clock.current)
        assert third.disabled == []
        assert third.enabled == []
        firmware.active = True
        fourth = reconcile_device_compatibility(session, now=clock.current)
        assert str(device_id) in fourth.enabled
        assert session.get(Device, device_id).status == "active"


def test_app_startup_reconciles_existing_incompatible_devices(
    settings, engine, session_factory, clock, command_publisher
) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    with session_factory() as session:
        device = Device(
            hardware_uid="cat-startup-01",
            name="Startup stale device",
            hardware="UNKNOWN_AT_STARTUP",
            firmware_version="1.0.0",
            status="active",
            compatibility_disabled=False,
        )
        session.add(device)
        session.commit()
        device_id = device.id

    app = create_app(
        settings,
        engine=engine,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        command_publisher=command_publisher,
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app, headers={"X-Device-Manager-CSRF": "1"}) as startup_client:
        detail = startup_client.get(f"/api/v1/devices/{device_id}").json()
        assert detail["status"] == "disabled"
        assert detail["compatible"] is False


def test_firmware_listing_uses_natural_version_order(client) -> None:
    hardware = _create_hardware(client, "NATURAL_BOARD")
    for version in ("1.10.0", "1.2.0", "1.0.0"):
        _create_firmware(client, hardware["id"], version)
    response = client.get("/api/v1/firmware", params={"hardware_id": hardware["id"]})
    assert response.status_code == 200
    assert [item["version"] for item in response.json()["items"]] == [
        "1.0.0",
        "1.2.0",
        "1.10.0",
    ]


def test_devices_hardware_filter_accepts_observed_legacy_device_code(
    client, session_factory, clock
) -> None:
    with session_factory() as session:
        session.add(
            Device(
                hardware_uid="legacy-filter-01",
                name="Legacy observed",
                hardware="LEGACY_ONLY",
                firmware_version="1.0.0",
                status="disabled",
                compatibility_disabled=True,
                created_at=clock.current,
                updated_at=clock.current,
            )
        )
        session.commit()
    found = client.get("/api/v1/devices", params={"hardware": "LEGACY_ONLY"})
    assert found.status_code == 200
    assert found.json()["total"] == 1
    assert found.json()["items"][0]["hardware"] == "LEGACY_ONLY"
    unknown = client.get("/api/v1/devices", params={"hardware": "NO_SUCH_BOARD"})
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "invalid_query"
