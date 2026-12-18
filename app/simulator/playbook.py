# ruff: noqa: E501
"""Deterministic Playbook generator: dynamic kit, LEGO-style steps and standalone HTML."""

from __future__ import annotations

import html
import json
import math
import re
import unicodedata
from typing import Any

WIDGET_COLOR_LABELS = {
    "red": "rosso",
    "green": "verde",
    "blue": "blu",
    "yellow": "giallo",
    "white": "bianco",
}
WIDGET_COLOR_HEX = {
    "red": "#ef4444",
    "green": "#22c55e",
    "blue": "#3b82f6",
    "yellow": "#facc15",
    "white": "#e5e7eb",
}
WIRE_COLOR_LABELS = {
    "#0b5cad": "blu",
    "#dc2626": "rosso",
    "#16a34a": "verde",
    "#f59e0b": "giallo",
    "#7c3aed": "viola",
    "#0891b2": "azzurro",
}
WIRE_COLOR_ITALIAN_TO_HEX = {label: color for color, label in WIRE_COLOR_LABELS.items()}
HARDWARE_LABELS = {
    "esp8266": "ESP8266",
    "ESP8266": "ESP8266",
    "RPI_PICO": "Raspberry Pi Pico",
    "rpi_pico": "Raspberry Pi Pico",
    "ESP32_C3": "ESP32-C3",
    "ESP32-C3": "ESP32-C3",
    "esp32": "ESP32",
}


def hardware_label(code: str) -> str:
    return HARDWARE_LABELS.get(code, code)


def widget_color_label(value: Any) -> str:
    return WIDGET_COLOR_LABELS.get(str(value or "red"), "rosso")


def widget_color_hex(value: Any) -> str:
    return WIDGET_COLOR_HEX.get(str(value or "red"), "#ef4444")


def wire_color_label(color: Any) -> str:
    text = str(color or "").strip().lower()
    if text in WIRE_COLOR_LABELS:
        return WIRE_COLOR_LABELS[text]
    return "colorato"


def wire_color_hex(color: Any) -> str:
    text = str(color or "").strip().lower()
    if re.fullmatch(r"#[0-9a-f]{6}", text):
        return text
    return WIRE_COLOR_ITALIAN_TO_HEX.get(text, "#0b5cad")


def format_resistance(value: Any) -> str:
    try:
        ohms = float(value)
    except TypeError, ValueError:
        ohms = 220.0
    if ohms <= 0:
        ohms = 220.0
    if ohms >= 1_000_000 and ohms % 1_000_000 == 0:
        return f"{int(ohms // 1_000_000)} MΩ"
    if ohms >= 1000 and ohms % 1000 == 0:
        return f"{int(ohms // 1000)} kΩ"
    if ohms.is_integer():
        return f"{int(ohms)} Ω"
    return f"{ohms:g} Ω"


def format_voltage(value: Any) -> str:
    try:
        voltage = float(value)
    except TypeError, ValueError:
        voltage = 3.3
    if voltage.is_integer():
        return f"{int(voltage)}"
    return f"{voltage:g}"


def component_properties(component: dict[str, Any]) -> dict[str, Any]:
    props = component.get("properties")
    return props if isinstance(props, dict) else {}


def component_label(component: dict[str, Any]) -> str:
    kind = str(component.get("kind", "componente"))
    props = component_properties(component)
    if kind == "board":
        hw = str(component.get("hardware") or "scheda")
        return f"Scheda {hardware_label(hw)}"
    if kind == "breadboard":
        columns, rows = _breadboard_dimensions(props)
        return f"Breadboard {columns} × {rows}"
    if kind == "led":
        return f"LED {widget_color_label(props.get('color'))}"
    if kind == "resistor":
        return f"Resistore {format_resistance(props.get('resistanceOhm', 220))}"
    if kind == "pushbutton":
        contact = str(props.get("contactType") or "NO")
        return "Pulsante momentaneo (NA)" if contact == "NO" else "Pulsante normalmente chiuso (NC)"
    if kind == "power":
        return f"Alimentazione {format_voltage(props.get('voltage', 3.3))} V"
    label = component.get("label")
    return str(label) if isinstance(label, str) and label.strip() else kind


def component_detail(component: dict[str, Any]) -> str:
    kind = str(component.get("kind", ""))
    props = component_properties(component)
    if kind == "board":
        hw = str(component.get("hardware") or "scheda")
        return f"Scheda di controllo {hardware_label(hw)}"
    if kind == "breadboard":
        columns, rows = _breadboard_dimensions(props)
        return f"{_breadboard_points(columns, rows)} punti (fori + binari)"
    if kind == "led":
        return "5 mm · gamba lunga = +, gamba corta = −"
    if kind == "resistor":
        return "2 piedini · non ha verso"
    if kind == "pushbutton":
        contact = str(props.get("contactType") or "NO")
        if contact == "NC":
            return "4 piedini · resta chiuso a riposo e si apre premendo"
        return "4 piedini · si chiude mentre lo premi"
    if kind == "power":
        return "Generatore DC · attenzione ai segni + e −"
    return "Componente del circuito"


def _breadboard_dimensions(props: dict[str, Any]) -> tuple[int, int]:
    columns = props.get("columns")
    rows = props.get("rows")
    if not isinstance(columns, int) or isinstance(columns, bool) or columns < 1:
        columns = 30
    if not isinstance(rows, int) or isinstance(rows, bool) or rows < 1:
        rows = 10
    return min(columns, 63), min(rows, 10)


def _breadboard_points(columns: int, rows: int) -> int:
    return columns * rows + 100


def endpoint_label(component: dict[str, Any] | None, port: str, hardware: str) -> str:
    if component is None:
        return port
    kind = str(component.get("kind", ""))
    if kind == "board":
        hw = str(component.get("hardware") or hardware)
        return f"pin {port} della scheda {hardware_label(hw)}"
    if kind == "breadboard":
        match = re.fullmatch(r"([a-zA-Z])(\d+)", port)
        if match:
            return f"foro {match.group(1).upper()}{match.group(2)} della breadboard"
        return f"foro {port} della breadboard"
    if kind == "led":
        return "gamba lunga (+)" if port == "a" else "gamba corta (−)"
    if kind == "resistor":
        return "gamba 1" if port == "p1" else "gamba 2"
    if kind == "pushbutton":
        return "piedino 1" if port == "p1" else "piedino 2"
    if kind == "power":
        return "morsetto +" if port == "plus" else "morsetto −"
    return port


def _wire_length_range(components_by_id: dict[str, dict[str, Any]], wire: dict[str, Any]) -> str:
    endpoints = []
    for side in ("from", "to"):
        endpoint = wire.get(side)
        if isinstance(endpoint, dict):
            comp = components_by_id.get(str(endpoint.get("componentId", "")))
            if comp:
                endpoints.append((float(comp.get("x", 0)), float(comp.get("y", 0))))
    if len(endpoints) < 2:
        low = 10
    else:
        dx = endpoints[1][0] - endpoints[0][0]
        dy = endpoints[1][1] - endpoints[0][1]
        length_px = math.hypot(dx, dy)
        for bend in wire.get("bends") or []:
            if isinstance(bend, dict):
                length_px += (
                    math.hypot(
                        float(bend.get("x", 0)) - endpoints[0][0],
                        float(bend.get("y", 0)) - endpoints[0][1],
                    )
                    * 0.2
                )
        cm = max(5.0, length_px * 0.05)
        low = max(10, int(math.ceil(cm / 5.0) * 5))
    return f"circa {low}–{low + 5} cm"


