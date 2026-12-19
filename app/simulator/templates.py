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

C_LANGUAGE = "c"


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
    firmware_code: str = ""

    def to_dict(self) -> dict[str, str | None]:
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
            "firmware_code": self.firmware_code or None,
        }


def language_for_hardware(hardware_code: str) -> str:
    """All simulator firmware projects are C11 bare-metal."""
    return C_LANGUAGE


def robotfile_name_for_hardware(hardware_code: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", hardware_code.lower()).strip("-") or "board"
    name = f"sim-{slug}"
    return name[:63].rstrip("-") or "sim-board"


def _c_string_literal(text: str) -> str:
    escaped = (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _recipe_code(hardware_code: str, firmware_version: str) -> str:
    from app.simulator.boards import firmware_pins

    relay_pin, sensor_pin = firmware_pins(hardware_code)
    return (
        f"/* Device Manager Firmware Template - {hardware_code} {firmware_version}\n"
        " * C11 bare-metal project with static RobotFile (YAML v1).\n"
        " * BSP boundary: startup, superloop and GPIO logic are ours; bsp.h wraps the\n"
        " * minimal GPIO/timer/transport layer, while Wi-Fi/TLS stay in vendor/ROM.\n"
        " */\n"
        "#include <stdint.h>\n"
        "#include <stdbool.h>\n"
        "#include <string.h>\n"
        '#include "bsp.h"\n'
        "\n"
        'static const char TELEMETRY_CHANNEL[] = "telemetry";\n'
        'static const char COMMAND_SET_RELAY[] = "set_relay";\n'
        'static const char COMMAND_READ_SENSOR[] = "read_sensor";\n'
        f"#define RELAY_PIN {relay_pin}u\n"
        f"#define SENSOR_PIN {sensor_pin}u\n"
        "\n"
        "{robotfile_declaration}"
        "\n"
        "static volatile bool g_relay_on = false;\n"
        "\n"
        "static int32_t read_temperature(void) {\n"
        "    (void)SENSOR_PIN;\n"
        "    return 245; /* 24.5 degC in tenths */\n"
        "}\n"
        "\n"
        "static void handle_command(const char *name, bool relay_on) {\n"
        "    if (strcmp(name, COMMAND_SET_RELAY) == 0) {\n"
        "        g_relay_on = relay_on;\n"
        "        bsp_gpio_write(RELAY_PIN, relay_on ? BSP_GPIO_HIGH : BSP_GPIO_LOW);\n"
        "        bsp_transport_command_result(name, true);\n"
        "        return;\n"
        "    }\n"
        "    if (strcmp(name, COMMAND_READ_SENSOR) == 0) {\n"
        "        bsp_telemetry_send(TELEMETRY_CHANNEL, read_temperature(), g_relay_on);\n"
        "        bsp_transport_command_result(name, true);\n"
        "        return;\n"
        "    }\n"
        "    bsp_transport_command_result(name, false);\n"
        "}\n"
        "\n"
        "int main(void) {\n"
        "    uint32_t last_telemetry = 0u;\n"
        "    char command[24];\n"
        "\n"
        "    bsp_init();\n"
        "    bsp_gpio_init(RELAY_PIN, BSP_GPIO_MODE_OUTPUT);\n"
        "    bsp_gpio_init(SENSOR_PIN, BSP_GPIO_MODE_INPUT);\n"
        "    bsp_gpio_write(RELAY_PIN, BSP_GPIO_LOW);\n"
        "\n"
        "    for (;;) {\n"
        "        if (bsp_transport_poll_command(command, sizeof(command))) {\n"
        "            bool relay_on = g_relay_on;\n"
        "            handle_command(command, relay_on);\n"
        "            bsp_transport_command_ack(command, true);\n"
        "        }\n"
        "        uint32_t now = bsp_timer_ticks();\n"
        "        if ((uint32_t)(now - last_telemetry) >= 1000u) {\n"
        "            last_telemetry = now;\n"
        "            g_relay_on = bsp_gpio_read(RELAY_PIN) != BSP_GPIO_LOW;\n"
        "            bsp_telemetry_send(TELEMETRY_CHANNEL, read_temperature(), g_relay_on);\n"
        "        }\n"
        "        bsp_watchdog_kick();\n"
        "        bsp_timer_delay_ms(10u);\n"
        "    }\n"
        "    return 0;\n"
        "}\n"
    )


def firmware_code(hardware_code: str, firmware_version: str) -> str:
    yaml_source = canonical_yaml(robotfile_document(hardware_code, firmware_version))
    declaration = f"static const char ROBOTFILE_YAML[] = {_c_string_literal(yaml_source)};\n"
    return _recipe_code(hardware_code, firmware_version).replace(
        "{robotfile_declaration}", declaration
    )


def build_template(
    hardware_code: str,
    firmware_version: str,
    *,
    hardware_description: str = "",
    firmware_description: str = "",
    catalog_code: str = "",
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
        description=f"Template C bare-metal per {hardware_code} {firmware_version}",
        robotfile_name=static_robotfile.name,
        hardware_description=hardware_description,
        firmware_description=firmware_description,
        firmware_code=catalog_code,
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
            catalog_code=firmware.code,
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
        catalog_code=firmware.code,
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
