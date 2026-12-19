"""Circuit <-> hardware/firmware/static RobotFile compatibility validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.simulator.boards import (
    BREADBOARD_MAX_COLUMNS,
    BREADBOARD_MAX_ROWS,
    BREADBOARD_MIN_COLUMNS,
    BREADBOARD_MIN_ROWS,
    COMPONENT_PORTS,
    breadboard_ports_for,
    canonical_port_id,
    component_ports,
    pin_exists,
)
from app.simulator.c_source import CSourceError, extract_pin_uses, tokenize_c
from app.simulator.robotfile import (
    RobotFileExtractionError,
    StaticRobotFile,
    extract_static_robotfile,
)

SUPPORTED_LANGUAGE = "c"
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
        properties = raw.get("properties")
        if properties is not None and not isinstance(properties, dict):
            errors.append(f"Componente `{component_id}`: `properties` non valide.")
            properties = {}
        if kind == "breadboard" and isinstance(properties, dict):
            rows = properties.get("rows", 10)
            columns = properties.get("columns", 30)
            if (
                isinstance(rows, bool)
                or not isinstance(rows, int)
                or rows < BREADBOARD_MIN_ROWS
                or rows > BREADBOARD_MAX_ROWS
            ):
                errors.append(
                    f"Breadboard `{component_id}`: righe non valide (ammesse "
                    f"{BREADBOARD_MIN_ROWS}..{BREADBOARD_MAX_ROWS})."
                )
            if (
                isinstance(columns, bool)
                or not isinstance(columns, int)
                or columns < BREADBOARD_MIN_COLUMNS
                or columns > BREADBOARD_MAX_COLUMNS
            ):
                errors.append(
                    f"Breadboard `{component_id}`: colonne non valide (ammesse "
                    f"{BREADBOARD_MIN_COLUMNS}..{BREADBOARD_MAX_COLUMNS})."
                )
            orientation = properties.get("orientation", "horizontal")
            if orientation not in ("horizontal", "vertical"):
                errors.append(
                    f"Breadboard `{component_id}`: orientamento non valido "
                    "(ammessi horizontal, vertical)."
                )
            show_labels = properties.get("showLabels", True)
            if not isinstance(show_labels, bool):
                errors.append(f"Breadboard `{component_id}`: showLabels deve essere booleano.")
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
            properties = (
                component.get("properties") if isinstance(component.get("properties"), dict) else {}
            )
            if kind == "board":
                allowed = component_ports("board", hardware)
                if canonical_port_id(hardware, port_id) not in allowed:
                    errors.append(
                        f"Filo {label}: pin `{port_id}` inesistente sulla board `{hardware}`."
                    )
            elif kind == "breadboard":
                allowed = breadboard_ports_for(properties)  # type: ignore[arg-type]
                if port_id.upper() not in allowed:
                    errors.append(
                        f"Filo {label}: foro `{port_id}` inesistente sulla breadboard "
                        f"`{component_id}`."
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
        bends = wire.get("bends", [])
        if bends is None:
            bends = []
        if not isinstance(bends, list):
            errors.append(f"Filo {label}: `bends` deve essere una lista.")
        else:
            if len(bends) > 4:
                errors.append(f"Filo {label}: massimo 4 pieghe.")
            seen_bends: set[str] = set()
            for bend in bends:
                if not isinstance(bend, dict):
                    errors.append(f"Filo {label}: piega non valida.")
                    continue
                bend_id = bend.get("id")
                if not isinstance(bend_id, str) or not bend_id:
                    errors.append(f"Filo {label}: piega senza id valido.")
                elif bend_id in seen_bends:
                    errors.append(f"Filo {label}: ID piega duplicato `{bend_id}`.")
                else:
                    seen_bends.add(bend_id)
                bx, by = bend.get("x"), bend.get("y")
                if (
                    isinstance(bx, bool)
                    or isinstance(by, bool)
                    or not isinstance(bx, (int, float))
                    or not isinstance(by, (int, float))
                    or not (-10000 <= float(bx) <= 10000 and -10000 <= float(by) <= 10000)
                ):
                    errors.append(f"Filo {label}: coordinate piega non valide.")

    seen_component_board: dict[str, str] = {}
    seen_component_pins: set[str] = set()
    for breadboard_id, raw in by_id.items():
        if raw.get("kind") != "breadboard":
            continue
        holes = raw.get("holes")
        if holes is None:
            continue
        label = f"Breadboard `{breadboard_id}`"
        if not isinstance(holes, list):
            errors.append(f"{label}: `holes` deve essere una lista.")
            continue
        board_props = raw.get("properties") if isinstance(raw.get("properties"), dict) else {}
        valid_hole_ids = set(breadboard_ports_for(board_props))  # type: ignore[arg-type]
        seen_hole_ids: set[str] = set()
        for index, hole in enumerate(holes):
            hole_label = f"{label} foro #{index + 1}"
            if not isinstance(hole, dict):
                errors.append(f"{hole_label}: foro non valido.")
                continue
            hole_id = hole.get("id")
            if not isinstance(hole_id, str) or not hole_id:
                errors.append(f"{hole_label}: `id` mancante.")
                continue
            canonical_hole = hole_id.upper()
            if canonical_hole not in valid_hole_ids:
                errors.append(
                    f"{hole_label}: foro `{hole_id}` inesistente sulla breadboard "
                    f"`{breadboard_id}`."
                )
                continue
            if canonical_hole in seen_hole_ids:
                errors.append(f"{hole_label}: foro duplicato `{hole_id}`.")
                continue
            seen_hole_ids.add(canonical_hole)
            occupant = hole.get("occupant")
            if occupant is None:
                continue
            if not isinstance(occupant, dict):
                errors.append(f"{hole_label}: occupant non valido.")
                continue
            component_id = occupant.get("componentId")
            port_id = occupant.get("portId")
            target = by_id.get(component_id) if isinstance(component_id, str) else None
            if target is None:
                errors.append(
                    f"{hole_label}: occupant con componente inesistente `{component_id}`."
                )
                continue
            target_kind = target.get("kind")
            if target_kind in ("board", "breadboard"):
                errors.append(
                    f"{hole_label}: il componente `{component_id}` non può occupare un foro "
                    "(board e breadboard non sono innestabili)."
                )
                continue
            allowed_pins = COMPONENT_PORTS.get(str(target_kind), ())
            if not isinstance(port_id, str) or port_id not in allowed_pins:
                errors.append(
                    f"{hole_label}: pin `{port_id}` inesistente sul componente "
                    f"`{component_id}` ({target_kind})."
                )
                continue
            mounted_on = seen_component_board.get(str(component_id))
            if mounted_on is not None and mounted_on != breadboard_id:
                errors.append(
                    f"{hole_label}: il componente `{component_id}` è già innestato su "
                    f"un'altra breadboard (`{mounted_on}`)."
                )
                continue
            pin_key = f"{component_id}:{port_id}"
            if pin_key in seen_component_pins:
                errors.append(
                    f"{hole_label}: il pin `{component_id}:{port_id}` occupa già un altro foro."
                )
                continue
            seen_component_board[str(component_id)] = str(breadboard_id)
            seen_component_pins.add(pin_key)
        missing = sorted(valid_hole_ids - seen_hole_ids)
        if missing:
            preview = ", ".join(missing[:8]) + (
                f" … (+{len(missing) - 8})" if len(missing) > 8 else ""
            )
            errors.append(
                f"{label}: collezione `holes` incompleta; mancano {len(missing)} fori ({preview})."
            )
    return errors


def _firmware_pin_errors(code: str, hardware: str) -> list[str]:
    errors: list[str] = []
    try:
        uses, _defines = extract_pin_uses(code)
    except CSourceError as exc:
        return [f"Riga {exc.line}: {exc.message}"]
    for use in uses:
        if not pin_exists(hardware, use.value):
            errors.append(
                f"Riga {use.line}: pin firmware `{use.value}` inesistente sulla board `{hardware}`."
            )
    return errors


def _string_literals(code: str) -> set[str]:
    try:
        tokens = tokenize_c(code)
    except CSourceError:
        return set()
    return {token.value for token in tokens if token.kind == "STRING"}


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
                "referenziato dal firmware C bare-metal."
            )
    for command in descriptor.commands:
        if command.name not in literals:
            errors.append(
                f"Il comando `{command.name}` dichiarato nel RobotFile statico non è "
                "referenziato dal firmware C bare-metal."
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
            "essere C11 bare-metal (`c`), non Arduino/C++ o MicroPython. Seleziona un "
            "template C bare-metal o rigeneralo."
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
