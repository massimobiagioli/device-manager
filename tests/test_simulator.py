from __future__ import annotations

import json
import uuid

from sqlalchemy import select

from app.persistence.models import DeviceCredential, RobotFileVersion, SimulatorDevice
from app.simulator.robotfile import extract_static_robotfile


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
                "id": "resistor-1",
                "kind": "resistor",
                "x": 320,
                "y": 90,
                "rotation": 0,
                "properties": {"resistanceOhm": 220},
            },
            {
                "id": "led-1",
                "kind": "led",
                "x": 520,
                "y": 80,
                "rotation": 0,
                "properties": {"color": "red"},
            },
        ],
        "wires": [
            {
                "id": "wire-1",
                "from": {"componentId": "board-1", "portId": "3V3"},
                "to": {"componentId": "resistor-1", "portId": "p1"},
                "color": "#dc2626",
                "bends": [{"id": "bend-1", "x": 60, "y": 80}],
            },
            {
                "id": "wire-2",
                "from": {"componentId": "resistor-1", "portId": "p2"},
                "to": {"componentId": "led-1", "portId": "a"},
                "color": "#f59e0b",
            },
            {
                "id": "wire-3",
                "from": {"componentId": "led-1", "portId": "k"},
                "to": {"componentId": "board-1", "portId": "GND"},
                "color": "#16a34a",
            },
        ],
    }


def test_simulator_templates_are_c_bare_metal_with_static_robotfile_and_compile(client) -> None:
    templates = client.get("/api/v1/simulator/templates")
    assert templates.status_code == 200
    payload = templates.json()
    assert payload["total"] == len(payload["items"]) >= 2
    assert all(item["language"] == "c" for item in payload["items"])
    pico = next(
        item
        for item in payload["items"]
        if item["hardware"] == "rpi_pico" and item["firmware_version"] == "1.0.0"
    )
    assert 'static const char ROBOTFILE_YAML[] = "' in pico["code"]
    assert "#include <stdint.h>" in pico["code"]
    esp = next(
        item
        for item in payload["items"]
        if item["hardware"] == "esp32" and item["firmware_version"] == "1.0.0"
    )
    assert esp["language"] == "c"
    assert "void setup()" not in esp["code"]
    assert 'static const char ROBOTFILE_YAML[] = "' in esp["code"]
    extracted = extract_static_robotfile(esp["code"])
    assert extracted.robotfile.hardware == "esp32"
    assert extracted.robotfile.firmware_version == "1.0.0"
    assert extracted.robotfile.channels[0].name == "telemetry"
    assert any(command.name == "set_relay" for command in extracted.robotfile.commands)
    assert "Template C bare-metal" in esp["description"]

    compiled = client.post(
        "/api/v1/simulator/compile",
        json={
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "c",
            "code": esp["code"],
            "circuit": _circuit("esp32"),
        },
    )
    assert compiled.status_code == 200
    body = compiled.json()
    assert body["success"] is True
    assert body["language"] == "c"
    assert body["simulated"] is True
    assert body["artifact_id"].startswith("simfw-esp32-1.0.0-")
    assert len(body["checksum"]) == 64
    assert body["size_bytes"] == len(esp["code"].encode())
    assert body["diagnostics"] == []

    cpp = client.post(
        "/api/v1/simulator/compile",
        json={
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "cpp",
            "code": esp["code"],
        },
    )
    assert cpp.status_code == 200
    assert cpp.json()["success"] is False
    assert any("C11 bare-metal" in item["message"] for item in cpp.json()["diagnostics"])

    broken = client.post(
        "/api/v1/simulator/compile",
        json={
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "c",
            "code": esp["code"] + "\nint broken(void { return 0; }\n",
        },
    )
    assert broken.status_code == 200
    assert broken.json()["success"] is False
    assert broken.json()["diagnostics"][0]["severity"] == "error"

    missing_template = client.post(
        "/api/v1/simulator/compile",
        json={
            "hardware": "NOT_A_BOARD",
            "firmware_version": "1.0.0",
            "language": "c",
            "code": esp["code"],
        },
    )
    assert missing_template.status_code == 422
    assert missing_template.json()["code"] == "template_unavailable"
    assert "diagnostics" not in missing_template.json()


