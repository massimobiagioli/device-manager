from __future__ import annotations

import uuid

from sqlalchemy import select

from app.persistence.models import DeviceCredential, SimulatorDevice


def _template(client, hardware: str, version: str) -> dict:
    response = client.get("/api/v1/simulator/templates")
    assert response.status_code == 200, response.text
    return next(
        item
        for item in response.json()["items"]
        if item["hardware"] == hardware and item["firmware_version"] == version
    )


def test_simulator_templates_and_virtual_compiler(client) -> None:
    templates = client.get("/api/v1/simulator/templates")
    assert templates.status_code == 200
    payload = templates.json()
    assert payload["total"] == len(payload["items"]) >= 2
    pico = next(
        item
        for item in payload["items"]
        if item["hardware"] == "rpi_pico" and item["firmware_version"] == "1.0.0"
    )
    assert pico["language"] == "python"
    assert "machine" in pico["code"]
    esp = next(
        item
        for item in payload["items"]
        if item["hardware"] == "esp32" and item["firmware_version"] == "1.0.0"
    )
    assert esp["language"] == "cpp"
    assert "void setup()" in esp["code"]
    assert "void loop()" in esp["code"]

    compiled = client.post(
        "/api/v1/simulator/compile",
        json={
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "cpp",
            "code": esp["code"],
        },
    )
    assert compiled.status_code == 200
    body = compiled.json()
    assert body["success"] is True
    assert body["simulated"] is True
    assert body["artifact_id"].startswith("simfw-esp32-1.0.0-")
    assert len(body["checksum"]) == 64
    assert body["size_bytes"] == len(esp["code"].encode())
    assert body["diagnostics"] == []

    broken = client.post(
        "/api/v1/simulator/compile",
        json={
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "cpp",
            "code": "void setup() {\n  int x = 1;\nvoid loop() {}",
        },
    )
    assert broken.status_code == 200
    assert broken.json()["success"] is False
    diagnostics = broken.json()["diagnostics"]
    assert diagnostics
    assert diagnostics[0]["line"] == 1
    assert "non chiusa" in diagnostics[0]["message"]

    missing_functions = client.post(
        "/api/v1/simulator/compile",
        json={
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "cpp",
            "code": "int main() { return 0; }",
        },
    )
    assert missing_functions.json()["success"] is False
    assert any("setup()" in item["message"] for item in missing_functions.json()["diagnostics"])

    python_error = client.post(
        "/api/v1/simulator/compile",
        json={
            "hardware": "rpi_pico",
            "firmware_version": "1.0.0",
            "language": "python",
            "code": "def main(:\n    pass\n",
        },
    )
    assert python_error.status_code == 200
    assert python_error.json()["success"] is False
    assert python_error.json()["diagnostics"][0]["severity"] == "error"

    missing_template = client.post(
        "/api/v1/simulator/compile",
        json={
            "hardware": "NOT_A_BOARD",
            "firmware_version": "1.0.0",
            "language": "cpp",
            "code": esp["code"],
        },
    )
    assert missing_template.status_code == 422
    assert missing_template.json()["code"] == "template_unavailable"
    assert "diagnostics" not in missing_template.json()


