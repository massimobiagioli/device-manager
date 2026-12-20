from __future__ import annotations

import io
import json
import uuid
import zipfile

import app.firmware_package as package_module
from app.persistence.models import Device
from app.simulator.robotfile import extract_static_robotfile


def _hardware(client, code: str, *, active: bool = True) -> dict:
    response = client.post(
        "/api/v1/hardware",
        json={"code": code, "description": f"{code} board", "active": active},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _firmware(
    client,
    hardware_id: str,
    *,
    code: str,
    version: str = "1.0.0",
    active: bool = True,
) -> dict:
    response = client.post(
        "/api/v1/firmware",
        json={
            "hardware_id": hardware_id,
            "code": code,
            "version": version,
            "description": f"{code} {version}",
            "active": active,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_delete_unreferenced_hardware_and_firmware_and_missing_rows(client) -> None:
    hardware = _hardware(client, "DELETE_BOARD")
    firmware = _firmware(client, hardware["id"], code="DELF01")

    deleted = client.delete(f"/api/v1/firmware/{firmware['id']}")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert client.get("/api/v1/firmware").json()["items"]
    assert all(
        item["id"] != firmware["id"] for item in client.get("/api/v1/firmware").json()["items"]
    )

    deleted_hw = client.delete(f"/api/v1/hardware/{hardware['id']}")
    assert deleted_hw.status_code == 204
    assert all(
        row["id"] != hardware["id"] for row in client.get("/api/v1/hardware").json()["items"]
    )

    missing_hw = client.delete("/api/v1/hardware/00000000-0000-4000-8000-000000000000")
    assert missing_hw.status_code == 404
    assert missing_hw.json()["code"] == "hardware_not_found"

    missing_fw = client.delete("/api/v1/firmware/00000000-0000-4000-8000-000000000000")
    assert missing_fw.status_code == 404
    assert missing_fw.json()["code"] == "firmware_not_found"


def test_delete_rejects_referenced_hardware_and_firmware_without_cascade(
    client, session_factory
) -> None:
    hardware = _hardware(client, "INUSE_BOARD")
    firmware = _firmware(client, hardware["id"], code="USEF01")

    # Hardware with a firmware child cannot be deleted and does not cascade.
    blocked_hw = client.delete(f"/api/v1/hardware/{hardware['id']}")
    assert blocked_hw.status_code == 409
    assert blocked_hw.json()["code"] == "hardware_in_use"
    assert "Hardware INUSE_BOARD è in uso da 1 firmware" in blocked_hw.json()["detail"]
    assert any(
        row["id"] == hardware["id"] for row in client.get("/api/v1/hardware").json()["items"]
    )
    assert any(
        row["id"] == firmware["id"] for row in client.get("/api/v1/firmware").json()["items"]
    )

    with session_factory() as session:
        session.add(
            Device(
                hardware_uid=f"inuse-{uuid.uuid4().hex[:8]}",
                name="In-use device",
                hardware="INUSE_BOARD",
                firmware_version="1.0.0",
                status="active",
                compatibility_disabled=False,
            )
        )
        session.commit()

    blocked_fw = client.delete(f"/api/v1/firmware/{firmware['id']}")
    assert blocked_fw.status_code == 409
    assert blocked_fw.json()["code"] == "firmware_in_use"
    assert "Firmware USEF01 · 1.0.0 è in uso da 1 dispositivo" in blocked_fw.json()["detail"]
    assert any(
        row["id"] == firmware["id"] for row in client.get("/api/v1/firmware").json()["items"]
    )

    blocked_hw_device = client.delete(f"/api/v1/hardware/{hardware['id']}")
    assert blocked_hw_device.status_code == 409
    assert blocked_hw_device.json()["code"] == "hardware_in_use"
    assert "1 firmware e 1 dispositivo" in blocked_hw_device.json()["detail"]
    assert any(
        row["id"] == hardware["id"] for row in client.get("/api/v1/hardware").json()["items"]
    )


def test_firmware_boilerplate_download_contains_firmware_and_ai_harness(client) -> None:
    hardware = _hardware(client, "BOIL_BOARD")
    firmware = _firmware(client, hardware["id"], code="BOIL01", version="1.2.3")

    response = client.get(f"/api/v1/firmware/{firmware['id']}/boilerplate")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/zip")
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="boilerplate-BOIL01-1.2.3.zip"'
    )
    assert response.headers["cache-control"] == "no-store"

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = archive.namelist()
        root = "boilerplate-BOIL01-1.2.3"
        assert all(name.startswith(f"{root}/") for name in names)
        relative = {name[len(root) + 1 :] for name in names}
        required = {
            "AGENTS.md",
            "Makefile",
            "README.md",
            "project.json",
            "robotfile.yaml",
            ".gitignore",
            ".agents/skills/firmware-enroll-flow/SKILL.md",
            ".agents/skills/robotfile-static-embed/SKILL.md",
            ".docs/mqtt-topics.md",
            ".docs/bare-metal-c.md",
            ".docs/hardware-compatibility.md",
            ".docs/project-package.md",
            ".docs/toolchains.md",
            ".vscode/tasks.json",
            ".vscode/extensions.json",
            ".vscode/c_cpp_properties.json",
            ".vscode/settings.json",
            "src/main.c",
            "src/robotfile.h",
            "src/bsp.c",
            "include/bsp.h",
            "include/broker_config.h",
        }
        assert required <= relative

        robotfile_source = archive.read(f"{root}/src/robotfile.h").decode("utf-8")
        extracted = extract_static_robotfile(robotfile_source)
        assert extracted.robotfile.hardware == "BOIL_BOARD"
        assert extracted.robotfile.firmware_version == "1.2.3"

        main = archive.read(f"{root}/src/main.c").decode("utf-8")
        assert '#include "robotfile.h"' in main
        assert '#include "broker_config.h"' in main
        assert "ROBOTFILE_YAML[] =" not in main

        manifest = json.loads(archive.read(f"{root}/project.json"))
        assert manifest["format"] == "device-manager-simulator-project"
        assert manifest["source"] == "boilerplate"
        assert manifest["project"]["firmwareCode"] == "BOIL01"
        assert manifest["project"]["hardware"] == "BOIL_BOARD"
        assert manifest["project"]["firmwareVersion"] == "1.2.3"
        assert manifest["layout"]["main.c"] == "src/main.c"

        makefile = archive.read(f"{root}/Makefile").decode("utf-8")
        assert ".DEFAULT_GOAL := help" in makefile
        assert "HW        ?= BOIL_BOARD" in makefile
        assert "write_flash" in makefile
        assert "RPI_PICO" in makefile
        assert "flash: build" in makefile

        tasks = json.loads(archive.read(f"{root}/.vscode/tasks.json"))
        flash_task = next(t for t in tasks["tasks"] if t["label"] == "Firmware: flash")
        assert flash_task["group"] == {"kind": "build", "isDefault": True}

        text = "\n".join(archive.read(name).decode("utf-8") for name in names)
        assert "{{" not in text
        assert "magicbox.local" in text
        assert "192.168." not in text


def test_firmware_boilerplate_missing_template_and_missing_firmware(
    client, monkeypatch, tmp_path
) -> None:
    hardware = _hardware(client, "NO_TEMPLATE_BOARD")
    firmware = _firmware(client, hardware["id"], code="NOTMP1")

    missing = client.get("/api/v1/firmware/00000000-0000-4000-8000-000000000000/boilerplate")
    assert missing.status_code == 404
    assert missing.json()["code"] == "firmware_not_found"

    monkeypatch.setattr(package_module, "SKELETON_DIR", tmp_path / "absent")
    unavailable = client.get(f"/api/v1/firmware/{firmware['id']}/boilerplate")
    assert unavailable.status_code == 500
    assert unavailable.json()["code"] == "boilerplate_template_unavailable"
