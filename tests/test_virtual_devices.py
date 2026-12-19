from __future__ import annotations

import re
import uuid

import pytest
from sqlalchemy import func, select

from app.persistence.models import (
    Device,
    DeviceCredential,
    DeviceState,
    Message,
    RobotFileVersion,
    SimulatorDevice,
)
from app.simulator import service as simulator_service
from app.simulator.service import SimulatorError, promote_device


def _template(client, hardware: str, version: str) -> dict:
    response = client.get("/api/v1/simulator/templates")
    assert response.status_code == 200, response.text
    return next(
        item
        for item in response.json()["items"]
        if item["hardware"] == hardware and item["firmware_version"] == version
    )


def _circuit(hardware: str) -> dict:
    return {
        "components": [
            {
                "id": "board-1",
                "kind": "board",
                "x": 40,
                "y": 60,
                "rotation": 0,
                "hardware": hardware,
                "properties": {"boardColor": "blue"},
            },
            {
                "id": "led-1",
                "kind": "led",
                "x": 300,
                "y": 80,
                "rotation": 0,
                "properties": {"color": "red"},
            },
        ],
        "wires": [],
    }


def _promote(
    client,
    *,
    hardware: str = "rpi_pico",
    hardware_uid: str | None = None,
    name: str = "Virtual test",
) -> dict:
    template = _template(client, hardware, "1.0.0")
    payload = {
        "name": name,
        "hardware": hardware,
        "firmware_version": "1.0.0",
        "language": "c",
        "code": template["code"],
        "circuit": _circuit(hardware),
    }
    if hardware_uid is not None:
        payload["hardware_uid"] = hardware_uid
    response = client.post("/api/v1/simulator/devices", json=payload)
    return {"response": response, "template": template}


def _count(session_factory, model) -> int:
    with session_factory() as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def test_simulator_template_exposes_firmware_catalog_code(client) -> None:
    template = _template(client, "esp32", "1.0.0")
    assert template["firmware_code"] == "ESP002"
    pico = _template(client, "rpi_pico", "1.0.0")
    assert pico["firmware_code"] == "RPI001"


def test_device_list_detail_expose_is_virtual_firmware_code_and_simulator_link(
    client, settings, session_factory, robotfile, clock
) -> None:
    from tests.test_api import _seed_enroll

    real_id, _, _ = _seed_enroll(session_factory, settings, robotfile, clock)
    created = _promote(client, hardware="rpi_pico", hardware_uid="virt-list-0001")
    assert created["response"].status_code == 201, created["response"].text
    sim = created["response"].json()
    assert sim["is_virtual"] is True
    assert sim["firmware_code"] == created["template"]["firmware_code"] == "RPI001"
    assert sim["hardware_uid"] == "virt-list-0001"

    listing = client.get("/api/v1/devices")
    assert listing.status_code == 200
    items = {item["id"]: item for item in listing.json()["items"]}
    real_item = items[str(real_id)]
    virtual_item = items[sim["device_id"]]
    assert real_item["is_virtual"] is False
    assert real_item["firmware_code"] == "ESP002"
    assert virtual_item["is_virtual"] is True
    assert virtual_item["firmware_code"] == "RPI001"

    real_detail = client.get(f"/api/v1/devices/{real_id}").json()
    assert real_detail["is_virtual"] is False
    assert real_detail["firmware_code"] == "ESP002"
    assert real_detail["simulator_device_id"] is None
    virtual_detail = client.get(f"/api/v1/devices/{sim['device_id']}").json()
    assert virtual_detail["is_virtual"] is True
    assert virtual_detail["firmware_code"] == "RPI001"
    assert virtual_detail["simulator_device_id"] == sim["id"]
    assert virtual_detail["hardware_uid"] == "virt-list-0001"

    virtual_only = client.get("/api/v1/devices", params={"is_virtual": "true"}).json()
    assert [item["id"] for item in virtual_only["items"]] == [sim["device_id"]]
    assert virtual_only["total"] == 1
    real_only = client.get("/api/v1/devices", params={"is_virtual": "false"}).json()
    assert [item["id"] for item in real_only["items"]] == [str(real_id)]
    one_only = client.get("/api/v1/devices", params={"is_virtual": "1"}).json()
    assert [item["id"] for item in one_only["items"]] == [sim["device_id"]]
    zero_only = client.get("/api/v1/devices", params={"is_virtual": "0"}).json()
    assert [item["id"] for item in zero_only["items"]] == [str(real_id)]
    combined = client.get(
        "/api/v1/devices",
        params={"is_virtual": "true", "hardware": "rpi_pico", "firmware_version": "1.0.0"},
    ).json()
    assert [item["id"] for item in combined["items"]] == [sim["device_id"]]
    empty_combo = client.get(
        "/api/v1/devices",
        params={"is_virtual": "true", "hardware": "esp32"},
    ).json()
    assert empty_combo["total"] == 0

    invalid = client.get("/api/v1/devices", params={"is_virtual": "maybe"})
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "invalid_query"

    patch = client.patch(f"/api/v1/devices/{sim['device_id']}", json={"is_virtual": False})
    assert patch.status_code == 422
    assert patch.json()["code"] == "invalid_request"
    assert client.get(f"/api/v1/devices/{sim['device_id']}").json()["is_virtual"] is True