def test_static_robotfile_compatibility_and_pin_errors_block_compile(client) -> None:
    esp = _template(client, "esp32", "1.0.0")
    code = esp["code"]

    def compile_code(source: str, *, circuit: dict | None = None, hardware: str = "esp32"):
        return client.post(
            "/api/v1/simulator/compile",
            json={
                "hardware": hardware,
                "firmware_version": "1.0.0",
                "language": "c",
                "code": source,
                "circuit": circuit if circuit is not None else _circuit(hardware),
            },
        ).json()

    robotfile_line = next(
        line
        for line in code.splitlines(keepends=True)
        if line.startswith("static const char ROBOTFILE_YAML")
    )
    missing = compile_code(code.replace(robotfile_line, "", 1))
    assert missing["success"] is False
    assert any("RobotFile statico mancante" in d["message"] for d in missing["diagnostics"])

    dynamic = compile_code(
        code.replace(
            'static const char ROBOTFILE_YAML[] = "',
            "static const char ROBOTFILE_YAML[] = SOME_MACRO; // ",
            1,
        )
    )
    assert dynamic["success"] is False
    assert any("stringa letterale statica" in d["message"] for d in dynamic["diagnostics"])

    non_static = compile_code(
        code.replace("static const char ROBOTFILE_YAML", "const char ROBOTFILE_YAML", 1)
    )
    assert non_static["success"] is False
    assert any(
        "static const char ROBOTFILE_YAML" in d["message"] for d in non_static["diagnostics"]
    )

    duplicate = compile_code(
        code.replace(
            '#include "bsp.h"',
            '#include "bsp.h"\nstatic const char ROBOTFILE_YAML[] = "robotfile: \\"1\\"";',
            1,
        )
    )
    assert duplicate["success"] is False
    assert any("una sola volta" in d["message"] for d in duplicate["diagnostics"])

    nested = compile_code(
        code.replace(robotfile_line, "", 1).replace(
            "int main(void) {",
            'int main(void) {\n    static const char ROBOTFILE_YAML[] = "robotfile: \\"1\\"";',
            1,
        )
    )
    assert nested["success"] is False
    assert any("livello di modulo" in d["message"] for d in nested["diagnostics"])

    json_payload = json.dumps(
        {
            "robotfile": "1",
            "name": "sim-esp32",
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "heartbeat_interval_s": 30,
            "channels": [],
            "commands": [],
        }
    )
    escaped_json = json.dumps(json_payload)
    json_source = code.replace(
        robotfile_line,
        f"static const char ROBOTFILE_YAML[] = {escaped_json};\n",
        1,
    )
    non_yaml = compile_code(json_source)
    assert non_yaml["success"] is False
    assert any("non JSON" in d["message"] for d in non_yaml["diagnostics"])

    invalid_yaml = compile_code(
        code.replace("heartbeat_interval_s: 30", "heartbeat_interval_s: [", 1)
    )
    assert invalid_yaml["success"] is False
    assert any("RobotFile statico non valido" in d["message"] for d in invalid_yaml["diagnostics"])

    wrong_hardware = compile_code(code.replace("hardware: esp32", "hardware: rpi_pico", 1))
    assert wrong_hardware["success"] is False
    assert any(
        "RobotFile statico incompatibile" in d["message"] and "rpi_pico" in d["message"]
        for d in wrong_hardware["diagnostics"]
    )

    wrong_firmware = compile_code(
        code.replace("firmware_version: 1.0.0", "firmware_version: 9.9.9", 1)
    )
    assert wrong_firmware["success"] is False
    assert any("firmware_version" in d["message"] for d in wrong_firmware["diagnostics"])

    wrong_board = _circuit("esp32")
    wrong_board["components"][0]["hardware"] = "rpi_pico"
    result = compile_code(code, circuit=wrong_board)
    assert result["success"] is False
    assert any("Board `board-1` incompatibile" in d["message"] for d in result["diagnostics"])

    missing_board = _circuit("esp32")
    missing_board["components"] = missing_board["components"][1:]
    missing_board["wires"] = []
    result = compile_code(code, circuit=missing_board)
    assert result["success"] is False
    assert any("esattamente una board" in d["message"] for d in result["diagnostics"])

    bad_pin_circuit = _circuit("esp32")
    bad_pin_circuit["wires"][0]["from"]["portId"] = "D99"
    result = compile_code(code, circuit=bad_pin_circuit)
    assert result["success"] is False
    assert any(
        "D99" in d["message"] and "inesistente" in d["message"] for d in result["diagnostics"]
    )

    bad_firmware_pin = compile_code(
        code.replace("#define RELAY_PIN 2u", "#define RELAY_PIN 99u", 1)
    )
    assert bad_firmware_pin["success"] is False
    assert any(
        "pin firmware `99` inesistente" in d["message"] for d in bad_firmware_pin["diagnostics"]
    )

    missing_channel_ref = compile_code(
        code.replace(
            'static const char TELEMETRY_CHANNEL[] = "telemetry";',
            'static const char TELEMETRY_CHANNEL[] = "other";',
            1,
        )
    )
    assert missing_channel_ref["success"] is False
    assert any("canale `telemetry`" in d["message"] for d in missing_channel_ref["diagnostics"])

    missing_command_ref = compile_code(
        code.replace(
            'static const char COMMAND_SET_RELAY[] = "set_relay";',
            'static const char COMMAND_SET_RELAY[] = "other";',
            1,
        )
    )
    assert missing_command_ref["success"] is False
    assert any("comando `set_relay`" in d["message"] for d in missing_command_ref["diagnostics"])


