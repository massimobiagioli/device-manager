"""Firmware templates and RobotFile documents for simulator hardware boards."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.service import natural_version_key
from app.descriptor import parse_robotfile_yaml
from app.descriptor.parser import canonical_yaml
from app.persistence.models import Firmware, Hardware

CPP_LANGUAGE = "cpp"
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
    return PYTHON_LANGUAGE if hardware_code.upper() == "RPI_PICO" else CPP_LANGUAGE


def robotfile_name_for_hardware(hardware_code: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", hardware_code.lower()).strip("-") or "board"
    name = f"sim-{slug}"
    return name[:63].rstrip("-") or "sim-board"


def firmware_code(hardware_code: str, firmware_version: str) -> str:
    language = language_for_hardware(hardware_code)
    if language == PYTHON_LANGUAGE:
        return (
            f"# Device Manager Firmware Template - {hardware_code} {firmware_version}\n"
            "# Virtual firmware compiled by the Device Manager circuit simulator (test-lab).\n"
            "from machine import Pin\n"
            "import time\n"
            "\n"
            "RELAY = Pin(15, Pin.OUT)\n"
            "SENSOR_PIN = 26\n"
            "\n"
            "\n"
            "def read_temperature():\n"
            "    return 24.5\n"
            "\n"
            "\n"
            "def main():\n"
            "    while True:\n"
            "        relay_on = RELAY.value() == 1\n"
            '        print("telemetry", read_temperature(), relay_on)\n'
            "        time.sleep(1)\n"
            "\n"
            "\n"
            'if __name__ == "__main__":\n'
            "    main()\n"
        )
    return (
        f"// Device Manager Firmware Template - {hardware_code} {firmware_version}\n"
        "// Virtual firmware compiled by the Device Manager circuit simulator (test-lab).\n"
        "#include <Arduino.h>\n"
        "\n"
        "constexpr int RELAY_PIN = D1;\n"
        "constexpr int SENSOR_PIN = A0;\n"
        "\n"
        "void setup() {\n"
        "  pinMode(RELAY_PIN, OUTPUT);\n"
        "  Serial.begin(115200);\n"
        "}\n"
        "\n"
        "void loop() {\n"
        "  const float temperature = 24.5f;\n"
        "  const bool relayOn = digitalRead(RELAY_PIN) == HIGH;\n"
        '  Serial.printf("telemetry temperature=%.2f relay_on=%d\\n", '
        "temperature, relayOn ? 1 : 0);\n"
        "  delay(1000);\n"
        "}\n"
    )


def build_template(
    hardware_code: str,
    firmware_version: str,
    *,
    hardware_description: str = "",
    firmware_description: str = "",
) -> FirmwareTemplate:
    language = language_for_hardware(hardware_code)
    return FirmwareTemplate(
        id=f"{hardware_code}:{firmware_version}",
        hardware=hardware_code,
        firmware_version=firmware_version,
        language=language,
        code=firmware_code(hardware_code, firmware_version),
        description=f"Template {language} per {hardware_code} {firmware_version}",
        robotfile_name=robotfile_name_for_hardware(hardware_code),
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


def build_robotfile(hardware_code: str, firmware_version: str):
    raw_yaml = canonical_yaml(robotfile_document(hardware_code, firmware_version))
    return parse_robotfile_yaml(raw_yaml)
