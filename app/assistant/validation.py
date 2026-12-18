"""Server-side validation and normalization of assistant proposals."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.assistant.schemas import (
    AssistantComponent,
    AssistantProposal,
    AssistantTemplateInfo,
    AssistantWire,
)
from app.simulator.boards import COMPONENT_PORTS, component_ports
from app.simulator.compatibility import validate_project_compatibility
from app.simulator.compiler import compile_firmware

ALLOWED_PROPERTIES: dict[str, tuple[str, ...]] = {
    "breadboard": ("breadboardColor",),
    "board": ("boardColor",),
    "led": ("color",),
    "resistor": ("resistanceOhm",),
    "pushbutton": ("color", "contactType"),
    "power": ("voltage",),
}
DEFAULT_PROPERTIES: dict[str, dict[str, object]] = {
    "breadboard": {"breadboardColor": "white"},
    "board": {"boardColor": "blue"},
    "led": {"color": "red"},
    "resistor": {"resistanceOhm": 220},
    "pushbutton": {"color": "red", "contactType": "NO"},
    "power": {"voltage": 3.3},
}
DEFAULT_LABELS = {
    "breadboard": "Breadboard",
    "led": "LED",
    "pushbutton": "Pulsante",
}
WIRE_COLORS = {"#0b5cad", "#dc2626", "#16a34a", "#f59e0b", "#7c3aed", "#0891b2"}
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass(frozen=True)
class ValidationResult:
    errors: list[str]

    @property
    def valid(self) -> bool:
        return not self.errors


def _format_resistance(ohms: float) -> str:
    if ohms >= 1000 and ohms % 1000 == 0:
        return f"{int(ohms // 1000)} kΩ"
    if float(ohms).is_integer():
        return f"{int(ohms)} Ω"
    return f"{ohms:g} Ω"


def _format_voltage(voltage: float) -> str:
    return f"{voltage:g} V"


def _label_for_component(
    kind: str,
    label: str | None,
    properties: dict[str, object],
    hardware: str | None,
) -> str:
    text = (label or "").strip()
    if text:
        return text[:32]
    if kind == "board":
        return (hardware or "Board")[:32]
    if kind == "resistor":
        return _format_resistance(float(properties.get("resistanceOhm", 220)))
    if kind == "power":
        return _format_voltage(float(properties.get("voltage", 3.3)))
    return DEFAULT_LABELS.get(kind, kind)


def validate_proposal(
    proposal: AssistantProposal,
    templates: list[AssistantTemplateInfo],
) -> ValidationResult:
    """Validate a structured proposal against catalog and simulator rules."""
    errors: list[str] = []

    template = next(
        (
            item
            for item in templates
            if item.hardware == proposal.hardware
            and item.firmware_version == proposal.firmware_version
        ),
        None,
    )
    if template is None:
        errors.append(
            "Hardware/firmware non presenti nel catalogo attivo: "
            f"{proposal.hardware} {proposal.firmware_version}."
        )
    elif template.language != proposal.language:
        errors.append(
            f"Linguaggio firmware non coerente con il template attivo: atteso "
            f"`{template.language}`, ricevuto `{proposal.language}`."
        )

    if not proposal.name.strip():
        errors.append("Il nome progetto non può essere vuoto.")
    if not proposal.summary.strip():
        errors.append("La descrizione delle modifiche non può essere vuota.")

    component_ids: set[str] = set()
    components_by_id: dict[str, AssistantComponent] = {}
    boards: list[AssistantComponent] = []
    for component in proposal.components:
        if component.id in component_ids:
            errors.append(f"ID componente duplicato: `{component.id}`.")
        component_ids.add(component.id)
        components_by_id[component.id] = component
        if component.kind == "board":
            boards.append(component)
        if component.kind != "board" and component.hardware:
            errors.append(
                f"Il componente `{component.id}` ({component.kind}) non può dichiarare hardware."
            )
        if component.kind == "board":
            if not component.hardware:
                errors.append(f"La board `{component.id}` deve dichiarare `hardware`.")
            elif component.hardware != proposal.hardware:
                errors.append(
                    f"La board `{component.id}` usa `{component.hardware}` ma il progetto ha "
                    f"selezionato `{proposal.hardware}`."
                )
        allowed = ALLOWED_PROPERTIES[component.kind]
        provided = component.properties.model_dump(exclude_none=True)
        for key in provided:
            if key not in allowed:
                errors.append(
                    f"Proprietà `{key}` non valida per il widget `{component.kind}` "
                    f"(`{component.id}`)."
                )
        if component.kind == "resistor":
            ohms = component.properties.resistanceOhm
            if ohms is not None and ohms <= 0:
                errors.append(f"Resistenza non valida sul componente `{component.id}`.")
        if component.kind == "power":
            voltage = component.properties.voltage
            if voltage is not None and voltage not in (3.3, 5):
                errors.append(f"Tensione non supportata sul componente `{component.id}`.")

    if len(boards) != 1:
        errors.append(
            "Il circuito deve contenere esattamente una board hardware coerente con il progetto."
        )

    wire_ids: set[str] = set()
    for wire in proposal.wires:
        if wire.id in wire_ids:
            errors.append(f"ID filo duplicato: `{wire.id}`.")
        wire_ids.add(wire.id)
        for label, endpoint in (("from", wire.from_), ("to", wire.to)):
            component = components_by_id.get(endpoint.componentId)
            if component is None:
                errors.append(
                    f"Filo `{wire.id}`: il campo `{label}` punta al componente inesistente "
                    f"`{endpoint.componentId}`."
                )
                continue
            allowed_ports = (
                component_ports("board", proposal.hardware)
                if component.kind == "board"
                else COMPONENT_PORTS[component.kind]
            )
            if endpoint.portId not in allowed_ports:
                errors.append(
                    f"Filo `{wire.id}`: porta `{endpoint.portId}` inesistente sul componente "
                    f"`{component.id}` ({component.kind}). Porte valide: "
                    f"{', '.join(allowed_ports)}."
                )
        if wire.from_.componentId == wire.to.componentId and wire.from_.portId == wire.to.portId:
            errors.append(f"Filo `{wire.id}`: non può collegare una porta a sé stessa.")
        if not HEX_COLOR.match(wire.color):
            errors.append(f"Filo `{wire.id}`: colore non valido (atteso #RRGGBB).")
        bend_ids: set[str] = set()
        for bend in wire.bends:
            if bend.id in bend_ids:
                errors.append(f"Filo `{wire.id}`: ID piega duplicato `{bend.id}`.")
            bend_ids.add(bend.id)
        if len(wire.bends) > 6:
            errors.append(f"Filo `{wire.id}`: massimo 6 pieghe.")

    if errors:
        return ValidationResult(errors)

    circuit_payload = {
        "components": [
            component.model_dump(exclude_none=True) for component in proposal.components
        ],
        "wires": [wire.model_dump(by_alias=True, exclude_none=True) for wire in proposal.wires],
    }
    compatibility = validate_project_compatibility(
        hardware=proposal.hardware,
        firmware_version=proposal.firmware_version,
        language=proposal.language,
        code=proposal.code,
        circuit=circuit_payload,
    )
    errors.extend(compatibility.errors)

    compiled = compile_firmware(
        hardware=proposal.hardware,
        firmware_version=proposal.firmware_version,
        language=proposal.language,
        code=proposal.code,
    )
    if not compiled.success:
        for diagnostic in compiled.diagnostics[:8]:
            message = (
                f"Compilazione firmware fallita (riga {diagnostic.line}, "
                f"colonna {diagnostic.column}): {diagnostic.message}."
            )
            if message not in errors:
                errors.append(message)
    return ValidationResult(errors)


def normalize_proposal(proposal: AssistantProposal) -> AssistantProposal:
    """Fill deterministic widget defaults so the frontend receives complete widgets."""
    normalized_components: list[AssistantComponent] = []
    for component in proposal.components:
        properties = {
            **DEFAULT_PROPERTIES[component.kind],
            **component.properties.model_dump(exclude_none=True),
        }
        hardware = component.hardware if component.kind == "board" else None
        normalized_components.append(
            component.model_copy(
                update={
                    "label": _label_for_component(
                        component.kind, component.label, properties, hardware
                    ),
                    "hardware": hardware,
                    "properties": component.properties.model_validate(properties),
                    "pressed": bool(component.pressed) if component.kind == "pushbutton" else False,
                }
            )
        )
    normalized_wires: list[AssistantWire] = []
    for wire in proposal.wires:
        normalized_wires.append(
            wire.model_copy(
                update={
                    "color": wire.color.lower(),
                    "bends": wire.bends,
                }
            )
        )
    return proposal.model_copy(
        update={
            "name": proposal.name.strip(),
            "summary": proposal.summary.strip(),
            "notes": [item.strip() for item in proposal.notes if item.strip()],
            "hardware": proposal.hardware.strip(),
            "firmware_version": proposal.firmware_version.strip(),
            "components": normalized_components,
            "wires": normalized_wires,
        }
    )
