"""Hardware board pinouts and breadboard pin model shared by validation and UI.

The simulator exposes every physical pin: the full NodeMCU/LoLin ESP8266
30-pad pinout (2 rows x 15 unique keys with GPIO aliases) and every breadboard
terminal hole (R x C) plus 25 holes on each of the four power rails. Kept in
sync with frontend/src/simulator/circuit.ts where the UI draws the pins.
"""

from __future__ import annotations

from typing import Any

COMPONENT_PORTS: dict[str, tuple[str, ...]] = {
    "led": ("a", "k"),
    "resistor": ("p1", "p2"),
    "pushbutton": ("p1", "p2"),
    "power": ("minus", "plus"),
}

BREADBOARD_MIN_ROWS = 2
BREADBOARD_MAX_ROWS = 10
BREADBOARD_MIN_COLUMNS = 5
BREADBOARD_MAX_COLUMNS = 63
BREADBOARD_RAIL_HOLES = 25
BREADBOARD_ROW_LETTERS = "ABCDEFGHIJ"

# NodeMCU / LoLin ESP8266 reference layout: 2 rows x 15 unique physical pads.
# Display labels repeat (3V3, GND, RSV) so keys stay unique; GPIO aliases map
# the silkscreen Dn names to the SoC GPIO numbers (D4 = GPIO2, etc.).
ESP8266_PINS: tuple[dict[str, object], ...] = (
    {"key": "A0", "label": "A0", "alias": "ADC0", "gpio": 0, "role": "signal"},
    {"key": "RSV1", "label": "RSV", "alias": "riservato", "gpio": None, "role": "control"},
    {"key": "RSV2", "label": "RSV", "alias": "riservato", "gpio": None, "role": "control"},
    {"key": "SD3", "label": "SD3", "alias": "GPIO10", "gpio": 10, "role": "flash"},
    {"key": "SD2", "label": "SD2", "alias": "GPIO9", "gpio": 9, "role": "flash"},
    {"key": "SD1", "label": "SD1", "alias": "GPIO8", "gpio": 8, "role": "flash"},
    {"key": "CMD", "label": "CMD", "alias": "GPIO11", "gpio": 11, "role": "flash"},
    {"key": "SD0", "label": "SD0", "alias": "GPIO7", "gpio": 7, "role": "flash"},
    {"key": "CLK", "label": "CLK", "alias": "GPIO6", "gpio": 6, "role": "flash"},
    {"key": "GND1", "label": "GND", "alias": "terra", "gpio": None, "role": "power"},
    {"key": "3V3_1", "label": "3V3", "alias": "alimentazione", "gpio": None, "role": "power"},
    {"key": "EN", "label": "EN", "alias": "chip enable", "gpio": None, "role": "control"},
    {"key": "RST", "label": "RST", "alias": "reset", "gpio": None, "role": "control"},
    {"key": "GND2", "label": "GND", "alias": "terra", "gpio": None, "role": "power"},
    {"key": "VIN", "label": "VIN", "alias": "alimentazione 5 V", "gpio": None, "role": "power"},
    {"key": "D0", "label": "D0", "alias": "GPIO16", "gpio": 16, "role": "signal"},
    {"key": "D1", "label": "D1", "alias": "GPIO5", "gpio": 5, "role": "signal"},
    {"key": "D2", "label": "D2", "alias": "GPIO4", "gpio": 4, "role": "signal"},
    {"key": "D3", "label": "D3", "alias": "GPIO0", "gpio": 0, "role": "signal"},
    {"key": "D4", "label": "D4", "alias": "GPIO2", "gpio": 2, "role": "signal"},
    {"key": "3V3_2", "label": "3V3", "alias": "alimentazione", "gpio": None, "role": "power"},
    {"key": "GND3", "label": "GND", "alias": "terra", "gpio": None, "role": "power"},
    {"key": "D5", "label": "D5", "alias": "GPIO14", "gpio": 14, "role": "signal"},
    {"key": "D6", "label": "D6", "alias": "GPIO12", "gpio": 12, "role": "signal"},
    {"key": "D7", "label": "D7", "alias": "GPIO13", "gpio": 13, "role": "signal"},
    {"key": "D8", "label": "D8", "alias": "GPIO15", "gpio": 15, "role": "signal"},
    {"key": "RX", "label": "RX", "alias": "GPIO3", "gpio": 3, "role": "signal"},
    {"key": "TX", "label": "TX", "alias": "GPIO1", "gpio": 1, "role": "signal"},
    {"key": "GND4", "label": "GND", "alias": "terra", "gpio": None, "role": "power"},
    {"key": "3V3_3", "label": "3V3", "alias": "alimentazione", "gpio": None, "role": "power"},
)

ESP8266_PIN_KEYS: tuple[str, ...] = tuple(str(pin["key"]) for pin in ESP8266_PINS)
ESP8266_PIN_ALIASES: dict[str, str] = {str(pin["key"]): str(pin["key"]) for pin in ESP8266_PINS}
ESP8266_PIN_ALIASES.update(
    {
        "3V3": "3V3_1",
        "GND": "GND1",
    }
)


