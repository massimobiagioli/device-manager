"""Firmware templates and RobotFile documents for simulator hardware boards."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.service import natural_version_key
from app.descriptor.parser import canonical_yaml
from app.persistence.models import Firmware, Hardware
from app.simulator.robotfile import extract_static_robotfile

PYTHON_LANGUAGE = "python"


@dataclass(frozen=True)
class FirmwareTemplate:
    id: str
    hardware: str
    firmware_version: str
    language: str
    code: str
    description: str
    robotfile_name: str
    hardware_description: str = ""
    firmware_description: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "hardware": self.hardware,
            "firmware_version": self.firmware_version,
            "language": self.language,
            "code": self.code,
            "description": self.description,
            "robotfile_name": self.robotfile_name,
            "hardware_description": self.hardware_description,
            "firmware_description": self.firmware_description,
        }


def language_for_hardware(hardware_code: str) -> str:
    """All simulator firmware projects are MicroPython."""
    return PYTHON_LANGUAGE


def robotfile_name_for_hardware(hardware_code: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", hardware_code.lower()).strip("-") or "board"
    name = f"sim-{slug}"
    return name[:63].rstrip("-") or "sim-board"


def _recipe_code(hardware_code: str, firmware_version: str) -> str:
    from app.simulator.boards import firmware_pins

    relay_pin, sensor_pin = firmware_pins(hardware_code)
    return (
        f"# Device Manager Firmware Template - {hardware_code} {firmware_version}\n"
        "# Progetto MicroPython con RobotFile statico (YAML v1) incorporato.\n"
        "from machine import Pin\n"
        "import time\n"
        "\n"
        f'TELEMETRY_CHANNEL = "telemetry"\n'
        f'COMMAND_SET_RELAY = "set_relay"\n'
        f'COMMAND_READ_SENSOR = "read_sensor"\n'
        "\n"
        f"RELAY = Pin({relay_pin}, Pin.OUT)\n"
        f"SENSOR_PIN = {sensor_pin}\n"
        "\n"
        "\n"
        "def read_temperature():\n"
        "    return 24.5\n"
        "\n"
        "\n"
        "def handle_command(name, params):\n"
        "    if name == COMMAND_SET_RELAY:\n"
        '        RELAY.value(1 if params.get("on") else 0)\n'
        "        return True\n"
        "    if name == COMMAND_READ_SENSOR:\n"
        "        return read_temperature()\n"
        "    return False\n"
        "\n"
        "\n"
        "def main():\n"
        "    while True:\n"
        "        relay_on = RELAY.value() == 1\n"
        "        print(TELEMETRY_CHANNEL, read_temperature(), relay_on)\n"
        "        time.sleep(1)\n"
        "\n"
        "\n"
        'if __name__ == "__main__":\n'
        "    main()\n"
    )


def firmware_code(hardware_code: str, firmware_version: str) -> str:
    yaml_source = canonical_yaml(robotfile_document(hardware_code, firmware_version))
    return f'ROBOTFILE_YAML = """\n{yaml_source}"""\n\n' + _recipe_code(
        hardware_code, firmware_version
    )


def build_template(
    hardware_code: str,
    firmware_version: str,
    *,
    hardware_description: str = "",
    firmware_description: str = "",
) -> FirmwareTemplate:
    language = language_for_hardware(hardware_code)
    code = firmware_code(hardware_code, firmware_version)
    static_robotfile = extract_static_robotfile(code).robotfile
    return FirmwareTemplate(
        id=f"{hardware_code}:{firmware_version}",
        hardware=hardware_code,
        firmware_version=firmware_version,
        language=language,
        code=code,
        description=f"Template MicroPython per {hardware_code} {firmware_version}",
        robotfile_name=static_robotfile.name,
        hardware_description=hardware_description,
        firmware_description=firmware_description,
    )


def list_templates(session: Session) -> list[FirmwareTemplate]:
    rows = session.execute(
        select(Hardware, Firmware)
        .join(Firmware, Firmware.hardware_id == Hardware.id)
        .where(Hardware.active.is_(True), Firmware.active.is_(True))
    ).all()
    rows = sorted(rows, key=lambda pair: (pair[0].code, natural_version_key(pair[1].version)))
    return [
        build_template(
            hardware.code,
            firmware.version,
            hardware_description=hardware.description,
            firmware_description=firmware.description,
        )
        for hardware, firmware in rows
    ]


def template_for_hardware(
    session: Session, hardware_code: str, firmware_version: str
) -> FirmwareTemplate | None:
    row = session.execute(
        select(Hardware, Firmware)
        .join(Firmware, Firmware.hardware_id == Hardware.id)
        .where(
            Hardware.code == hardware_code,
            Firmware.version == firmware_version,
            Hardware.active.is_(True),
            Firmware.active.is_(True),
        )
    ).first()
    if row is None:
        return None
    hardware, firmware = row
    return build_template(
        hardware.code,
        firmware.version,
        hardware_description=hardware.description,
        firmware_description=firmware.description,
    )


def robotfile_document(hardware_code: str, firmware_version: str) -> dict[str, object]:
    return {
        "robotfile": "1",
        "name": robotfile_name_for_hardware(hardware_code),
        "description": (
            f"Simulated {hardware_code} board on firmware {firmware_version} "
            "(circuit simulator virtual device)."
        ),
        "hardware": hardware_code,
        "firmware_version": firmware_version,
        "heartbeat_interval_s": 30,
        "channels": [
            {
                "name": "telemetry",
                "direction": "uplink",
                "qos": 1,
                "fields": [
                    {
                        "key": "temperature",
                        "type": "number",
                        "unit": "degC",
                        "min": -40,
                        "max": 85,
                        "required": True,
                    },
                    {"key": "relay_on", "type": "boolean", "required": True},
                ],
            }
        ],
        "commands": [
            {
                "name": "set_relay",
                "description": "Switch the simulated relay on or off.",
                "timeout_s": 10,
                "params": [{"name": "on", "type": "boolean", "required": True}],
            },
            {
                "name": "read_sensor",
                "description": "Request an immediate simulated sensor reading.",
                "timeout_s": 5,
                "params": [],
            },
        ],
    }