def test_c_bare_metal_rejects_arduino_cpp_micropython_and_unlisted_calls(client) -> None:
    esp = _template(client, "esp32", "1.0.0")
    code = esp["code"]

    def compile_code(source: str, *, language: str = "c"):
        return client.post(
            "/api/v1/simulator/compile",
            json={
                "hardware": "esp32",
                "firmware_version": "1.0.0",
                "language": language,
                "code": source,
                "circuit": _circuit("esp32"),
            },
        ).json()

    arduino_header = compile_code(
        code.replace('#include "bsp.h"', '#include "bsp.h"\n#include <Arduino.h>', 1)
    )
    assert arduino_header["success"] is False
    assert any("Arduino" in d["message"] for d in arduino_header["diagnostics"])

    arduino_api = compile_code(
        code.replace(
            "static void handle_command(const char *name, bool relay_on) {",
            "static void handle_command(const char *name, bool relay_on) {\n"
            "    pinMode(1, OUTPUT);\n    digitalWrite(1, HIGH);\n    delay(5);",
            1,
        )
    )
    assert arduino_api["success"] is False
    assert any("Arduino" in d["message"] for d in arduino_api["diagnostics"])

    cpp_class = compile_code(
        code.replace(
            "static volatile bool g_relay_on = false;",
            "static volatile bool g_relay_on = false;\nclass Led { public: int x; };",
            1,
        )
    )
    assert cpp_class["success"] is False
    assert any("C++" in d["message"] for d in cpp_class["diagnostics"])

    cpp_language = compile_code(code, language="cpp")
    assert cpp_language["success"] is False
    assert any("C11 bare-metal" in d["message"] for d in cpp_language["diagnostics"])

    micropython_language = compile_code(code, language="python")
    assert micropython_language["success"] is False
    assert any("C11 bare-metal" in d["message"] for d in micropython_language["diagnostics"])

    micropython_source = compile_code(
        'from machine import Pin\nROBOTFILE_YAML = """\nrobotfile: "1"\n"""\n'
    )
    assert micropython_source["success"] is False
    assert any("MicroPython" in d["message"] for d in micropython_source["diagnostics"])

    invented_call = compile_code(code.replace("bsp_watchdog_kick();", "bsp_magic_delay(5u);", 1))
    assert invented_call["success"] is False
    assert any("non riconosciuta" in d["message"] for d in invented_call["diagnostics"])

    dynamic_memory = compile_code(
        code.replace("char command[24];", "char *command = malloc(24u);", 1)
    )
    assert dynamic_memory["success"] is False
    assert any("non ammessa" in d["message"] for d in dynamic_memory["diagnostics"])

    missing_main = compile_code("#include <stdint.h>\nstatic int helper(void) { return 1; }\n")
    assert missing_main["success"] is False
    assert any("int main(void)" in d["message"] for d in missing_main["diagnostics"])