def _esp8266_aliases() -> dict[str, int | None]:
    aliases = {str(pin["key"]): pin["gpio"] for pin in ESP8266_PINS}  # type: ignore[misc]
    aliases.update({"3V3": None, "GND": None})
    return aliases


# Other boards keep their exposed pin set; GPIO aliases are accepted by pin_exists.
_BOARD_PIN_ALIASES: dict[str, dict[str, int | None]] = {
    "esp8266": _esp8266_aliases(),
    "esp32_c3": {
        "3V3": None,
        "GND": None,
        "D1": 1,
        "D2": 2,
        "A0": 0,
        **{f"D{i}": i for i in range(11)},
        "RX": 20,
        "TX": 21,
        "EN": None,
        "BOOT": 9,
    },
    "rpi_pico": {
        "3V3": None,
        "GND": None,
        "D1": 1,
        "D2": 2,
        "A0": 0,
        **{f"GP{i}": i for i in range(29)},
        "VBUS": None,
        "VSYS": None,
        "3V3_EN": None,
        "RUN": None,
    },
    # Legacy test fixture code used by older catalog tests.
    "esp32": {
        "3V3": None,
        "GND": None,
        "D1": 1,
        "D2": 2,
        "A0": 0,
        **{f"D{i}": i + 1 for i in range(1, 9)},
    },
}


def hardware_key(hardware: str) -> str:
    return hardware.strip().lower().replace("-", "_")


def board_pin_aliases(hardware: str) -> dict[str, int | None]:
    key = hardware_key(hardware)
    if key == "esp8266":
        return _esp8266_aliases()
    return dict(_BOARD_PIN_ALIASES.get(key, {"3V3": None, "GND": None, "D1": 1, "D2": 2, "A0": 0}))


def board_ports(hardware: str) -> tuple[str, ...]:
    if hardware_key(hardware) == "esp8266":
        return ESP8266_PIN_KEYS
    return tuple(board_pin_aliases(hardware).keys())


def breadboard_value(properties: dict[str, Any] | None, name: str, default: int) -> int:
    raw = (properties or {}).get(name, default)
    if isinstance(raw, bool) or not isinstance(raw, int):
        return default
    return raw


def breadboard_ports(rows: int | None = None, columns: int | None = None) -> tuple[str, ...]:
    """All breadboard pins: R*C terminal holes plus 4 rails x 25 holes."""
    r = 10 if rows is None else rows
    c = 30 if columns is None else columns
    r = max(BREADBOARD_MIN_ROWS, min(BREADBOARD_MAX_ROWS, r))
    c = max(BREADBOARD_MIN_COLUMNS, min(BREADBOARD_MAX_COLUMNS, c))
    ports: list[str] = []
    for row in BREADBOARD_ROW_LETTERS[:r]:
        for col in range(1, c + 1):
            ports.append(f"{row}{col}")
    for prefix in ("T+", "T-", "B+", "B-"):
        for index in range(1, BREADBOARD_RAIL_HOLES + 1):
            ports.append(f"{prefix}{index}")
    return tuple(ports)


def breadboard_ports_for(properties: dict[str, Any] | None) -> tuple[str, ...]:
    return breadboard_ports(
        breadboard_value(properties, "rows", 10),
        breadboard_value(properties, "columns", 30),
    )


def component_ports(
    kind: str,
    hardware: str | None = None,
    properties: dict[str, Any] | None = None,
) -> tuple[str, ...]:
    if kind == "board":
        if not hardware:
            return ("3V3", "GND", "D1", "D2", "A0")
        return board_ports(hardware)
    if kind == "breadboard":
        return breadboard_ports_for(properties)
    return COMPONENT_PORTS.get(kind, ())


def canonical_port_id(hardware: str, port_id: str) -> str:
    if hardware_key(hardware) == "esp8266":
        return ESP8266_PIN_ALIASES.get(port_id, port_id)
    return port_id


def pin_exists(hardware: str, pin: str | int) -> bool:
    aliases = board_pin_aliases(hardware)
    if isinstance(pin, bool):
        return False
    if isinstance(pin, int):
        return any(value == pin for value in aliases.values() if value is not None)
    text = str(pin).strip()
    if text in aliases:
        return True
    upper = text.upper()
    if upper.startswith("GPIO") and upper[4:].isdigit():
        return upper[4:] == "0" or pin_exists(hardware, int(upper[4:]))
    if text.isdigit():
        return pin_exists(hardware, int(text))
    return False


def firmware_pins(hardware: str) -> tuple[int, int]:
    """Return the (relay, sensor) numeric pins used by the app templates."""
    key = hardware_key(hardware)
    if key == "esp8266":
        return 5, 0
    if key == "esp32_c3":
        return 2, 1
    if key == "rpi_pico":
        return 15, 26
    if key == "esp32":
        return 2, 0
    return 1, 0