def test_simulator_promote_ingest_commands_and_flash(
    client, settings, session_factory, clock
) -> None:
    template = _template(client, "esp32", "1.0.0")
    bad_promote = client.post(
        "/api/v1/simulator/devices",
        json={
            "name": "Bad board",
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "cpp",
            "code": "void setup() {",
            "circuit": {"components": []},
        },
    )
    assert bad_promote.status_code == 422
    assert bad_promote.json()["code"] == "compile_failed"
    assert bad_promote.json()["diagnostics"]

    circuit = {
        "components": [
            {
                "id": "led-1",
                "kind": "led",
                "x": 10,
                "y": 20,
                "rotation": 0,
                "properties": {"color": "blue"},
            }
        ],
        "wires": [
            {
                "id": "wire-1",
                "from": {"componentId": "led-1", "portId": "a"},
                "to": {"componentId": "led-1", "portId": "k"},
                "color": "#dc2626",
                "bends": [{"id": "bend-1", "x": 60, "y": 80}],
            }
        ],
    }
    promoted = client.post(
        "/api/v1/simulator/devices",
        json={
            "name": "Banco prova virtuale",
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "cpp",
            "code": template["code"],
            "circuit": circuit,
        },
    )
    assert promoted.status_code == 201, promoted.text
    sim = promoted.json()
    assert sim["name"] == "Banco prova virtuale"
    assert sim["hardware"] == "esp32"
    assert sim["firmware_version"] == "1.0.0"
    assert sim["status"] == "active"
    assert sim["online"] is True
    assert sim["compatible"] is True
    assert sim["circuit"] == circuit
    assert sim["compiled_checksum"] is not None
    assert sim["flashed_checksum"] is None
    assert sim["flashed_at"] is None
    assert "device_token" not in promoted.text

    device_id = sim["device_id"]
    assert client.get(f"/api/v1/devices/{device_id}").status_code == 200
    devices = client.get("/api/v1/devices").json()
    assert any(
        item["id"] == device_id and item["name"] == "Banco prova virtuale"
        for item in devices["items"]
    )
    with session_factory() as session:
        assert (
            session.scalar(
                select(DeviceCredential).where(DeviceCredential.device_id == uuid.UUID(device_id))
            )
            is not None
        )
        assert (
            session.scalar(
                select(SimulatorDevice).where(SimulatorDevice.id == uuid.UUID(sim["id"]))
            )
            is not None
        )

    listed = client.get("/api/v1/simulator/devices").json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == sim["id"]
    assert client.get(f"/api/v1/simulator/devices/{sim['id']}").status_code == 200

    heartbeat = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/ingest",
        json={"kind": "heartbeat", "payload": {"uptime_s": 42}},
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json()["outcome"] == "ok"
    assert heartbeat.json()["status"] == "accepted"

    telemetry = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/ingest",
        json={
            "kind": "channel_data",
            "channel": "telemetry",
            "payload": {"temperature": 23.5, "relay_on": True},
        },
    )
    assert telemetry.status_code == 200
    assert telemetry.json()["outcome"] == "ok"
    bad_telemetry = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/ingest",
        json={
            "kind": "channel_data",
            "channel": "telemetry",
            "payload": {"temperature": 200, "relay_on": True},
        },
    )
    assert bad_telemetry.status_code == 200
    assert bad_telemetry.json()["outcome"] == "rejected"
    assert bad_telemetry.json()["error"]["code"] == "out_of_range"

    command = client.post(
        f"/api/v1/devices/{device_id}/commands",
        json={"name": "set_relay", "params": {"on": True}},
    )
    assert command.status_code == 202, command.text
    command_id = command.json()["command_id"]
    ack = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/ingest",
        json={"kind": "command_ack", "command_id": command_id, "status": "accepted"},
    )
    assert ack.status_code == 200
    assert ack.json()["command_status"] == "acked"
    result = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/ingest",
        json={
            "kind": "command_result",
            "command_id": command_id,
            "status": "succeeded",
            "result": {"ok": True},
        },
    )
    assert result.status_code == 200
    assert result.json()["command_status"] == "succeeded"
    detail = client.get(f"/api/v1/commands/{command_id}").json()
    assert detail["status"] == "succeeded"
    assert detail["result"] == {"ok": True}
    messages = client.get(f"/api/v1/devices/{device_id}/messages").json()
    assert messages["total"] >= 5

    updated_code = template["code"] + "\n// flashed revision\n"
    updated_circuit = {
        "components": [
            {
                "id": "led-1",
                "kind": "led",
                "x": 10,
                "y": 20,
                "rotation": 0,
                "properties": {"color": "green"},
            },
            {
                "id": "power-1",
                "kind": "power",
                "x": 100,
                "y": 20,
                "rotation": 0,
                "properties": {"voltage": 5},
            },
        ],
        "wires": [
            {
                "id": "wire-1",
                "from": {"componentId": "led-1", "portId": "a"},
                "to": {"componentId": "power-1", "portId": "plus"},
                "color": "#16a34a",
                "bends": [
                    {"id": "bend-1", "x": 60, "y": 80},
                    {"id": "bend-2", "x": 80, "y": 40},
                ],
            }
        ],
    }
    flash = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/flash",
        json={"language": "cpp", "code": updated_code, "circuit": updated_circuit},
    )
    assert flash.status_code == 200, flash.text
    flash_body = flash.json()
    assert flash_body["device"]["flashed_checksum"] == flash_body["compile"]["checksum"]
    assert flash_body["device"]["flashed_at"] is not None
    assert flash_body["device"]["code"] == updated_code
    assert flash_body["device"]["circuit"] == updated_circuit
    assert flash_body["compile"]["success"] is True
    bad_flash = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/flash",
        json={"language": "cpp", "code": "void setup() {"},
    )
    assert bad_flash.status_code == 422
    assert bad_flash.json()["code"] == "compile_failed"
    assert bad_flash.json()["diagnostics"]
    unknown = client.post(
        f"/api/v1/simulator/devices/{uuid.uuid4()}/flash",
        json={"language": "cpp", "code": updated_code},
    )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "simulator_device_not_found"
    bad_ingest = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/ingest",
        json={"kind": "channel_data", "channel": "telemetry", "payload": {}},
    )
    assert bad_ingest.status_code == 200
    assert bad_ingest.json()["outcome"] == "rejected"


def test_simulator_requires_active_catalog_template(client) -> None:
    hardware = client.post(
        "/api/v1/hardware",
        json={"code": "SIM_TEST_BOARD", "description": "test", "active": True},
    ).json()
    client.post(
        "/api/v1/firmware",
        json={
            "hardware_id": hardware["id"],
            "version": "1.0.0",
            "description": "test firmware",
            "active": True,
        },
    ).json()
    templates = client.get("/api/v1/simulator/templates").json()
    assert any(
        item["hardware"] == "SIM_TEST_BOARD" and item["firmware_version"] == "1.0.0"
        for item in templates["items"]
    )
    template = next(
        item
        for item in templates["items"]
        if item["hardware"] == "SIM_TEST_BOARD" and item["firmware_version"] == "1.0.0"
    )
    client.patch(f"/api/v1/hardware/{hardware['id']}", json={"active": False})
    rejected = client.post(
        "/api/v1/simulator/devices",
        json={
            "name": "Inactive board",
            "hardware": "SIM_TEST_BOARD",
            "firmware_version": "1.0.0",
            "language": "cpp",
            "code": template["code"],
            "circuit": {},
        },
    )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "template_unavailable"
    assert client.get("/api/v1/simulator/devices").json()["total"] == 0