def test_simulator_promote_uses_static_robotfile_ingest_commands_and_flash(
    client, settings, session_factory, clock
) -> None:
    template = _template(client, "esp32", "1.0.0")
    expected_descriptor = extract_static_robotfile(template["code"]).robotfile
    bad_promote = client.post(
        "/api/v1/simulator/devices",
        json={
            "name": "Bad board",
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "c",
            "code": "int broken(void { return 0; }\n",
            "circuit": _circuit("esp32"),
        },
    )
    assert bad_promote.status_code == 422
    assert bad_promote.json()["code"] == "compile_failed"
    assert bad_promote.json()["diagnostics"]

    wrong_board = _circuit("esp32")
    wrong_board["components"][0]["hardware"] = "rpi_pico"
    bad_board = client.post(
        "/api/v1/simulator/devices",
        json={
            "name": "Wrong board",
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "c",
            "code": template["code"],
            "circuit": wrong_board,
        },
    )
    assert bad_board.status_code == 422
    assert bad_board.json()["code"] == "compile_failed"
    assert any("incompatibile" in d["message"] for d in bad_board.json()["diagnostics"])
    assert client.get("/api/v1/simulator/devices").json()["total"] == 0

    circuit = _circuit("esp32")
    promoted = client.post(
        "/api/v1/simulator/devices",
        json={
            "name": "Banco prova virtuale",
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "language": "c",
            "code": template["code"],
            "circuit": circuit,
        },
    )
    assert promoted.status_code == 201, promoted.text
    sim = promoted.json()
    assert sim["name"] == "Banco prova virtuale"
    assert sim["hardware"] == "esp32"
    assert sim["firmware_version"] == "1.0.0"
    assert sim["language"] == "c"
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
        descriptor = session.scalar(
            select(RobotFileVersion).where(RobotFileVersion.device_id == uuid.UUID(device_id))
        )
        assert descriptor is not None
        assert descriptor.content_hash == expected_descriptor.content_hash
        assert descriptor.raw_yaml == extract_static_robotfile(template["code"]).source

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

    updated_code = template["code"] + "\n/* flashed revision */\n"
    updated_circuit = {
        "components": [
            {
                "id": "board-1",
                "kind": "board",
                "x": 20,
                "y": 20,
                "rotation": 0,
                "hardware": "esp32",
                "properties": {"boardColor": "green"},
            },
            {
                "id": "led-1",
                "kind": "led",
                "x": 210,
                "y": 20,
                "rotation": 0,
                "properties": {"color": "green"},
            },
            {
                "id": "power-1",
                "kind": "power",
                "x": 400,
                "y": 20,
                "rotation": 0,
                "properties": {"voltage": 5},
            },
        ],
        "wires": [
            {
                "id": "wire-1",
                "from": {"componentId": "board-1", "portId": "D1"},
                "to": {"componentId": "led-1", "portId": "a"},
                "color": "#16a34a",
                "bends": [
                    {"id": "bend-1", "x": 60, "y": 80},
                    {"id": "bend-2", "x": 80, "y": 40},
                ],
            },
            {
                "id": "wire-2",
                "from": {"componentId": "led-1", "portId": "k"},
                "to": {"componentId": "power-1", "portId": "minus"},
                "color": "#dc2626",
            },
            {
                "id": "wire-3",
                "from": {"componentId": "power-1", "portId": "plus"},
                "to": {"componentId": "board-1", "portId": "3V3"},
                "color": "#dc2626",
            },
        ],
    }
    flash = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/flash",
        json={"language": "c", "code": updated_code, "circuit": updated_circuit},
    )
    assert flash.status_code == 200, flash.text
    flash_body = flash.json()
    assert flash_body["device"]["flashed_checksum"] == flash_body["compile"]["checksum"]
    assert flash_body["device"]["flashed_at"] is not None
    assert flash_body["device"]["code"] == updated_code
    assert flash_body["device"]["circuit"] == updated_circuit
    assert flash_body["compile"]["success"] is True

    changed_descriptor = updated_code.replace("name: sim-esp32", "name: sim-esp32-alt", 1)
    mismatch = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/flash",
        json={"language": "c", "code": changed_descriptor},
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["code"] == "robotfile_mismatch"

    bad_flash = client.post(
        f"/api/v1/simulator/devices/{sim['id']}/flash",
        json={"language": "c", "code": "int broken(void { return 0; }\n"},
    )
    assert bad_flash.status_code == 422
    assert bad_flash.json()["code"] == "compile_failed"
    assert bad_flash.json()["diagnostics"]
    unknown = client.post(
        f"/api/v1/simulator/devices/{uuid.uuid4()}/flash",
        json={"language": "c", "code": updated_code},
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
            "code": "SIMTST",
            "version": "1.0.0",
            "description": "test firmware",
            "active": True,
        },
    ).json()
    templates = client.get("/api/v1/simulator/templates").json()
    template = next(
        item
        for item in templates["items"]
        if item["hardware"] == "SIM_TEST_BOARD" and item["firmware_version"] == "1.0.0"
    )
    assert template["language"] == "c"
    client.patch(f"/api/v1/hardware/{hardware['id']}", json={"active": False})
    rejected = client.post(
        "/api/v1/simulator/devices",
        json={
            "name": "Inactive board",
            "hardware": "SIM_TEST_BOARD",
            "firmware_version": "1.0.0",
            "language": "c",
            "code": template["code"],
            "circuit": _circuit("SIM_TEST_BOARD"),
        },
    )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "template_unavailable"
    assert client.get("/api/v1/simulator/devices").json()["total"] == 0