def build_kit(components: list[dict[str, Any]], wires: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate the current circuit into a dynamic, child-readable component kit."""
    components_by_id = {
        str(c.get("id")): c for c in components if isinstance(c, dict) and c.get("id")
    }
    connected_ids = set()
    for wire in wires:
        if not isinstance(wire, dict):
            continue
        for side in ("from", "to"):
            endpoint = wire.get(side)
            if isinstance(endpoint, dict):
                cid = endpoint.get("componentId")
                if isinstance(cid, str) and cid in components_by_id:
                    connected_ids.add(cid)

    group_order = ["supporti", "componenti", "fili", "extra"]
    group_titles = {
        "supporti": "Scheda e basetta",
        "componenti": "Componenti",
        "fili": "Fili jumper",
        "extra": "Pezzi extra nel banco",
    }
    groups: dict[str, dict[str, Any]] = {
        gid: {"id": gid, "title": group_titles[gid], "items": [], "by_key": {}}
        for gid in group_order
    }
    extra_pieces: list[str] = []

    def add_item(group_id: str, key: str, item: dict[str, Any]) -> None:
        group = groups[group_id]
        existing = group["by_key"].get(key)
        if existing:
            existing["quantity"] += int(item.get("quantity", 1))
            return
        entry = dict(item)
        group["by_key"][key] = entry
        group["items"].append(entry)

    for component in sorted(
        (c for c in components if isinstance(c, dict) and c.get("id")),
        key=lambda c: str(c.get("id")),
    ):
        kind = str(component.get("kind", ""))
        cid = str(component["id"])
        if kind in ("board", "breadboard"):
            group_id = "supporti"
            prefix = "board" if kind == "board" else "breadboard"
            key = (
                f"{prefix}:{component.get('hardware', '')}"
                if kind == "board"
                else f"{prefix}:{component_label(component)}"
            )
            item = {
                "id": key,
                "group": group_id,
                "widget": kind,
                "label": component_label(component),
                "detail": component_detail(component),
                "quantity": 1,
                "extra": False,
                "color": widget_color_hex(component_properties(component).get("color")),
                "icon": kind,
            }
            add_item(group_id, key, item)
            continue
        is_extra = cid not in connected_ids
        group_id = "extra" if is_extra else "componenti"
        props = component_properties(component)
        if kind == "led":
            color = str(props.get("color") or "red")
            key = f"led:{color}"
            color_hex = widget_color_hex(color)
        elif kind == "resistor":
            ohms = props.get("resistanceOhm", 220)
            key = f"resistor:{format_resistance(ohms)}"
            color_hex = None
        elif kind == "pushbutton":
            contact = str(props.get("contactType") or "NO")
            key = f"pushbutton:{contact}"
            color_hex = widget_color_hex(props.get("color"))
        elif kind == "power":
            key = f"power:{format_voltage(props.get('voltage', 3.3))}"
            color_hex = None
        else:
            key = f"{kind}:{component_label(component)}"
            color_hex = None
        detail = component_detail(component)
        item = {
            "id": key,
            "group": group_id,
            "widget": kind,
            "label": component_label(component),
            "detail": f"Extra non collegato · {detail}" if is_extra else detail,
            "quantity": 1,
            "extra": is_extra,
            "color": color_hex,
            "icon": kind,
        }
        add_item(group_id, key, item)
        if is_extra:
            extra_pieces.append(component_label(component))

    if wires:
        color_counts: dict[str, int] = {}
        low_values: list[int] = []
        for wire in wires:
            if not isinstance(wire, dict):
                continue
            label = wire_color_label(wire.get("color"))
            color_counts[label] = color_counts.get(label, 0) + 1
            length = _wire_length_range(components_by_id, wire)
            match = re.search(r"(\d+)", length)
            if match:
                low_values.append(int(match.group(1)))
        color_order = ["rosso", "nero", "blu", "verde", "giallo", "viola", "azzurro", "colorato"]
        parts = [f"{name} ×{color_counts[name]}" for name in color_order if name in color_counts]
        low = max(low_values) if low_values else 10
        add_item(
            "fili",
            "wires",
            {
                "id": "wires",
                "group": "fili",
                "widget": "wire",
                "label": "Fili jumper",
                "detail": f"Colori: {' · '.join(parts) or 'misti'} · lunghezza circa {low}–{low + 5} cm",
                "quantity": len(wires),
                "extra": False,
                "color": None,
                "icon": "wire",
            },
        )

    kit_groups = [
        {
            "id": gid,
            "title": group_titles[gid],
            "items": groups[gid]["items"],
        }
        for gid in group_order
        if groups[gid]["items"] or gid != "extra"
    ]
    kit_groups = [g for g in kit_groups if g["items"]]
    kit_count = sum(int(item["quantity"]) for group in kit_groups for item in group["items"])
    warnings = []
    if extra_pieces:
        warnings.append(
            f"Attenzione: {', '.join(extra_pieces)} sono pezzi extra non collegati. "
            "Sono nella distinta, ma non hanno passi di montaggio."
        )
    return {
        "kit": kit_groups,
        "kit_count": kit_count,
        "wires_count": len(wires),
        "extra_pieces": extra_pieces,
        "warnings": warnings,
    }


def _endpoint_components(wire: dict[str, Any], components_by_id: dict[str, dict[str, Any]]):
    result: list[tuple[dict[str, Any] | None, str, str]] = []
    for side in ("from", "to"):
        endpoint = wire.get(side) if isinstance(wire.get(side), dict) else {}
        cid = str(endpoint.get("componentId", ""))
        port = str(endpoint.get("portId", ""))
        result.append((components_by_id.get(cid), port, cid))
    return result


def build_steps(
    components: list[dict[str, Any]],
    wires: list[dict[str, Any]],
    *,
    hardware: str,
    firmware_version: str,
) -> list[dict[str, Any]]:
    components_by_id = {
        str(c.get("id")): c for c in components if isinstance(c, dict) and c.get("id")
    }
    connected_ids = set()
    for wire in wires:
        if not isinstance(wire, dict):
            continue
        for side in ("from", "to"):
            endpoint = wire.get(side)
            if isinstance(endpoint, dict):
                cid = endpoint.get("componentId")
                if isinstance(cid, str) and cid in components_by_id:
                    connected_ids.add(cid)
    supports = sorted(
        (
            c
            for c in components
            if isinstance(c, dict) and c.get("kind") in ("board", "breadboard") and c.get("id")
        ),
        key=lambda c: (0 if c.get("kind") == "board" else 1, str(c.get("id"))),
    )
    active = [
        c
        for c in components
        if isinstance(c, dict)
        and c.get("id")
        and c.get("kind") not in ("board", "breadboard")
        and str(c.get("id")) in connected_ids
    ]
    kind_order = {"led": 0, "resistor": 1, "pushbutton": 2, "power": 3}
    active.sort(key=lambda c: (kind_order.get(str(c.get("kind")), 9), str(c.get("id"))))
    ordered_wires = sorted(
        (w for w in wires if isinstance(w, dict)),
        key=lambda w: (
            str((w.get("from") or {}).get("componentId", "")),
            str((w.get("from") or {}).get("portId", "")),
            str((w.get("to") or {}).get("componentId", "")),
            str((w.get("to") or {}).get("portId", "")),
            str(w.get("id", "")),
        ),
    )

    steps: list[dict[str, Any]] = []
    supports_ids = [str(c["id"]) for c in supports]
    placed_components: list[str] = list(supports_ids)
    placed_wires: list[str] = []
    breadboard = next((c for c in supports if c.get("kind") == "breadboard"), None)
    board = next((c for c in supports if c.get("kind") == "board"), None)

    def add_step(
        *,
        step_id: str,
        phase: str,
        title: str,
        sub: str,
        parts: list[dict[str, Any]],
        instruction: str,
        coords: list[str],
        tip: str,
        visible_ids: list[str],
        new_ids: list[str],
        visible_wires: list[str],
        new_wires: list[str],
        checks: list[str] | None = None,
    ) -> None:
        steps.append(
            {
                "n": len(steps) + 1,
                "id": step_id,
                "phase": phase,
                "title": title,
                "sub": sub,
                "parts": parts,
                "instruction": instruction,
                "coords": coords,
                "tip": tip,
                "visual": {
                    "visible": visible_ids,
                    "new": new_ids,
                    "visibleWires": visible_wires,
                    "newWires": new_wires,
                },
                "checks": checks or [],
            }
        )

    if supports:
        parts = [
            {
                "widget": str(c.get("kind")),
                "label": component_label(c),
                "qty": 1,
                "icon": str(c.get("kind")),
            }
            for c in supports
        ]
        if breadboard and board:
            instruction = (
                f"Metti la breadboard davanti a te, con la gola al centro. "
                f"Appoggia la scheda {hardware_label(hardware)} a sinistra, "
                "con il connettore USB verso di te."
            )
            coords = ["Breadboard al centro", f"Scheda {hardware_label(hardware)} a sinistra"]
        elif breadboard:
            instruction = "Metti la breadboard davanti a te, con la gola al centro e i binari + e − in alto e in basso."
            coords = ["Breadboard al centro"]
        else:
            instruction = f"Appoggia la scheda {hardware_label(hardware)} sul tavolo, con il connettore USB verso di te."
            coords = [f"Scheda {hardware_label(hardware)} davanti a te"]
        add_step(
            step_id="place-supports",
            phase="preparation",
            title="Prepara il banco di lavoro",
            sub="Mettiamo le basi: la scheda e la breadboard.",
            parts=parts,
            instruction=instruction,
            coords=coords,
            tip="La gola della breadboard è come un fiume: separa due rive che non si toccano.",
            visible_ids=supports_ids,
            new_ids=supports_ids,
            visible_wires=[],
            new_wires=[],
        )

    for component in active:
        cid = str(component["id"])
        kind = str(component.get("kind"))
        placed_components.append(cid)
        comp_wires = [
            w
            for w in ordered_wires
            if cid
            in {
                str((w.get("from") or {}).get("componentId", "")),
                str((w.get("to") or {}).get("componentId", "")),
            }
        ]
        coords: list[str] = []
        for wire in comp_wires:
            endpoints = _endpoint_components(wire, components_by_id)
            labels = []
            for comp, port, _ in endpoints:
                labels.append(endpoint_label(comp, port, hardware))
            if len(labels) == 2:
                coords.append(f"{labels[0]} ↔ {labels[1]}")
        props = component_properties(component)
        label = component_label(component)
        if kind == "led":
            color = widget_color_label(props.get("color"))
            title = f"Metti il LED {color}"
            sub = "Il LED si accende quando la corrente passa nel verso giusto."
            instruction = (
                f"Prendi il LED {color}. Infilalo nella breadboard: la gamba lunga (+) "
                "verso il resistore, la gamba corta (−, lato piatto) verso GND."
                if breadboard
                else f"Prendi il LED {color}. Collega la gamba lunga (+) verso il resistore e la gamba corta (−) verso GND."
            )
            tip = "La gamba lunga è il +. La gamba corta, vicino al lato piatto, è il −."
        elif kind == "resistor":
            value = format_resistance(props.get("resistanceOhm", 220))
            title = f"Metti il resistore {value}"
            sub = "Il resistore protegge il LED: senza, potrebbe bruciarsi."
            instruction = (
                f"Prendi il resistore {value}. Infila una gamba in una colonna libera "
                "della breadboard e l'altra gamba due colonne più in là."
                if breadboard
                else f"Prendi il resistore {value}. Collega una gamba al pin del segnale e l'altra al LED."
            )
            tip = "Il resistore non ha un verso: puoi girarlo come vuoi."
        elif kind == "pushbutton":
            contact = str(props.get("contactType") or "NO")
            title = "Metti il pulsante"
            sub = "Il pulsante apre e chiude il passaggio della corrente."
            instruction = (
                "Prendi il pulsante. Infilalo nella breadboard a cavallo della gola, "
                "con i due piedini su colonne diverse."
                if breadboard
                else "Prendi il pulsante. Collega un piedino al segnale e l'altro a GND."
            )
            tip = (
                "Questo pulsante è normalmente chiuso: a riposo lascia passare la corrente."
                if contact == "NC"
                else "Il pulsante non ha polarità: i due lati sono intercambiabili."
            )
        elif kind == "power":
            voltage = format_voltage(props.get("voltage", 3.3))
            title = f"Collega l'alimentazione {voltage} V"
            sub = "L'alimentazione dà energia a tutto il circuito."
            instruction = (
                f"Prendi l'alimentazione {voltage} V. Collega il segno + al binario rosso "
                "e il segno − al binario blu."
                if breadboard
                else f"Prendi l'alimentazione {voltage} V. Collega il + al pin di alimentazione e il − a GND."
            )
            tip = "Controlla i segni + e −: l'alimentazione ha un verso."
        else:
            title = f"Metti {label}"
            sub = "Aggiungi questo pezzo al circuito."
            instruction = f"Prendi {label} e infilalo nella breadboard seguendo i collegamenti."
            tip = "Chiedi a un adulto se non sei sicuro di dove va questo pezzo."
        visible_wires = [
            str(w.get("id")) for w in ordered_wires if str(w.get("id")) in set(placed_wires)
        ]
        add_step(
            step_id=f"place-{cid}",
            phase="assembly",
            title=title,
            sub=sub,
            parts=[{"widget": kind, "label": label, "qty": 1, "icon": kind}],
            instruction=instruction,
            coords=coords,
            tip=tip,
            visible_ids=list(placed_components),
            new_ids=[cid],
            visible_wires=visible_wires,
            new_wires=[],
        )

    for wire in ordered_wires:
        wire_id = str(wire.get("id"))
        color_label = wire_color_label(wire.get("color"))
        endpoints = _endpoint_components(wire, components_by_id)
        labels = [endpoint_label(comp, port, hardware) for comp, port, _ in endpoints]
        first = labels[0] if labels else "un componente"
        second = labels[1] if len(labels) > 1 else "un altro componente"
        placed_wires.append(wire_id)
        add_step(
            step_id=f"wire-{wire_id}",
            phase="assembly",
            title=f"Collega il filo {color_label}",
            sub=f"Il filo unisce {first} e {second}.",
            parts=[{"widget": "wire", "label": f"Filo {color_label}", "qty": 1, "icon": "wire"}],
            instruction=(
                f"Prendi un filo {color_label}. Infila un'estremità in {first} "
                f"e l'altra in {second}."
            ),
            coords=[f"{first} → {second}"],
            tip=(
                "Il filo rosso porta la corrente +."
                if color_label == "rosso"
                else "Il filo nero è il ritorno a GND (−)."
                if color_label == "nero"
                else "Il filo blu porta il segnale."
                if color_label == "blu"
                else f"Il colore {color_label} ti aiuta a non confondere questo filo."
            ),
            visible_ids=[str(c["id"]) for c in supports] + [str(c["id"]) for c in active],
            new_ids=[],
            visible_wires=list(placed_wires),
            new_wires=[wire_id],
        )

    leds = [c for c in active if c.get("kind") == "led"]
    resistors = [c for c in active if c.get("kind") == "resistor"]
    checks = [f"La scheda è {hardware_label(hardware)} e il firmware è {firmware_version}."]
    if leds:
        checks.append(
            "Guarda il LED: la gamba lunga (+) va verso il resistore, quella corta (−) verso GND."
        )
    if resistors:
        values = sorted(
            {
                format_resistance(component_properties(c).get("resistanceOhm", 220))
                for c in resistors
            }
        )
        checks.append(f"Il resistore da {', '.join(values)} Ω è infilato bene e non è schiacciato.")
    checks.append(
        f"Conta i fili: devono essere {len(ordered_wires)} e nessuno deve toccare un altro filo."
    )
    checks.append("Nessun LED è collegato senza resistenza.")
    add_step(
        step_id="check-circuit",
        phase="inspection",
        title="Controlla tutto il montaggio",
        sub="Prima di accendere, fai queste verifiche con calma.",
        parts=[
            {"widget": "check", "label": "Controllo finale", "qty": 1, "icon": "check"},
        ],
        instruction="Guarda il circuito e controlla ogni punto della lista.",
        coords=["Controllo finale"],
        tip="Se qualcosa non ti torna, fermati e chiedi a un adulto.",
        visible_ids=[str(c["id"]) for c in supports] + [str(c["id"]) for c in active],
        new_ids=[],
        visible_wires=[str(w.get("id")) for w in ordered_wires],
        new_wires=[],
        checks=checks,
    )
    return steps


def build_playbook_content(project: dict[str, Any]) -> dict[str, Any]:
    """Build manifest data (kit, steps, cover metadata) from a validated project."""
    components = [c for c in project.get("components", []) if isinstance(c, dict)]
    wires = [w for w in project.get("wires", []) if isinstance(w, dict)]
    name = str(project["name"]).strip()
    hardware = str(project["hardware"])
    firmware_version = str(project["firmware_version"])
    language = str(project.get("language") or "python")
    kit_data = build_kit(components, wires)
    steps = build_steps(components, wires, hardware=hardware, firmware_version=firmware_version)
    steps_count = len(steps)
    kit_count = kit_data["kit_count"]
    if kit_count <= 12 and steps_count <= 10:
        difficulty = "Facile"
        difficulty_level = 1
    elif kit_count <= 25:
        difficulty = "Medio"
        difficulty_level = 2
    else:
        difficulty = "Avanzato"
        difficulty_level = 3
    minutes = max(10, int(round((5 + 2 * steps_count) / 5.0) * 5))
    return {
        "project_name": name,
        "hardware": hardware,
        "hardware_label": hardware_label(hardware),
        "firmware_version": firmware_version,
        "language": language,
        "kit": kit_data["kit"],
        "kit_count": kit_count,
        "extra_pieces": kit_data["extra_pieces"],
        "warnings": kit_data["warnings"],
        "steps": steps,
        "steps_count": steps_count,
        "difficulty": difficulty,
        "difficulty_level": difficulty_level,
        "estimated_minutes": minutes,
        "estimated_time": f"Circa {minutes} minuti",
        "age_text": "10+ anni",
        "page_count": 4 + steps_count,
    }


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    return (slug or "circuito")[:48].rstrip("-") or "circuito"


def playbook_content_hash(project: dict[str, Any], robotfile_hash: str | None = None) -> str:
    payload = {
        "name": project["name"],
        "hardware": project["hardware"],
        "firmware_version": project["firmware_version"],
        "language": project.get("language", "python"),
        "code": project.get("code", ""),
        "robotfile_hash": robotfile_hash,
        "components": project.get("components", []),
        "wires": project.get("wires", []),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    import hashlib

    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def icon_svg(icon: str, color: str | None = None) -> str:
    fill = color or "#e2e8f0"
    if icon == "led":
        return (
            '<svg viewBox="0 0 44 44" aria-hidden="true" class="icon">'
            f'<circle cx="22" cy="18" r="10" fill="{_esc(fill)}" stroke="#0f172a" stroke-width="2"/>'
            '<path d="M16 32 L22 26 L28 32" fill="none" stroke="#0f172a" stroke-width="2"/>'
            "</svg>"
        )
    if icon == "resistor":
        return (
            '<svg viewBox="0 0 44 44" aria-hidden="true" class="icon">'
            '<rect x="8" y="16" width="28" height="12" rx="4" fill="#fde68a" stroke="#0f172a" stroke-width="2"/>'
            '<path d="M2 22 H8 M36 22 H42" stroke="#0f172a" stroke-width="2"/>'
            "</svg>"
        )
    if icon == "pushbutton":
        return (
            '<svg viewBox="0 0 44 44" aria-hidden="true" class="icon">'
            '<rect x="8" y="20" width="28" height="12" rx="3" fill="#cbd5e1" stroke="#0f172a" stroke-width="2"/>'
            '<circle cx="22" cy="16" r="8" fill="#ef4444" stroke="#0f172a" stroke-width="2"/>'
            "</svg>"
        )
    if icon == "power":
        return (
            '<svg viewBox="0 0 44 44" aria-hidden="true" class="icon">'
            '<rect x="7" y="12" width="30" height="20" rx="4" fill="#dbeafe" stroke="#0f172a" stroke-width="2"/>'
            '<text x="22" y="26" text-anchor="middle" font-size="13" font-weight="700" fill="#0f172a">+ −</text>'
            "</svg>"
        )
    if icon == "board":
        return (
            '<svg viewBox="0 0 44 44" aria-hidden="true" class="icon">'
            '<rect x="5" y="9" width="34" height="26" rx="4" fill="#1d4ed8" stroke="#0f172a" stroke-width="2"/>'
            '<rect x="12" y="14" width="10" height="16" fill="#cbd5e1"/>'
            '<circle cx="31" cy="17" r="3" fill="#facc15"/>'
            "</svg>"
        )
    if icon == "breadboard":
        return (
            '<svg viewBox="0 0 44 44" aria-hidden="true" class="icon">'
            '<rect x="4" y="10" width="36" height="24" rx="3" fill="#f8fafc" stroke="#0f172a" stroke-width="2"/>'
            '<path d="M6 16 H38 M6 28 H38" stroke="#ef4444" stroke-width="2"/>'
            '<path d="M6 20 H38 M6 24 H38" stroke="#94a3b8" stroke-width="2" stroke-dasharray="2 2"/>'
            "</svg>"
        )
    if icon == "wire":
        return (
            '<svg viewBox="0 0 44 44" aria-hidden="true" class="icon">'
            '<path d="M5 30 C14 10, 30 38, 39 16" fill="none" stroke="#2563eb" stroke-width="4" stroke-linecap="round"/>'
            '<circle cx="5" cy="30" r="4" fill="#facc15" stroke="#0f172a" stroke-width="2"/>'
            '<circle cx="39" cy="16" r="4" fill="#facc15" stroke="#0f172a" stroke-width="2"/>'
            "</svg>"
        )
    return (
        '<svg viewBox="0 0 44 44" aria-hidden="true" class="icon">'
        '<rect x="9" y="9" width="26" height="26" rx="5" fill="#fde68a" stroke="#0f172a" stroke-width="2"/>'
        '<path d="M14 22 L19 27 L30 16" fill="none" stroke="#0f172a" stroke-width="3"/>'
        "</svg>"
    )


def _component_draw_box(component: dict[str, Any]) -> tuple[float, float, float, float]:
    kind = component.get("kind")
    x = float(component.get("x", 0))
    y = float(component.get("y", 0))
    if kind == "board":
        return x, y, 220.0, 150.0
    if kind == "breadboard":
        return x, y, 320.0, 140.0
    if kind == "led":
        return x, y, 70.0, 90.0
    if kind == "resistor":
        return x, y, 110.0, 40.0
    if kind == "pushbutton":
        return x, y, 80.0, 70.0
    if kind == "power":
        return x, y, 90.0, 80.0
    return x, y, 80.0, 60.0


def _wire_points(
    components_by_id: dict[str, dict[str, Any]], wire: dict[str, Any]
) -> tuple[tuple[float, float], tuple[float, float]]:
    points = []
    for side in ("from", "to"):
        endpoint = wire.get(side) if isinstance(wire.get(side), dict) else {}
        comp = components_by_id.get(str(endpoint.get("componentId", "")))
        if comp:
            x, y, w, h = _component_draw_box(comp)
            points.append((x + w / 2, y + h / 2))
        else:
            points.append((0.0, 0.0))
    return points[0], points[1]


def render_scene_svg(
    components: list[dict[str, Any]],
    wires: list[dict[str, Any]],
    *,
    visible_ids: list[str] | None = None,
    new_ids: list[str] | None = None,
    visible_wires: list[str] | None = None,
    new_wires: list[str] | None = None,
    aria_label: str = "Disegno del circuito",
) -> str:
    by_id = {str(c.get("id")): c for c in components if isinstance(c, dict) and c.get("id")}
    visible = set(visible_ids) if visible_ids is not None else set(by_id)
    new = set(new_ids or [])
    visible_w = (
        set(visible_wires) if visible_wires is not None else {str(w.get("id")) for w in wires}
    )
    new_w = set(new_wires or [])
    parts = [
        f'<svg viewBox="0 0 1200 760" role="img" aria-label="{_esc(aria_label)}" class="scene">',
        '<rect x="0" y="0" width="1200" height="760" rx="28" fill="#eef5ff"/>',
    ]
    for wire in wires:
        if not isinstance(wire, dict):
            continue
        wid = str(wire.get("id"))
        if wid not in visible_w:
            continue
        (x1, y1), (x2, y2) = _wire_points(by_id, wire)
        color = wire_color_hex(wire.get("color"))
        is_new = wid in new_w
        if is_new:
            parts.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                'stroke="#f59e0b" stroke-width="16" stroke-linecap="round" opacity="0.55"/>'
            )
        parts.append(
            f'<path d="M {x1:.1f} {y1:.1f} C {(x1 + x2) / 2:.1f} {y1 - 50:.1f}, '
            f'{(x1 + x2) / 2:.1f} {y2 + 50:.1f}, {x2:.1f} {y2:.1f}" '
            f'fill="none" stroke="{color}" stroke-width="{11 if is_new else 7}" '
            'stroke-linecap="round"/>'
        )
    for cid, component in sorted(by_id.items()):
        if cid not in visible:
            continue
        x, y, w, h = _component_draw_box(component)
        kind = str(component.get("kind"))
        is_new = cid in new
        muted = not is_new and bool(new) and visible_ids is not None and len(visible) > 1
        opacity = "0.45" if muted else "1"
        stroke = "#f59e0b" if is_new else "#0f172a"
        stroke_width = 8 if is_new else 3
        fill = "#fef3c7" if is_new else "#ffffff"
        if kind == "board":
            fill = "#1d4ed8" if not is_new else "#fde68a"
            stroke = "#f59e0b" if is_new else "#0f172a"
            parts.append(
                f'<g opacity="{opacity}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                f'rx="12" fill="{fill}" stroke="{stroke}" stroke-width="{stroke_width}"/>'
                '<rect x="22" y="48" width="70" height="54" rx="6" fill="#cbd5e1" stroke="#0f172a" stroke-width="2"/>'
                '<circle cx="176" cy="38" r="9" fill="#facc15" stroke="#0f172a" stroke-width="2"/></g>'
            )
        elif kind == "breadboard":
            parts.append(
                f'<g opacity="{opacity}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                f'rx="10" fill="{"#fef3c7" if is_new else "#f8fafc"}" stroke="{stroke}" stroke-width="{stroke_width}"/>'
                f'<line x1="{x + 12:.1f}" y1="{y + h / 2:.1f}" x2="{x + w - 12:.1f}" y2="{y + h / 2:.1f}" '
                'stroke="#94a3b8" stroke-width="4" stroke-dasharray="8 7"/>'
                f'<line x1="{x + 12:.1f}" y1="{y + 22:.1f}" x2="{x + w - 12:.1f}" y2="{y + 22:.1f}" stroke="#dc2626" stroke-width="3"/>'
                f'<line x1="{x + 12:.1f}" y1="{y + h - 22:.1f}" x2="{x + w - 12:.1f}" y2="{y + h - 22:.1f}" stroke="#0f172a" stroke-width="3"/></g>'
            )
        else:
            if kind == "led":
                fill = (
                    "#fef3c7"
                    if is_new
                    else widget_color_hex(component_properties(component).get("color"))
                )
                parts.append(
                    f'<g opacity="{opacity}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                    f'rx="12" fill="#fff7ed" stroke="{stroke}" stroke-width="{stroke_width}"/>'
                    f'<circle cx="{x + w / 2:.1f}" cy="{y + 32:.1f}" r="16" fill="{fill}" stroke="#0f172a" stroke-width="3"/></g>'
                )
            elif kind == "resistor":
                parts.append(
                    f'<g opacity="{opacity}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                    f'rx="8" fill="{"#fef3c7" if is_new else "#fde68a"}" stroke="{stroke}" stroke-width="{stroke_width}"/>'
                    f'<line x1="{x + w / 2:.1f}" y1="{y + h / 2:.1f}" x2="{x + w / 2:.1f}" y2="{y + h / 2:.1f}" stroke="#0f172a"/></g>'
                )
            elif kind == "pushbutton":
                parts.append(
                    f'<g opacity="{opacity}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                    f'rx="10" fill="{"#fef3c7" if is_new else "#e2e8f0"}" stroke="{stroke}" stroke-width="{stroke_width}"/>'
                    f'<circle cx="{x + w / 2:.1f}" cy="{y + 28:.1f}" r="14" fill="#ef4444" stroke="#0f172a" stroke-width="3"/></g>'
                )
            else:
                parts.append(
                    f'<g opacity="{opacity}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                    f'rx="10" fill="{fill}" stroke="{stroke}" stroke-width="{stroke_width}"/></g>'
                )
        label = component_label(component)
        parts.append(
            f'<text x="{x + w / 2:.1f}" y="{y + h + 26:.1f}" text-anchor="middle" '
            f'font-size="19" font-weight="700" fill="#0f172a">{_esc(label)}</text>'
        )
        if is_new:
            parts.append(
                f'<text x="{x + w / 2:.1f}" y="{y - 12:.1f}" text-anchor="middle" '
                'font-size="18" font-weight="800" fill="#92400e">NUOVO</text>'
            )
    parts.append("</svg>")
    return "".join(parts)


def render_playbook_html(
    manifest: dict[str, Any],
    circuit: dict[str, Any],
    *,
    playbook_id: str,
) -> str:
    """Render a self-contained, printable, script-free HTML Playbook."""
    esc = _esc
    components = [c for c in circuit.get("components", []) if isinstance(c, dict)]
    wires = [w for w in circuit.get("wires", []) if isinstance(w, dict)]
    steps = manifest["steps"]
    kit = manifest["kit"]
    title = manifest["project_name"]
    hardware = hardware_label(manifest["hardware"])
    generated = manifest.get("generated_at", "")
    rev = manifest.get("revision", 1)
    hero_svg = render_scene_svg(
        components,
        wires,
        aria_label=f"Circuito finito del progetto {title}",
    )

    kit_rows = []
    for group in kit:
        group_rows = []
        for item in group["items"]:
            color = f' style="color:{esc(item["color"])}"' if item.get("color") else ""
            group_rows.append(
                f'<li class="kit-item{" is-extra" if item.get("extra") else ""}">'
                f'<label class="kit-check"><input type="checkbox" aria-label="Ho {esc(item["label"])}">'
                f'<span class="kit-icon"{color}>{icon_svg(str(item.get("icon", "component")), item.get("color"))}</span>'
                f'<span class="kit-copy"><strong>{esc(item["label"])}</strong>'
                f"<span>{esc(item['detail'])}</span></span>"
                f'<span class="kit-qty">×{int(item["quantity"])}</span></label></li>'
            )
        kit_rows.append(
            f'<section class="kit-group"><h3>{esc(group["title"])}</h3>'
            f"<ul>{''.join(group_rows)}</ul></section>"
        )

    step_pages = []
    for step in steps:
        parts = "".join(
            f'<span class="part-chip">{icon_svg(str(part.get("icon", "component")), None)}'
            f"<span>{esc(part['label'])}</span><strong>×{int(part['qty'])}</strong></span>"
            for part in step["parts"]
        )
        coords = "".join(f'<span class="coord-chip">{esc(c)}</span>' for c in step["coords"])
        checks = ""
        if step.get("checks"):
            checks = (
                '<ul class="check-list">'
                + "".join(f"<li>{esc(item)}</li>" for item in step["checks"])
                + "</ul>"
            )
        visual = step["visual"]
        scene = render_scene_svg(
            components,
            wires,
            visible_ids=visual.get("visible", []),
            new_ids=visual.get("new", []),
            visible_wires=visual.get("visibleWires", []),
            new_wires=visual.get("newWires", []),
            aria_label=f"Passo {step['n']}: {step['title']}",
        )
        dots = "".join(
            f'<span class="dot{" is-done" if i + 1 < step["n"] else " is-current" if i + 1 == step["n"] else ""}"></span>'
            for i in range(len(steps))
        )
        step_pages.append(
            f"""<article class="page step-page" aria-labelledby="step-title-{step["n"]}">
  <header class="page-runner"><span>Passo {step["n"]} di {len(steps)}</span><span>Montaggio</span></header>
  <div class="step-head">
    <div class="step-number" aria-hidden="true">{step["n"]}</div>
    <div class="step-titles">
      <p class="kicker">{esc(step["phase"]).capitalize()}</p>
      <h2 id="step-title-{step["n"]}">{esc(step["title"])}</h2>
      <p class="sub">{esc(step["sub"])}</p>
    </div>
  </div>
  <div class="parts-ribbon"><p>Pezzi per questo passo</p><div class="part-chips">{parts}</div></div>
  <figure class="scene-panel">{scene}<figcaption>I pezzi gialli sono quelli nuovi di questo passo.</figcaption></figure>
  <p class="instruction">{esc(step["instruction"])}</p>
  <div class="coords">{coords}</div>
  {checks}
  <div class="tip"><strong>Consiglio:</strong> {esc(step["tip"])}</div>
  <div class="step-footer">
    <label class="done-check"><input type="checkbox" aria-label="Ho fatto questo passo"> Ho fatto questo passo</label>
    <div class="dots" aria-hidden="true">{dots}</div>
  </div>
  <footer class="page-footer"><span>{esc(title)} · {esc(hardware)} · firmware {esc(manifest["firmware_version"])}</span><span class="page-number"></span></footer>
</article>"""
        )

    extras_note = (
        f'<p class="warning-box">{esc(" ".join(manifest["warnings"]))}</p>'
        if manifest.get("warnings")
        else ""
    )
    kit_count = int(manifest["kit_count"])
    steps_count = int(manifest["steps_count"])
    kit_page = f"""<article class="page kit-page" aria-labelledby="kit-title">
  <header class="page-runner"><span>Distinta dei componenti</span><span>Kit</span></header>
  <p class="kicker">Prepara i pezzi</p>
  <h2 id="kit-title">Kit del circuito: {kit_count} pezzi</h2>
  <p class="lead">Spunta ogni pezzo quando l'hai trovato sul tavolo. Nel kit non contiamo il cavo USB e il computer.</p>
  {extras_note}
  <div class="progress-box"><strong>Progresso kit:</strong> <span class="progress-track"><span class="progress-fill"></span></span> <span>{kit_count} pezzi da preparare</span></div>
  <div class="kit-grid">{"".join(kit_rows)}</div>
  <div class="kit-total"><strong>Totale pezzi:</strong> {kit_count} <span>· {len(wires)} fili</span></div>
  <section class="note-card"><h3>Serve anche a casa</h3><p>Cavo USB per collegare la scheda e un computer con il browser. Non sono contati nel kit.</p></section>
  <section class="note-card"><h3>Consiglio furbo</h3><p>Metti i pezzi in fila nell'ordine dei passi. Prendi un piatto o una scatola per non perdere i pezzi piccoli.</p></section>
  <p class="small-warning">Pezzi piccoli: tienili lontano dalla bocca e dagli animali. Chiedi aiuto a un adulto se non sai dove metterli.</p>
  <footer class="page-footer"><span>{esc(title)} · {esc(hardware)} · firmware {esc(manifest["firmware_version"])}</span><span class="page-number"></span></footer>
</article>"""

    breadboard_guide = f"""<article class="page guide-page" aria-labelledby="guide-title">
  <header class="page-runner"><span>Guida alla breadboard</span><span>Prima di iniziare</span></header>
  <p class="kicker">Capire la basetta</p>
  <h2 id="guide-title">La breadboard è una piccola città di fori</h2>
  <div class="breadboard-diagram">
    <svg viewBox="0 0 900 260" role="img" aria-label="Disegno della breadboard con binari più e meno, colonne e gola centrale">
      <rect x="20" y="20" width="860" height="220" rx="18" fill="#f8fafc" stroke="#0f172a" stroke-width="4"/>
      <line x1="40" y1="62" x2="860" y2="62" stroke="#dc2626" stroke-width="5"/>
      <line x1="40" y1="86" x2="860" y2="86" stroke="#0f172a" stroke-width="5"/>
      <line x1="40" y1="174" x2="860" y2="174" stroke="#dc2626" stroke-width="5"/>
      <line x1="40" y1="198" x2="860" y2="198" stroke="#0f172a" stroke-width="5"/>
      <line x1="40" y1="130" x2="860" y2="130" stroke="#64748b" stroke-width="16"/>
      <text x="30" y="52" font-size="18" font-weight="700" fill="#b91c1c">+ binario rosso</text>
      <text x="30" y="112" font-size="18" font-weight="700" fill="#0f172a">− binario blu/nero</text>
      <text x="390" y="136" font-size="18" font-weight="700" fill="#ffffff">GOLA</text>
      <text x="30" y="228" font-size="18" font-weight="700" fill="#1d4ed8">Colonne: ogni colonna collega i fori in verticale</text>
    </svg>
  </div>
  <ol class="rule-cards">
    <li><strong>1. I binari + e −</strong><span>Portano l'energia a tutti i pezzi. Il rosso è il +, il nero o il blu è il −.</span></li>
    <li><strong>2. Le colonne</strong><span>Ogni colonna è una piccola corriera: i fori della stessa colonna sono collegati tra loro.</span></li>
    <li><strong>3. La gola centrale</strong><span>È un fiume: la parte sopra e quella sotto non si toccano. I pezzi si infilano a cavallo della gola.</span></li>
  </ol>
  <div class="legend"><span><i class="swatch swatch-red"></i> rosso = corrente +</span><span><i class="swatch swatch-black"></i> nero = terra −</span><span><i class="swatch swatch-blue"></i> blu = segnale</span><span><i class="swatch swatch-yellow"></i> giallo = pezzo nuovo</span></div>
  <p class="tip"><strong>Consiglio:</strong> non forzare i piedini. Se un pezzo non entra, controlla di essere sulla colonna giusta.</p>
  <footer class="page-footer"><span>{esc(title)} · {esc(hardware)} · firmware {esc(manifest["firmware_version"])}</span><span class="page-number"></span></footer>
</article>"""

    cover = f"""<article class="page cover-page" aria-labelledby="cover-title">
  <div class="brand-line"><span class="brand-mark">Device Manager</span><span>Playbook del circuito</span></div>
  <p class="kicker">Libretto di montaggio</p>
  <h1 id="cover-title">{esc(title)}</h1>
  <p class="tagline">Costruiamo insieme un circuito passo dopo passo.</p>
  <div class="chips">
    <span class="chip">Difficoltà: {esc(manifest["difficulty"])}</span>
    <span class="chip">{esc(manifest["estimated_time"])}</span>
    <span class="chip">{esc(manifest["age_text"])}</span>
    <span class="chip">Kit {kit_count} pezzi</span>
    <span class="chip">{steps_count} passi</span>
  </div>
  <figure class="hero-panel">{hero_svg}<figcaption>Il circuito finito: {esc(hardware)}, firmware {esc(manifest["firmware_version"])}.</figcaption></figure>
  <div class="safety-box">
    <h2>Prima di iniziare: 3 regole di sicurezza</h2>
    <ul>
      <li>Non serve il saldatore: i pezzi si infilano solo a mano.</li>
      <li>Tieni il cavo USB staccato mentre monti il circuito.</li>
      <li>La prima volta che accendi, chiama un adulto.</li>
    </ul>
  </div>
  <p class="small-warning">Solo bassa tensione e banco virtuale. Non collegare mai la breadboard alla corrente di casa (230 V).</p>
  <footer class="page-footer"><span>{esc(title)} · {esc(hardware)} · firmware {esc(manifest["firmware_version"])}</span><span class="page-number"></span></footer>
</article>"""

    final_page = f"""<article class="page final-page" aria-labelledby="final-title">
  <header class="page-runner"><span>Accendi e gioca</span><span>Finale</span></header>
  <p class="kicker">Hai finito il montaggio!</p>
  <h2 id="final-title">Accendi e gioca</h2>
  <ol class="final-actions">
    <li><strong>Collega la scheda</strong><span>Con un adulto, collega la scheda {esc(hardware)} al computer con il cavo USB.</span></li>
    <li><strong>Apri il simulatore</strong><span>Nel browser apri il Simulatore e carica questo progetto.</span></li>
    <li><strong>Compila e fai il Flash</strong><span>Premi Compila, poi Flash per caricare il firmware sul dispositivo virtuale.</span></li>
    <li><strong>Osserva e gioca</strong><span>Il LED si accende sul banco virtuale: prova a premere il pulsante e guarda cosa succede. Non è un LED vero.</span></li>
  </ol>
  <section class="troubleshooting"><h3>Se qualcosa non funziona</h3>
    <table><thead><tr><th>Problema</th><th>Cosa controllare</th></tr></thead><tbody>
      <tr><td>Il LED non si accende</td><td>Controlla la gamba lunga (+) e la gamba corta (−), poi il valore del resistore.</td></tr>
      <tr><td>Il firmware non compila</td><td>Leggi il messaggio rosso del simulatore e controlla il RobotFile statico nel progetto.</td></tr>
      <tr><td>Il circuito non è collegato</td><td>Segui di nuovo i passi dei fili e controlla che ogni estremità sia nel foro giusto.</td></tr>
      <tr><td>Un pezzo si muove</td><td>Spingilo bene nel foro senza forzare. Se serve, chiedi a un adulto.</td></tr>
    </tbody></table>
  </section>
  <section class="learned"><h3>Hai imparato</h3><div class="chips"><span class="chip">Leggere un circuito</span><span class="chip">Seguire istruzioni passo passo</span><span class="chip">Rispettare la polarità</span><span class="chip">Usare un resistore</span><span class="chip">Collegare i fili nel verso giusto</span></div></section>
  <section class="adult-note"><h3>Per i grandi</h3><p>Playbook generato dal circuito salvato: {esc(title)} · {esc(hardware)} · firmware {esc(manifest["firmware_version"])} · revisione {rev}. Il LED si accende solo sul banco virtuale; nessun hardware fisico viene programmato. Kit generato dinamicamente, {kit_count} pezzi, {steps_count} passi. Playbook ID <code>{esc(playbook_id)}</code>.</p></section>
  <footer class="page-footer"><span>{esc(title)} · generato dal circuito · {esc(hardware)} · firmware {esc(manifest["firmware_version"])}</span><span class="page-number"></span></footer>
</article>"""

    css = """
:root{color-scheme:light;--navy:#0f172a;--blue:#1d4ed8;--sky:#eef5ff;--amber:#f59e0b;--amber-soft:#fef3c7;--muted:#475569;--line:#cbd5e1;--paper:#fff}
*{box-sizing:border-box}
html{background:#dbe6f5}
body{margin:0;color:var(--navy);font-family:"Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;line-height:1.45;font-size:16px}
.toolbar{position:sticky;top:0;z-index:20;background:#0f172a;color:#fff;display:flex;align-items:center;gap:16px;padding:12px 22px;min-height:56px}
.toolbar .toolbar-title{font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1}
.toolbar .toolbar-note{font-size:.85rem;color:#cbd5e1;white-space:nowrap}
.toolbar a{display:inline-flex;align-items:center;min-height:44px;padding:0 16px;border-radius:10px;background:#f59e0b;color:#0f172a;font-weight:700;text-decoration:none;white-space:nowrap}
.toolbar a:focus-visible,.kit-check input:focus-visible{outline:3px solid #fde047;outline-offset:2px}
.book{max-width:210mm;margin:24px auto;padding:0 12px 40px}
.page{background:var(--paper);width:210mm;min-height:297mm;margin:0 auto 22px;padding:16mm 15mm 13mm;position:relative;display:flex;flex-direction:column;box-shadow:0 14px 35px rgba(15,23,42,.18);border-radius:4px;break-after:page;page-break-after:always}
.page-runner{display:flex;justify-content:space-between;color:var(--muted);font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;border-bottom:1px solid var(--line);padding-bottom:8px;margin-bottom:14px}
.page-footer{margin-top:auto;display:flex;justify-content:space-between;gap:12px;color:var(--muted);font-size:11px;border-top:1px solid var(--line);padding-top:8px}
.page-number:after{counter-increment:page;content:counter(page)}
.kicker{margin:0 0 4px;color:var(--blue);font-weight:800;text-transform:uppercase;letter-spacing:.08em;font-size:12px}
h1{font-size:38px;line-height:1.08;margin:0 0 8px;overflow-wrap:anywhere}
h2{font-size:27px;line-height:1.15;margin:0 0 8px;overflow-wrap:anywhere}
h3{font-size:18px;margin:0 0 8px}
.tagline{font-size:19px;color:var(--muted);margin:0 0 16px}
.brand-line{display:flex;justify-content:space-between;align-items:center;color:var(--muted);font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;margin-bottom:24px}
.brand-mark{background:var(--blue);color:#fff;border-radius:999px;padding:6px 12px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 14px}
.chip{background:var(--sky);border:1px solid #bfdbfe;border-radius:999px;padding:6px 12px;font-weight:700;font-size:13px}
.hero-panel,.scene-panel{margin:0 0 14px;background:#eef5ff;border:1px solid #bfdbfe;border-radius:16px;padding:10px}
.scene{width:100%;height:auto;display:block;border-radius:12px}
figcaption{font-size:12px;color:var(--muted);margin-top:6px;text-align:center}
.safety-box{background:var(--amber-soft);border:2px solid var(--amber);border-radius:14px;padding:12px 16px;margin:8px 0 12px}
.safety-box h2{font-size:18px;margin:0 0 6px}
.safety-box ul{margin:0;padding-left:20px}
.safety-box li{margin:3px 0}
.small-warning{font-size:12px;color:var(--muted);margin-top:8px}
.lead{color:var(--muted);margin:0 0 12px}
.warning-box{background:#fff7ed;border:2px solid var(--amber);border-radius:12px;padding:10px 12px;font-size:14px;margin:0 0 12px}
.progress-box{display:flex;align-items:center;gap:10px;flex-wrap:wrap;background:var(--sky);border-radius:12px;padding:10px 12px;margin:0 0 12px;font-size:13px}
.progress-track{display:inline-block;width:130px;height:12px;border-radius:999px;background:#cbd5e1;overflow:hidden}
.progress-fill{display:block;width:0;height:100%;background:var(--blue)}
.kit-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.kit-group{border:1px solid var(--line);border-radius:14px;padding:10px 12px;break-inside:avoid}
.kit-group h3{font-size:15px;margin-bottom:6px;color:var(--blue)}
.kit-group ul{list-style:none;margin:0;padding:0;display:grid;gap:6px}
.kit-check{display:flex;align-items:center;gap:8px;min-height:44px;cursor:pointer}
.kit-check input{width:20px;height:20px;flex:none;accent-color:var(--blue)}
.kit-icon{width:36px;height:36px;flex:none;display:inline-flex}
.kit-icon .icon{width:100%;height:100%}
.kit-copy{display:flex;flex-direction:column;flex:1;min-width:0;font-size:13px}
.kit-copy span{color:var(--muted);font-size:11px}
.kit-qty{font-weight:800;white-space:nowrap}
.kit-item.is-extra{opacity:.85;border-left:3px solid var(--amber);padding-left:6px}
.kit-total{display:flex;gap:8px;align-items:baseline;border-top:2px solid var(--navy);margin:12px 0;padding-top:8px;font-size:18px}
.note-card{border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin-bottom:10px;break-inside:avoid}
.note-card p{margin:0;font-size:14px}
.step-head{display:flex;align-items:flex-start;gap:14px;margin-bottom:10px}
.step-number{flex:none;width:62px;height:62px;border-radius:50%;background:var(--blue);color:#fff;display:flex;align-items:center;justify-content:center;font-size:32px;font-weight:800}
.step-titles{min-width:0}
.sub{margin:0;color:var(--muted);font-size:15px}
.parts-ribbon{background:#fffbeb;border:2px solid var(--amber);border-radius:14px;padding:8px 12px;margin-bottom:10px;break-inside:avoid}
.parts-ribbon p{margin:0 0 4px;font-weight:800;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:#92400e}
.part-chips{display:flex;flex-wrap:wrap;gap:8px}
.part-chip{display:inline-flex;align-items:center;gap:6px;background:#fff;border:1px solid #fbbf24;border-radius:999px;padding:4px 10px;font-size:13px}
.part-chip .icon{width:26px;height:26px}
.instruction{font-size:20px;font-weight:800;line-height:1.3;border-left:6px solid var(--amber);padding-left:12px;margin:10px 0}
.coords{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}
.coord-chip{background:var(--sky);border:1px solid #bfdbfe;border-radius:999px;padding:5px 10px;font-size:13px;font-weight:700}
.tip{background:#f0fdf4;border:1px solid #86efac;border-radius:12px;padding:10px 12px;font-size:14px;margin:10px 0}
.check-list{margin:8px 0;padding-left:22px;font-size:15px}
.check-list li{margin:4px 0}
.step-footer{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-top:8px;flex-wrap:wrap}
.done-check{display:inline-flex;align-items:center;gap:8px;min-height:44px;font-weight:700;cursor:pointer}
.done-check input{width:22px;height:22px;accent-color:var(--blue)}
.dots{display:flex;gap:6px}
.dot{width:11px;height:11px;border-radius:50%;background:#cbd5e1}
.dot.is-done{background:#16a34a}
.dot.is-current{background:var(--blue);outline:2px solid #93c5fd;outline-offset:2px}
.breadboard-diagram{background:#eef5ff;border:1px solid #bfdbfe;border-radius:16px;padding:10px;margin-bottom:12px}
.breadboard-diagram svg{width:100%;height:auto;display:block}
.rule-cards{list-style:none;margin:0 0 12px;padding:0;display:grid;gap:8px}
.rule-cards li{border:1px solid var(--line);border-radius:12px;padding:10px 12px;display:flex;flex-direction:column;gap:2px}
.rule-cards span{font-size:14px;color:var(--muted)}
.legend{display:flex;flex-wrap:wrap;gap:12px;font-size:13px;margin:10px 0}
.swatch{display:inline-block;width:14px;height:14px;border-radius:4px;margin-right:5px;vertical-align:middle;border:1px solid rgba(0,0,0,.2)}
.swatch-red{background:#dc2626}.swatch-black{background:#0f172a}.swatch-blue{background:#0b5cad}.swatch-yellow{background:#f59e0b}
.final-actions{margin:0 0 14px;padding-left:22px;display:grid;gap:8px}
.final-actions li strong{display:block}
.final-actions li span{font-size:14px;color:var(--muted)}
.troubleshooting table{width:100%;border-collapse:collapse;font-size:13px;margin-bottom:14px}
.troubleshooting th,.troubleshooting td{border:1px solid var(--line);padding:7px 9px;text-align:left;vertical-align:top}
.troubleshooting th{background:var(--sky)}
.learned{margin-bottom:14px}
.adult-note{background:#f8fafc;border:1px dashed #94a3b8;border-radius:12px;padding:10px 12px;font-size:12px;color:var(--muted);margin-top:auto}
@media (max-width:640px){body{font-size:15px}.toolbar{padding:8px 12px;gap:8px;flex-wrap:nowrap}.toolbar-title{font-size:13px}.toolbar-note{display:none}.toolbar a{min-height:44px;padding:0 10px;font-size:12px}.book{padding:0 8px 24px;margin:12px auto}.page{width:100%;min-height:0;padding:18px 14px;border-radius:12px;margin-bottom:14px}.kit-grid{grid-template-columns:1fr}h1{font-size:30px}h2{font-size:23px}.step-number{width:48px;height:48px;font-size:25px}.instruction{font-size:18px}.scene-panel{padding:4px}.page-footer{font-size:10px}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
@page{size:A4 portrait;margin:0}
@media print{html,body{background:#fff}body{-webkit-print-color-adjust:exact;print-color-adjust:exact}.toolbar{display:none}.book{max-width:none;margin:0;padding:0}.page{width:210mm;height:297mm;min-height:297mm;margin:0;padding:15mm 15mm 12mm;box-shadow:none;border-radius:0;overflow:hidden}.page:last-child{break-after:auto;page-break-after:auto}}
"""
    return f"""<!doctype html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Playbook · {esc(title)} — Device Manager</title>
<meta name="generator" content="Device Manager Playbook">
<style>{css}</style>
</head>
<body>
<header class="toolbar">
  <span class="brand-mark">Device Manager</span>
  <span class="toolbar-title">Playbook · {esc(title)}</span>
  <span class="toolbar-note">Salvato in MagicBox storage · revisione {rev} · {esc(generated)}</span>
  <a href="pdf" download>Scarica PDF</a>
</header>
<main class="book" aria-label="Playbook del circuito {esc(title)}">
{cover}
{kit_page}
{breadboard_guide}
{"".join(step_pages)}
{final_page}
</main>
</body>
</html>"""
