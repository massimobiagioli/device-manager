"""Circuit <-> hardware/firmware/static RobotFile compatibility validation."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any

from app.simulator.boards import COMPONENT_PORTS, component_ports, pin_exists
from app.simulator.robotfile import (
    RobotFileExtractionError,
    StaticRobotFile,
    extract_static_robotfile,
)

SUPPORTED_LANGUAGE = "python"
ALLOWED_COMPONENT_KINDS = frozenset(
    {"breadboard", "board", "led", "resistor", "pushbutton", "power"}
)


@dataclass
class CompatibilityResult:
    language: str
    errors: list[str] = field(default_factory=list)
    robotfile: StaticRobotFile | None = None

    @property
    def valid(self) -> bool:
        return not self.errors


def _circuit_errors(circuit: dict[str, Any], hardware: str) -> list[str]:
    errors: list[str] = []
    components = circuit.get("components")
    wires = circuit.get("wires")
    if not isinstance(components, list):
        return ["Il circuito non contiene l'elenco `components`."]
    if wires is None:
        wires = []
    if not isinstance(wires, list):
        return ["Il circuito non contiene l'elenco `wires`."]

    by_id: dict[str, dict[str, Any]] = {}
    boards: list[dict[str, Any]] = []
    for index, raw in enumerate(components):
        if not isinstance(raw, dict):
            errors.append(f"Componente #{index + 1} non valido.")
            continue
        component_id = raw.get("id")
        kind = raw.get("kind")
        if not isinstance(component_id, str) or not component_id:
            errors.append(f"Componente #{index + 1} senza id valido.")
            continue
        if component_id in by_id:
            errors.append(f"ID componente duplicato: `{component_id}`.")
        if not isinstance(kind, str) or kind not in ALLOWED_COMPONENT_KINDS:
            errors.append(
                f"Widget `{kind}` non supportato sul componente `{component_id}` "
                "(ammessi: breadboard, board, led, resistor, pushbutton, power)."
            )
            continue
        by_id[component_id] = raw
        if kind == "board":
            boards.append(raw)

    if len(boards) != 1:
        errors.append(
            f"Il circuito deve contenere esattamente una board coerente con l'hardware "
            f"`{hardware}`."
        )
    for board in boards:
        board_hardware = board.get("hardware")
        if not isinstance(board_hardware, str) or not board_hardware:
            errors.append(
                f"La board `{board.get('id')}` deve dichiarare l'hardware selezionato `{hardware}`."
            )
        elif board_hardware != hardware:
            errors.append(
                f"Board `{board.get('id')}` incompatibile: hardware `{board_hardware}` "
                f"diverso da `{hardware}`."
            )

    for index, wire in enumerate(wires):
        if not isinstance(wire, dict):
            errors.append(f"Filo #{index + 1} non valido.")
            continue
        wire_id = wire.get("id")
        label = f"`{wire_id}`" if isinstance(wire_id, str) and wire_id else f"#{index + 1}"
        endpoints: list[tuple[str, Any]] = []
        for side in ("from", "to"):
            endpoint = wire.get(side)
            if not isinstance(endpoint, dict):
                errors.append(f"Filo {label}: estremità `{side}` mancante.")
                continue
            component_id = endpoint.get("componentId")
            port_id = endpoint.get("portId")
            component = by_id.get(component_id) if isinstance(component_id, str) else None
            if component is None:
                errors.append(
                    f"Filo {label}: il campo `{side}` punta al componente inesistente "
                    f"`{component_id}`."
                )
                continue
            if not isinstance(port_id, str) or not port_id:
                errors.append(f"Filo {label}: porta mancante su `{component_id}`.")
                continue
            kind = component["kind"]
            if kind == "board":
                allowed = component_ports("board", hardware)
                if port_id not in allowed:
                    errors.append(
                        f"Filo {label}: pin `{port_id}` inesistente sulla board `{hardware}`."
                    )
            else:
                allowed = COMPONENT_PORTS.get(kind, ())
                if port_id not in allowed:
                    errors.append(
                        f"Filo {label}: porta `{port_id}` inesistente sul componente "
                        f"`{component_id}` ({kind})."
                    )
            endpoints.append((side, (component_id, port_id)))
        if len(endpoints) == 2 and endpoints[0][1] == endpoints[1][1]:
            errors.append(f"Filo {label}: non può collegare una porta a sé stessa.")
    return errors


def _firmware_pin_errors(code: str, hardware: str) -> list[str]:
    errors: list[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return errors
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = (
            func.id
            if isinstance(func, ast.Name)
            else func.attr
            if isinstance(func, ast.Attribute)
            else None
        )
        if name != "Pin":
            continue
        argument: ast.expr | None = node.args[0] if node.args else None
        if argument is None:
            for keyword in node.keywords:
                if keyword.arg in {"id", "pin"}:
                    argument = keyword.value
                    break
        if argument is None:
            continue
        value: object
        if isinstance(argument, ast.Constant) and isinstance(argument.value, (str, int)):
            value = argument.value
        else:
            errors.append(
                f"Riga {node.lineno}: il pin usato da `Pin(...)` non è una costante "
                f"verificabile sul pinout di `{hardware}`."
            )
            continue
        if not pin_exists(hardware, value):  # type: ignore[arg-type]
            errors.append(
                f"Riga {node.lineno}: pin firmware `{value}` inesistente sulla board `{hardware}`."
            )
    return errors


def _string_literals(code: str) -> set[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return set()
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def _descriptor_coherence_errors(
    robotfile: StaticRobotFile, code: str, hardware: str, firmware_version: str
) -> list[str]:
    errors: list[str] = []
    descriptor = robotfile.robotfile
    if descriptor.hardware != hardware:
        errors.append(
            f"RobotFile statico incompatibile: `hardware` è `{descriptor.hardware}` "
            f"ma il progetto seleziona `{hardware}`."
        )
    if descriptor.firmware_version != firmware_version:
        errors.append(
            f"RobotFile statico incompatibile: `firmware_version` è "
            f"`{descriptor.firmware_version}` ma il progetto seleziona "
            f"`{firmware_version}`."
        )
    literals = _string_literals(code)
    for channel in descriptor.channels:
        if channel.name not in literals:
            errors.append(
                f"Il canale `{channel.name}` dichiarato nel RobotFile statico non è "
                "referenziato dal firmware MicroPython."
            )
    for command in descriptor.commands:
        if command.name not in literals:
            errors.append(
                f"Il comando `{command.name}` dichiarato nel RobotFile statico non è "
                "referenziato dal firmware MicroPython."
            )
    return errors


def validate_project_compatibility(
    *,
    hardware: str,
    firmware_version: str,
    language: str | None,
    code: str,
    circuit: dict[str, Any] | None = None,
    require_circuit: bool = False,
) -> CompatibilityResult:
    """Validate one simulator project against catalog selection and static RobotFile."""
    resolved = language or SUPPORTED_LANGUAGE
    result = CompatibilityResult(language=resolved)
    if resolved != SUPPORTED_LANGUAGE:
        result.errors.append(
            f"Linguaggio firmware non supportato `{resolved}`: tutti i progetti devono "
            "essere MicroPython (`python`). Seleziona un template MicroPython o rigeneralo."
        )
        return result

    try:
        static_robotfile = extract_static_robotfile(code)
    except RobotFileExtractionError as exc:
        result.errors.append(exc.message)
        static_robotfile = None
    else:
        result.robotfile = static_robotfile
        result.errors.extend(
            _descriptor_coherence_errors(static_robotfile, code, hardware, firmware_version)
        )

    if circuit is not None:
        result.errors.extend(_circuit_errors(circuit, hardware))
    elif require_circuit:
        result.errors.append(
            "Il circuito è obbligatorio: aggiungi una board coerente con hardware, "
            "firmware e pin del progetto."
        )
    result.errors.extend(_firmware_pin_errors(code, hardware))
    return result