def test_catalog_hardware_codes_use_c_bare_metal_static_robotfile_and_require_circuit(
    client,
) -> None:
    hardware = client.post(
        "/api/v1/hardware",
        json={"code": "ESP32_C3", "description": "ESP32-C3 fixture", "active": True},
    ).json()
    client.post(
        "/api/v1/firmware",
        json={
            "hardware_id": hardware["id"],
            "code": "C3TEST",
            "version": "1.0.0",
            "description": "ESP32-C3 firmware 1.0.0",
            "active": True,
        },
    ).json()

    for code in ("ESP32_C3", "rpi_pico"):
        template = _template(client, code, "1.0.0")
        assert template["language"] == "c"
        extracted = extract_static_robotfile(template["code"]).robotfile
        assert extracted.hardware == code
        assert extracted.firmware_version == "1.0.0"
        compiled = client.post(
            "/api/v1/simulator/compile",
            json={
                "hardware": code,
                "firmware_version": "1.0.0",
                "language": "c",
                "code": template["code"],
                "circuit": _circuit(code),
            },
        )
        assert compiled.status_code == 200, compiled.text
        assert compiled.json()["success"] is True, compiled.json()

    missing_circuit = client.post(
        "/api/v1/simulator/compile",
        json={
            "hardware": "ESP32_C3",
            "firmware_version": "1.0.0",
            "language": "c",
            "code": _template(client, "ESP32_C3", "1.0.0")["code"],
        },
    )
    assert missing_circuit.status_code == 200
    assert missing_circuit.json()["success"] is False
    assert any(
        "circuito è obbligatorio" in item["message"]
        for item in missing_circuit.json()["diagnostics"]
    )

    c3_template = _template(client, "ESP32_C3", "1.0.0")
    promoted = client.post(
        "/api/v1/simulator/devices",
        json={
            "name": "Virtual ESP32-C3",
            "hardware": "ESP32_C3",
            "firmware_version": "1.0.0",
            "language": "c",
            "code": c3_template["code"],
            "circuit": _circuit("ESP32_C3"),
        },
    )
    assert promoted.status_code == 201, promoted.text
    body = promoted.json()
    assert body["hardware"] == "ESP32_C3"
    assert body["language"] == "c"
    assert body["compatible"] is True


