"""Hardware board pinouts shared by simulator validation and the assistant.

The simulator exposes a stable logical pin set for every board (the pins drawn
by the current workbench) plus the board-specific aliases used by the firmware
templates. Kept in sync with frontend/src/simulator/circuit.ts where the UI
draws the logical pins.
"""

from __future__ import annotations

COMPONENT_PORTS: dict[str, tuple[str, ...]] = {
    "breadboard": ("a1", "a2", "a3", "a4", "a5", "b1", "b2", "b3", "b4", "b5"),
    "led": ("a", "k"),
    "resistor": ("p1", "p2"),
    "pushbutton": ("p1", "p2"),
    "power": ("minus", "plus"),
}

LOGICAL_BOARD_PORTS = ("3V3", "GND", "D1", "D2", "A0")

_DEFAULT_ALIASES: dict[str, int | None] = {
    "3V3": None,
    "GND": None,
    "D1": 1,
    "D2": 2,
    "A0": 0,
}


def _with_logical(extra: dict[str, int | None]) -> dict[str, int | None]:
    aliases = dict(_DEFAULT_ALIASES)
    aliases.update(extra)
    return aliases


_BOARD_PIN_ALIASES: dict[str, dict[str, int | None]] = {
    # NodeMCU/LoLin ESP8266 pin labels and GPIO aliases.
    "esp8266": _with_logical(
        {
            **{
                f"D{i}": gpio
                for i, gpio in {
                    0: 16,
                    1: 5,
                    2: 4,
                    3: 0,
                    4: 2,
                    5: 14,
                    6: 12,
                    7: 13,
                    8: 15,
                }.items()
            },
            "RX": 3,
            "TX": 1,
            "EN": None,
            "RST": None,
            "VIN": None,
            "A0": 0,
        }
    ),
    # ESP32-C3 dev-board labels (GPIO0..GPIO10 exposed as D0..D10).
    "esp32_c3": _with_logical(
        {
            **{f"D{i}": i for i in range(11)},
            "RX": 20,
            "TX": 21,
            "EN": None,
            "BOOT": 9,
        }
    ),
    # Raspberry Pi Pico GPIO aliases; D1/D2/A0 are simulator logical aliases.
    "rpi_pico": _with_logical(
        {
            **{f"GP{i}": i for i in range(29)},
            "VBUS": None,
            "VSYS": None,
            "3V3_EN": None,
            "RUN": None,
        }
    ),
    # Legacy test fixture code used by older catalog tests.
    "esp32": _with_logical({**{f"D{i}": i + 1 for i in range(1, 9)}, "A0": 0}),
}


def hardware_key(hardware: str) -> str:
    return hardware.strip().lower().replace("-", "_")


def board_pin_aliases(hardware: str) -> dict[str, int | None]:
    return dict(_BOARD_PIN_ALIASES.get(hardware_key(hardware), _DEFAULT_ALIASES))


def board_ports(hardware: str) -> tuple[str, ...]:
    return tuple(board_pin_aliases(hardware).keys())


def component_ports(kind: str, hardware: str | None = None) -> tuple[str, ...]:
    if kind == "board":
        if not hardware:
            return LOGICAL_BOARD_PORTS
        return board_ports(hardware)
    return COMPONENT_PORTS.get(kind, ())


def pin_exists(hardware: str, pin: str | int) -> bool:
    aliases = board_pin_aliases(hardware)
    if isinstance(pin, bool):
        return False
    if isinstance(pin, int):
        return any(value == pin for value in aliases.values() if value is not None)
    text = str(pin).strip()
    if text in aliases:
        return True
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