def test_promote_custom_code_validates_uniqueness_and_is_atomic(
    client, settings, session_factory, engine, monkeypatch
) -> None:
    created = _promote(client, hardware_uid="  custom-virt-01  ", name="Virtual custom")
    response = created["response"]
    assert response.status_code == 201, response.text
    sim = response.json()
    assert sim["hardware_uid"] == "custom-virt-01"
    device_id = uuid.UUID(sim["device_id"])
    detail = client.get(f"/api/v1/devices/{device_id}").json()
    assert detail["hardware_uid"] == "custom-virt-01"
    assert detail["is_virtual"] is True
    assert detail["simulator_device_id"] == sim["id"]
    with session_factory() as session:
        assert session.get(Device, device_id).hardware_uid == "custom-virt-01"
        assert session.scalar(
            select(DeviceCredential).where(DeviceCredential.device_id == device_id)
        )
        assert session.scalar(select(DeviceState).where(DeviceState.device_id == device_id))
        assert session.scalar(
            select(RobotFileVersion).where(RobotFileVersion.device_id == device_id)
        )
        assert session.scalar(
            select(Message).where(Message.device_id == device_id, Message.kind == "enroll")
        )

    counts_before = (
        _count(session_factory, Device),
        _count(session_factory, SimulatorDevice),
        _count(session_factory, Message),
    )
    duplicate = _promote(client, hardware_uid="custom-virt-01", name="Duplicate")
    assert duplicate["response"].status_code == 409
    assert duplicate["response"].json()["code"] == "device_code_conflict"
    assert duplicate["response"].json()["detail"] == "Esiste già un dispositivo con questo codice."
    assert (
        _count(session_factory, Device),
        _count(session_factory, SimulatorDevice),
        _count(session_factory, Message),
    ) == counts_before

    for invalid_code in ("short", "bad code!", "x" * 65):
        invalid = _promote(client, hardware_uid=invalid_code)
        assert invalid["response"].status_code == 422
        assert invalid["response"].json()["code"] == "invalid_device_code"
    assert _count(session_factory, Device) == counts_before[0]

    auto = _promote(client)
    assert auto["response"].status_code == 201, auto["response"].text
    assert re.fullmatch(r"sim-[0-9a-f]{12}", auto["response"].json()["hardware_uid"])

    # Failure after the enrollment rows are flushed must roll back the whole promotion,
    # including device, descriptor, credential, state, message and simulator row.
    class ExplodingSimulatorDevice:
        def __init__(self, **kwargs):
            raise RuntimeError("simulator row failure")

    with session_factory() as session:
        template = simulator_service.template_for_hardware(session, "rpi_pico", "1.0.0")
        assert template is not None
        monkeypatch.setattr(simulator_service, "SimulatorDevice", ExplodingSimulatorDevice)
        counts_before_failure = (
            _count(session_factory, Device),
            _count(session_factory, SimulatorDevice),
            _count(session_factory, RobotFileVersion),
            _count(session_factory, DeviceCredential),
            _count(session_factory, DeviceState),
            _count(session_factory, Message),
        )
        with pytest.raises(SimulatorError) as excinfo:
            promote_device(
                session,
                settings,
                name="Rollback virtual",
                hardware_uid="rollback-virt-01",
                hardware="rpi_pico",
                firmware_version="1.0.0",
                language="c",
                code=template.code,
                circuit=_circuit("rpi_pico"),
                now=None,
                actor="test",
            )
        assert excinfo.value.status_code == 422
        assert excinfo.value.code == "promotion_failed"
    assert (
        _count(session_factory, Device),
        _count(session_factory, SimulatorDevice),
        _count(session_factory, RobotFileVersion),
        _count(session_factory, DeviceCredential),
        _count(session_factory, DeviceState),
        _count(session_factory, Message),
    ) == counts_before_failure