def test_breadboard_full_pins_and_wire_bend_validation(client, session_factory) -> None:
    from app.persistence.models import Firmware, Hardware
    from app.simulator.boards import breadboard_ports, component_ports, pin_exists

    with session_factory() as session:
        hw = Hardware(code="ESP8266", description="ESP8266 30-pin test", active=True)
        session.add(hw)
        session.flush()
        session.add(
            Firmware(
                hardware_id=hw.id,
                code="ESP30P",
                version="1.0.0",
                description="ESP8266 C template",
                active=True,
            )
        )
        session.commit()

    assert len(breadboard_ports(10, 30)) == 400
    assert len(breadboard_ports(10, 17)) == 270
    assert len(breadboard_ports(10, 63)) == 730
    assert "A1" in breadboard_ports(10, 30)
    assert "J30" in breadboard_ports(10, 30)
    assert "T+25" in breadboard_ports(10, 30)
    assert "B-1" in breadboard_ports(10, 30)
    assert len(component_ports("breadboard", properties={"rows": 2, "columns": 5})) == 110

    # ESP8266 30-pin NodeMCU/LoLin pinout + GPIO/legacy aliases
    assert len(component_ports("board", "ESP8266")) == 30
    for pin in (
        "A0",
        "RSV1",
        "RSV2",
        "SD0",
        "SD1",
        "SD2",
        "SD3",
        "CMD",
        "CLK",
        "GND1",
        "GND4",
        "3V3_1",
        "3V3_3",
        "EN",
        "RST",
        "VIN",
        "D0",
        "D1",
        "D2",
        "D3",
        "D4",
        "D5",
        "D6",
        "D7",
        "D8",
        "RX",
        "TX",
    ):
        assert pin in component_ports("board", "ESP8266")
    assert pin_exists("ESP8266", "GPIO2")
    assert pin_exists("ESP8266", "D4")
    assert pin_exists("ESP8266", 2)
    assert not pin_exists("ESP8266", "GPIO99")
    assert not pin_exists("ESP8266", "D99")

    esp = _template(client, "ESP8266", "1.0.0")
    code = esp["code"]

    def compile_with(circuit: dict):
        return client.post(
            "/api/v1/simulator/compile",
            json={
                "hardware": "ESP8266",
                "firmware_version": "1.0.0",
                "language": "c",
                "code": code,
                "circuit": circuit,
            },
        ).json()

    base_components = [
        {
            "id": "board-1",
            "kind": "board",
            "x": 20,
            "y": 20,
            "rotation": 0,
            "hardware": "ESP8266",
            "properties": {"boardColor": "blue"},
        },
        {
            "id": "breadboard-1",
            "kind": "breadboard",
            "x": 300,
            "y": 40,
            "rotation": 0,
            "properties": {"breadboardColor": "white", "rows": 10, "columns": 30},
        },
        {
            "id": "led-1",
            "kind": "led",
            "x": 800,
            "y": 80,
            "rotation": 0,
            "properties": {"color": "red"},
        },
    ]

    full_pin_wires = [
        {
            "id": "w1",
            "from": {"componentId": "board-1", "portId": "D4"},
            "to": {"componentId": "led-1", "portId": "a"},
            "color": "#dc2626",
        },
        {
            "id": "w2",
            "from": {"componentId": "board-1", "portId": "3V3"},
            "to": {"componentId": "breadboard-1", "portId": "T+1"},
            "color": "#dc2626",
        },
        {
            "id": "w3",
            "from": {"componentId": "board-1", "portId": "GND4"},
            "to": {"componentId": "breadboard-1", "portId": "B-1"},
            "color": "#16a34a",
        },
        {
            "id": "w4",
            "from": {"componentId": "board-1", "portId": "RSV1"},
            "to": {"componentId": "breadboard-1", "portId": "A1"},
            "color": "#0b5cad",
        },
        {
            "id": "w5",
            "from": {"componentId": "breadboard-1", "portId": "J30"},
            "to": {"componentId": "breadboard-1", "portId": "T+25"},
            "color": "#f59e0b",
        },
    ]
    ok = compile_with({"components": base_components, "wires": full_pin_wires})
    assert ok["success"] is True, ok["diagnostics"]

    bad_board_pin = compile_with(
        {
            "components": base_components,
            "wires": [
                {
                    "id": "w1",
                    "from": {"componentId": "board-1", "portId": "Z99"},
                    "to": {"componentId": "led-1", "portId": "a"},
                    "color": "#dc2626",
                },
            ],
        }
    )
    assert bad_board_pin["success"] is False
    assert any("Z99" in d["message"] for d in bad_board_pin["diagnostics"])

    bad_breadboard_pin = compile_with(
        {
            "components": base_components,
            "wires": [
                {
                    "id": "w1",
                    "from": {"componentId": "breadboard-1", "portId": "A31"},
                    "to": {"componentId": "led-1", "portId": "a"},
                    "color": "#dc2626",
                },
            ],
        }
    )
    assert bad_breadboard_pin["success"] is False
    assert any("A31" in d["message"] for d in bad_breadboard_pin["diagnostics"])

    def holes_with(occupants: dict[str, dict[str, str] | None] | None = None) -> list[dict]:
        occupants = occupants or {}
        return [
            {"id": hole_id, "occupant": occupants.get(hole_id)}
            for hole_id in breadboard_ports(10, 30)
        ]

    mounted = compile_with(
        {
            "components": [
                base_components[0],
                {
                    **base_components[1],
                    "holes": holes_with(
                        {
                            "A1": {"componentId": "led-1", "portId": "a"},
                            "A3": {"componentId": "led-1", "portId": "k"},
                        }
                    ),
                },
                base_components[2],
            ],
            "wires": [],
        }
    )
    assert mounted["success"] is True, mounted["diagnostics"]

    bad_mount_hole = compile_with(
        {
            "components": [
                base_components[0],
                {
                    **base_components[1],
                    "holes": holes_with({"A1": {"componentId": "led-1", "portId": "a"}})
                    + [{"id": "A31", "occupant": None}],
                },
                base_components[2],
            ],
            "wires": [],
        }
    )
    assert bad_mount_hole["success"] is False
    assert any("A31" in d["message"] for d in bad_mount_hole["diagnostics"])

    bad_mount_target = compile_with(
        {
            "components": [
                base_components[0],
                {
                    **base_components[1],
                    "holes": holes_with({"B2": {"componentId": "board-1", "portId": "D4"}}),
                },
                base_components[2],
            ],
            "wires": [],
        }
    )
    assert bad_mount_target["success"] is False
    assert any("non può occupare un foro" in d["message"] for d in bad_mount_target["diagnostics"])

    dangling_mount = compile_with(
        {
            "components": [
                base_components[0],
                {
                    **base_components[1],
                    "holes": holes_with({"A1": {"componentId": "missing-led", "portId": "a"}}),
                },
                base_components[2],
            ],
            "wires": [],
        }
    )
    assert dangling_mount["success"] is False
    assert any("componente inesistente" in d["message"] for d in dangling_mount["diagnostics"])

    duplicate_pin_mount = compile_with(
        {
            "components": [
                base_components[0],
                {
                    **base_components[1],
                    "holes": holes_with(
                        {
                            "A1": {"componentId": "led-1", "portId": "a"},
                            "A3": {"componentId": "led-1", "portId": "a"},
                        }
                    ),
                },
                base_components[2],
            ],
            "wires": [],
        }
    )
    assert duplicate_pin_mount["success"] is False
    assert any(
        "occupa già un altro foro" in d["message"] for d in duplicate_pin_mount["diagnostics"]
    )

    incomplete_holes = compile_with(
        {
            "components": [
                base_components[0],
                {**base_components[1], "holes": [{"id": "A1", "occupant": None}]},
                base_components[2],
            ],
            "wires": [],
        }
    )
    assert incomplete_holes["success"] is False
    assert any("incompleta" in d["message"] for d in incomplete_holes["diagnostics"])

    bad_rows = compile_with(
        {
            "components": [
                {**base_components[0]},
                {**base_components[1], "properties": {"rows": 11, "columns": 5}},
            ],
            "wires": [],
        }
    )
    assert bad_rows["success"] is False
    assert any("righe non valide" in d["message"] for d in bad_rows["diagnostics"])

    bad_columns = compile_with(
        {
            "components": [
                {**base_components[0]},
                {**base_components[1], "properties": {"rows": 10, "columns": 4}},
            ],
            "wires": [],
        }
    )
    assert bad_columns["success"] is False
    assert any("colonne non valide" in d["message"] for d in bad_columns["diagnostics"])

    five_bends = [{"id": f"bend-{i}", "x": 100 + i * 10, "y": 120 + i * 5} for i in range(5)]
    too_many_bends = compile_with(
        {
            "components": base_components,
            "wires": [
                {
                    "id": "w1",
                    "from": {"componentId": "board-1", "portId": "D4"},
                    "to": {"componentId": "led-1", "portId": "a"},
                    "color": "#dc2626",
                    "bends": five_bends,
                },
            ],
        }
    )
    assert too_many_bends["success"] is False
    assert any("massimo 4 pieghe" in d["message"] for d in too_many_bends["diagnostics"])

    four_bends = compile_with(
        {
            "components": base_components,
            "wires": [
                {
                    "id": "w1",
                    "from": {"componentId": "board-1", "portId": "D4"},
                    "to": {"componentId": "led-1", "portId": "a"},
                    "color": "#dc2626",
                    "bends": five_bends[:4],
                },
            ],
        }
    )
    assert four_bends["success"] is True, four_bends["diagnostics"]
