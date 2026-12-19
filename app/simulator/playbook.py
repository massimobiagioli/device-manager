# ruff: noqa: E501
"""Deterministic Playbook generator: dynamic kit, LEGO-style steps and standalone HTML."""

from __future__ import annotations

import html
import json
import math
import re
import unicodedata
from typing import Any

PLAYBOOK_RENDER_VERSION = 2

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
        return (
            "Pulsante a pressione" if contact == "NO" else "Pulsante a pressione (chiuso a riposo)"
        )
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


PHASE_LABELS = {
    "preparation": "Preparazione",
    "assembly": "Montaggio",
    "inspection": "Controllo finale",
}
BREADBOARD_ROWS = "ABCDEFGHIJ"
MOUNT_PORTS = {
    "resistor": ("p1", "p2"),
    "led": ("a", "k"),
    "pushbutton": ("p1", "p2"),
    "power": ("plus", "minus"),
}
MOUNT_GAPS = {"resistor": 7, "led": 2, "pushbutton": 3, "power": 3}
MOUNT_PREFERRED_ROWS = {
    "resistor": ("D", "C", "E", "B"),
    "led": ("B", "C", "D", "A"),
    "pushbutton": ("C", "D", "B", "E"),
    "power": ("B", "C", "D"),
}
MOUNT_LABELS = {
    "resistor": "resistore",
    "led": "LED",
    "pushbutton": "pulsante",
    "power": "alimentazione",
}
MOUNT_ROLES = {
    "resistor": {"p1": "Gamba 1", "p2": "Gamba 2"},
    "led": {"a": "Gamba lunga (+)", "k": "Gamba corta (−)"},
    "pushbutton": {"p1": "Piede 1", "p2": "Piede 2"},
    "power": {"plus": "Morsetto +", "minus": "Morsetto −"},
}
RESISTOR_BAND_COLORS = (
    "#0f172a",
    "#7c3aed",
    "#b91c1c",
    "#ea580c",
    "#eab308",
    "#16a34a",
    "#2563eb",
    "#a855f7",
    "#64748b",
    "#f8fafc",
)


def parse_hole(hole_id: Any) -> dict[str, Any] | None:
    """Parse a physical breadboard hole id into row/column or rail coordinates."""
    text = str(hole_id or "").strip().upper()
    row_match = re.fullmatch(r"([A-J])(\d+)", text)
    if row_match:
        return {
            "id": text,
            "kind": "row",
            "row": row_match.group(1),
            "column": int(row_match.group(2)),
            "rail": None,
            "index": None,
            "side": "top" if row_match.group(1) <= "E" else "bottom",
        }
    rail_match = re.fullmatch(r"([TB])([+-])(\d+)", text)
    if rail_match:
        rail = f"{rail_match.group(1)}{rail_match.group(2)}"
        return {
            "id": text,
            "kind": "rail",
            "row": None,
            "column": None,
            "rail": rail,
            "index": int(rail_match.group(3)),
            "side": "top" if rail_match.group(1) == "T" else "bottom",
        }
    return None


def hole_description(hole_id: Any) -> str:
    meta = parse_hole(hole_id)
    if meta is None:
        return f"foro {hole_id}"
    if meta["kind"] == "row":
        return f"foro {meta['id']} (riga {meta['row']}, colonna {meta['column']})"
    sign = "binario +" if meta["rail"].endswith("+") else "binario −"
    where = "in alto" if meta["rail"].startswith("T") else "in basso"
    return f"foro {meta['id']} ({sign} {where})"


def resistor_band_colors(ohms: Any) -> tuple[str, str, str, str]:
    try:
        value = float(ohms)
    except TypeError, ValueError:
        value = 220.0
    if value <= 0:
        value = 220.0
    # Normalize to two significant digits and a multiplier for a 4-band resistor.
    exponent = int(math.floor(math.log10(value))) - 1
    digits = int(round(value / (10**exponent))) if value > 0 else 22
    if digits >= 100:
        digits = int(round(digits / 10.0))
        exponent += 1
    if digits < 10:
        digits = int(round(digits * 10))
        exponent -= 1
    first = max(0, min(9, digits // 10))
    second = max(0, min(9, digits % 10))
    multiplier = max(0, min(9, exponent))
    return (
        RESISTOR_BAND_COLORS[first],
        RESISTOR_BAND_COLORS[second],
        RESISTOR_BAND_COLORS[multiplier],
        "#c9a53a",
    )


def build_circuit_layout(
    components: list[dict[str, Any]], wires: list[dict[str, Any]]
) -> dict[str, Any]:
    """Resolve real breadboard seats and physical wire insertion holes.

    Mounted components use the occupants stored in the saved breadboard holes.
    If a connected component is not mounted yet, the Playbook suggests free
    holes on the breadboard with the same column spacing as the simulator
    widgets, so every assembly step still tells the beginner exactly where to
    plug the legs in. Wire endpoints that refer to a component pin are mapped
    to a free hole in the same vertical strip (row A on the top side, row J on
    the bottom side), as on a real breadboard.
    """
    components_by_id = {
        str(c.get("id")): c for c in components if isinstance(c, dict) and c.get("id")
    }
    breadboard = next(
        (c for c in components if isinstance(c, dict) and c.get("kind") == "breadboard"),
        None,
    )
    columns, rows = _breadboard_dimensions(component_properties(breadboard or {}))
    available_rows = BREADBOARD_ROWS[:rows]
    occupied: set[str] = set()
    reserved_cols: dict[str, set[int]] = {"top": set(), "bottom": set()}
    seats: dict[str, dict[str, dict[str, Any]]] = {}
    full_seats: dict[str, dict[str, dict[str, Any]]] = {}
    if breadboard is not None:
        holes = breadboard.get("holes")
        if isinstance(holes, list):
            for raw_hole in holes:
                if not isinstance(raw_hole, dict):
                    continue
                meta = parse_hole(raw_hole.get("id"))
                if meta is None:
                    continue
                occupant = raw_hole.get("occupant")
                if not isinstance(occupant, dict):
                    continue
                cid = str(occupant.get("componentId") or "")
                port = str(occupant.get("portId") or "")
                target = components_by_id.get(cid)
                if not target or not port:
                    continue
                if target.get("kind") in ("board", "breadboard"):
                    continue
                occupied.add(meta["id"])
                if meta["kind"] == "row":
                    reserved_cols[meta["side"]].add(int(meta["column"]))
                meta = dict(meta)
                meta["source"] = "saved"
                seats.setdefault(cid, {})[port] = meta

    connected_ids: set[str] = set()
    for wire in wires:
        if not isinstance(wire, dict):
            continue
        for side in ("from", "to"):
            endpoint = wire.get(side)
            if isinstance(endpoint, dict):
                cid = endpoint.get("componentId")
                if isinstance(cid, str) and cid in components_by_id:
                    connected_ids.add(cid)

    if breadboard is not None:
        for component in sorted(
            (c for c in components if isinstance(c, dict) and c.get("id")),
            key=lambda c: str(c.get("id")),
        ):
            cid = str(component.get("id"))
            kind = str(component.get("kind"))
            if cid not in connected_ids or kind not in MOUNT_PORTS:
                continue
            ports = MOUNT_PORTS[kind]
            if all(port in seats.get(cid, {}) for port in ports):
                full_seats[cid] = {port: seats[cid][port] for port in ports}
                continue
            gap = MOUNT_GAPS[kind]
            if columns - gap < 1:
                continue
            row_candidates = [
                row
                for row in MOUNT_PREFERRED_ROWS.get(kind, ("C", "D", "B"))
                if row in available_rows
            ] + [row for row in available_rows if row not in MOUNT_PREFERRED_ROWS.get(kind, ())]
            placed: dict[str, dict[str, Any]] | None = None
            for row in row_candidates:
                side = "top" if row <= "E" else "bottom"
                for start in range(1, columns - gap + 1):
                    cols = [start, start + gap]
                    hole_ids = [f"{row}{col}" for col in cols]
                    if any(hole in occupied for hole in hole_ids):
                        continue
                    if any(col in reserved_cols[side] for col in cols):
                        continue
                    placed = {}
                    for port, col in zip(ports, cols, strict=True):
                        hole_id = f"{row}{col}"
                        meta = parse_hole(hole_id) or {}
                        meta = dict(meta)
                        meta["source"] = "suggested"
                        placed[port] = meta
                        occupied.add(hole_id)
                        reserved_cols[side].add(col)
                    break
                if placed:
                    break
            if placed:
                full_seats[cid] = placed

    wire_holes: dict[tuple[str, str], str] = {}
    used_wire_holes: set[str] = set()
    for cid, seat in full_seats.items():
        for port, meta in seat.items():
            if meta["kind"] != "row":
                continue
            row = str(meta["row"])
            col = int(meta["column"])
            side = str(meta["side"])
            if side == "top":
                candidates = [r for r in "ABCDE" if r in available_rows and r != row]
            else:
                candidates = [r for r in "JIHGF" if r in available_rows and r != row]
            chosen = None
            for candidate_row in candidates:
                hole_id = f"{candidate_row}{col}"
                if hole_id not in occupied and hole_id not in used_wire_holes:
                    chosen = hole_id
                    break
            if chosen is None:
                chosen = str(meta["id"])
            wire_holes[(cid, port)] = chosen
            used_wire_holes.add(chosen)

    return {
        "breadboard": breadboard,
        "board": next(
            (c for c in components if isinstance(c, dict) and c.get("kind") == "board"),
            None,
        ),
        "columns": columns,
        "rows": rows,
        "seats": seats,
        "full_seats": full_seats,
        "wire_holes": wire_holes,
    }


def _hole_label_with_role(component: dict[str, Any], port: str, hole: dict[str, Any]) -> str:
    kind = str(component.get("kind") or "")
    role = MOUNT_ROLES.get(kind, {}).get(port)
    return f"{role.lower()}" if role else endpoint_label(component, port, "")


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _seat_rows_text(entries: list[dict[str, Any]]) -> str:
    rows = [entry["row"] for entry in entries]
    columns = [entry["column"] for entry in entries]
    if rows and all(row == rows[0] for row in rows):
        if len(set(columns)) == 1:
            return f"riga {rows[0]}, colonna {columns[0]}"
        return f"riga {rows[0]}, colonne {' e '.join(str(c) for c in columns)}"
    return " · ".join(
        f"{entry['role']} in riga {entry['row']}, colonna {entry['column']}" for entry in entries
    )


def _wire_endpoint(
    endpoint: dict[str, Any],
    components_by_id: dict[str, dict[str, Any]],
    layout: dict[str, Any],
    hardware: str,
) -> dict[str, Any]:
    cid = str(endpoint.get("componentId") or "")
    port = str(endpoint.get("portId") or "")
    component = components_by_id.get(cid)
    if component is None:
        return {
            "short": port or "?",
            "phrase": port or "un componente",
            "kind": "unknown",
        }
    kind = str(component.get("kind"))
    if kind == "breadboard":
        meta = parse_hole(port)
        hole_id = meta["id"] if meta else port.upper()
        return {
            "short": hole_id,
            "phrase": hole_description(hole_id),
            "kind": "hole",
            "hole": hole_id,
        }
    if kind == "board":
        pin = port.upper()
        return {
            "short": pin,
            "phrase": f"pin {pin} della scheda {hardware_label(str(component.get('hardware') or hardware))}",
            "kind": "pin",
            "component": component,
            "port": pin,
        }
    seat = layout["full_seats"].get(cid)
    wire_hole = layout["wire_holes"].get((cid, port))
    if wire_hole and seat and port in seat:
        seat_meta = seat[port]
        role = _hole_label_with_role(component, port, seat_meta)
        if seat_meta.get("kind") == "row":
            phrase = f"foro {wire_hole} (stessa colonna di {seat_meta['id']}, {role})"
        else:
            phrase = hole_description(wire_hole)
        return {
            "short": wire_hole,
            "phrase": phrase,
            "kind": "hole",
            "hole": wire_hole,
            "seat": seat_meta,
            "component": component,
            "port": port,
        }
    return {
        "short": endpoint_label(component, port, hardware),
        "phrase": endpoint_label(component, port, hardware),
        "kind": "port",
        "component": component,
        "port": port,
    }


def _join_phrases(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return f"{', '.join(items[:-1])} e {items[-1]}"


def _placement_tip(base_tip: str, port_wire_holes: list[tuple[str, str, str]]) -> str:
    hints = []
    for seat_hole, wire_hole, _role in port_wire_holes:
        if seat_hole == wire_hole:
            continue
        hints.append(
            f"I fori {seat_hole} e {wire_hole} sono collegati dalla stessa striscia verticale: "
            f"per questo il filo del foro {seat_hole} potrà entrare nel foro {wire_hole}."
        )
    if hints:
        return f"{base_tip} {' '.join(hints[:1])}"
    return base_tip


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
    layout = build_circuit_layout(components, wires)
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
    kind_order = {"resistor": 0, "led": 1, "pushbutton": 2, "power": 3}
    active.sort(key=lambda c: (kind_order.get(str(c.get("kind")), 9), str(c.get("id"))))

    def _natural_wire_key(wire: dict[str, Any]) -> tuple[Any, ...]:
        text = str(wire.get("id", ""))
        match = re.fullmatch(r"([^\d]*)(\d+)", text)
        if match:
            return (match.group(1), 0, int(match.group(2)), text)
        return (text, 1, 0, text)

    ordered_wires = sorted(
        (w for w in wires if isinstance(w, dict)),
        key=_natural_wire_key,
    )

    steps: list[dict[str, Any]] = []
    supports_ids = [str(c["id"]) for c in supports]
    placed_components: list[str] = list(supports_ids)
    placed_wires: list[str] = []
    breadboard = layout["breadboard"]
    board = layout["board"]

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
        dove: dict[str, Any] | None = None,
        target_holes: list[str] | None = None,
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
                "dove": dove,
                "visual": {
                    "visible": visible_ids,
                    "new": new_ids,
                    "visibleWires": visible_wires,
                    "newWires": new_wires,
                    "targetHoles": target_holes or [],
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
                f"Appoggia la breadboard davanti a te, con la gola al centro. "
                f"Metti la scheda {hardware_label(hardware)} a sinistra, "
                "con il connettore USB verso di te."
            )
            coords = [
                "Breadboard: lettere A–J a sinistra, numeri 1–30 in alto",
                f"Scheda {hardware_label(hardware)}: cerca i pin 3V3, GND e i segnali",
            ]
        elif breadboard:
            instruction = "Metti la breadboard davanti a te, con la gola al centro e i binari + e − in alto e in basso."
            coords = ["Breadboard: lettere A–J a sinistra, numeri in alto"]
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
        props = component_properties(component)
        label = component_label(component)
        seat = layout["full_seats"].get(cid) or {}
        ports_order = MOUNT_PORTS.get(kind, ())
        entries: list[dict[str, Any]] = []
        if breadboard is not None and all(port in seat for port in ports_order):
            for port in ports_order:
                meta = seat[port]
                if meta.get("kind") != "row":
                    entries = []
                    break
                entries.append(
                    {
                        "port": port,
                        "hole": str(meta["id"]),
                        "row": str(meta["row"]),
                        "column": int(meta["column"]),
                        "role": MOUNT_ROLES[kind][port],
                        "role_short": MOUNT_ROLES[kind][port].lower(),
                        "suggested": meta.get("source") == "suggested",
                    }
                )
        entries_by_port = {entry["port"]: entry for entry in entries}
        rows_text = _seat_rows_text(entries) if entries else ""
        port_wire_holes: list[tuple[str, str, str]] = []
        for entry in entries:
            wire_hole = layout["wire_holes"].get((cid, entry["port"]))
            if wire_hole:
                port_wire_holes.append((entry["hole"], wire_hole, entry["role_short"]))
        dove: dict[str, Any] | None = None
        target_holes: list[str] = []
        if entries:
            target_holes = [entry["hole"] for entry in entries]
            if kind == "resistor":
                value = format_resistance(props.get("resistanceOhm", 220))
                article_title = f"Dove va il resistore {value}"
            elif kind == "led":
                article_title = f"Dove va il LED {widget_color_label(props.get('color'))}"
            elif kind == "pushbutton":
                article_title = "Dove va il pulsante"
            elif kind == "power":
                article_title = (
                    f"Dove va l'alimentazione {format_voltage(props.get('voltage', 3.3))} V"
                )
            else:
                article_title = f"Dove va {label}"
            if kind == "pushbutton":
                note = (
                    f"{_cap(rows_text)}. Cerca la lettera {entries[0]['row']} sul lato della basetta "
                    f"e i numeri {' e '.join(str(e['column']) for e in entries)} in alto: "
                    "i due piedini entrano in questi due fori, sulla stessa riga."
                )
            elif kind == "resistor":
                note = (
                    f"{_cap(rows_text)}. Le due gambe stanno sulla stessa riga: "
                    "il resistore resta sopra la basetta e non ha verso."
                )
            elif kind == "led":
                sign_note = ""
                if entries[0]["row"] == entries[1]["row"]:
                    short_right = entries_by_port["k"]["column"] > entries_by_port["a"]["column"]
                    sign_note = (
                        " Il lato piatto guarda a destra."
                        if short_right
                        else " Il lato piatto guarda a sinistra."
                    )
                note = (
                    f"{_cap(rows_text)}. Gamba lunga (+) nel foro {entries_by_port['a']['hole']}, "
                    f"gamba corta (−) nel foro {entries_by_port['k']['hole']}.{sign_note}"
                )
            else:
                note = f"{_cap(rows_text)}."
            dove = {
                "type": kind,
                "title": article_title,
                "component_id": cid,
                "holes": entries,
                "note": note,
                "suggested": any(entry["suggested"] for entry in entries),
            }
        if kind == "led":
            color = widget_color_label(props.get("color"))
            title = (
                f"Inserisci il LED {color} nella breadboard" if entries else f"Metti il LED {color}"
            )
            sub = "Il LED si accende quando la corrente passa nel verso giusto."
            if entries:
                a_entry = entries_by_port["a"]
                k_entry = entries_by_port["k"]
                direction = ""
                if a_entry["row"] == k_entry["row"]:
                    direction = (
                        " Il lato piatto guarda a destra."
                        if k_entry["column"] > a_entry["column"]
                        else " Il lato piatto guarda a sinistra."
                    )
                instruction = (
                    f"Prendi il LED {color}. Infila la gamba lunga (+) nel foro {a_entry['hole']} "
                    f"e la gamba corta (−, lato piatto) nel foro {k_entry['hole']}: {rows_text}.{direction} "
                    "Il corpo resta sopra la basetta."
                )
                coords = [f"{entry['role']} → foro {entry['hole']}" for entry in entries]
            else:
                instruction = (
                    f"Prendi il LED {color}. Infilalo nella breadboard: la gamba lunga (+) "
                    "verso il resistore, la gamba corta (−, lato piatto) verso GND."
                    if breadboard
                    else f"Prendi il LED {color}. Collega la gamba lunga (+) verso il resistore e la gamba corta (−) verso GND."
                )
            tip = _placement_tip(
                "La gamba lunga è il +. La gamba corta, vicino al lato piatto, è il −.",
                port_wire_holes,
            )
        elif kind == "resistor":
            value = format_resistance(props.get("resistanceOhm", 220))
            title = (
                f"Inserisci il resistore {value} nella breadboard"
                if entries
                else f"Metti il resistore {value}"
            )
            sub = "Il resistore protegge il LED: senza, potrebbe bruciarsi."
            if entries:
                h1, h2 = entries[0], entries[1]
                instruction = (
                    f"Prendi il resistore {value}. Infila la prima gamba nel foro {h1['hole']} "
                    f"e la seconda nel foro {h2['hole']}: {rows_text}. Il resistore non ha verso."
                )
                coords = [f"{entry['role']} → foro {entry['hole']}" for entry in entries]
            else:
                instruction = (
                    f"Prendi il resistore {value}. Infila una gamba in una colonna libera "
                    "della breadboard e l'altra gamba due colonne più in là."
                    if breadboard
                    else f"Prendi il resistore {value}. Collega una gamba al pin del segnale e l'altra al LED."
                )
            tip = _placement_tip(
                "Il resistore non ha un verso: puoi girarlo come vuoi. Le due gambe devono stare in colonne diverse della stessa riga.",
                port_wire_holes,
            )
        elif kind == "pushbutton":
            contact = str(props.get("contactType") or "NO")
            title = "Inserisci il pulsante nella breadboard" if entries else "Metti il pulsante"
            sub = (
                "Il pulsante sarà il comando che accende il LED: resta chiuso a riposo e si apre mentre lo premi."
                if contact == "NC"
                else "Il pulsante sarà il comando che accende il LED: si chiude solo mentre lo tieni premuto."
            )
            if entries:
                h1, h2 = entries[0], entries[1]
                instruction = (
                    f"Prendi il pulsante a pressione. Infila i suoi due piedini nei fori {h1['hole']} "
                    f"e {h2['hole']}: {rows_text}. Il corpo resta sopra la basetta."
                )
                coords = [f"{entry['role']} → foro {entry['hole']}" for entry in entries]
            else:
                instruction = (
                    "Prendi il pulsante. Infilalo nella breadboard a cavallo della gola, "
                    "con i due piedini su colonne diverse."
                    if breadboard
                    else "Prendi il pulsante. Collega un piedino al segnale e l'altro a GND."
                )
            base_tip = (
                "Questo pulsante è normalmente chiuso: a riposo lascia passare la corrente."
                if contact == "NC"
                else "Il pulsante non ha polarità: i due lati sono intercambiabili. Premi con un dito: fa “clic” e torna su da solo."
            )
            tip = _placement_tip(base_tip, port_wire_holes)
        elif kind == "power":
            voltage = format_voltage(props.get("voltage", 3.3))
            title = (
                f"Inserisci l'alimentazione {voltage} V nella breadboard"
                if entries
                else f"Collega l'alimentazione {voltage} V"
            )
            sub = "L'alimentazione dà energia a tutto il circuito."
            if entries:
                instruction = (
                    f"Prendi l'alimentazione {voltage} V. Infila il morsetto + nel foro "
                    f"{entries_by_port['plus']['hole']} e il morsetto − nel foro {entries_by_port['minus']['hole']}: {rows_text}."
                )
                coords = [f"{entry['role']} → foro {entry['hole']}" for entry in entries]
            else:
                instruction = (
                    f"Prendi l'alimentazione {voltage} V. Collega il segno + al binario rosso "
                    "e il segno − al binario blu."
                    if breadboard
                    else f"Prendi l'alimentazione {voltage} V. Collega il + al pin di alimentazione e il − a GND."
                )
            tip = _placement_tip(
                "Controlla i segni + e −: l'alimentazione ha un verso.",
                port_wire_holes,
            )
        else:
            title = f"Metti {label}"
            sub = "Aggiungi questo pezzo al circuito."
            instruction = f"Prendi {label} e infilalo nella breadboard seguendo i collegamenti."
            tip = "Chiedi a un adulto se non sei sicuro di dove va questo pezzo."
        if entries:
            coords = [f"{entry['role']} → foro {entry['hole']}" for entry in entries]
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
            dove=dove,
            target_holes=target_holes,
        )

    for wire in ordered_wires:
        wire_id = str(wire.get("id"))
        color_label = wire_color_label(wire.get("color"))
        raw_endpoints = _endpoint_components(wire, components_by_id)
        physical = [
            _wire_endpoint(
                {"componentId": cid, "portId": port},
                components_by_id,
                layout,
                hardware,
            )
            for _comp, port, cid in raw_endpoints
        ]
        first = (
            physical[0]
            if physical
            else {"short": "?", "phrase": "un componente", "kind": "unknown"}
        )
        second = (
            physical[1]
            if len(physical) > 1
            else {"short": "?", "phrase": "un altro componente", "kind": "unknown"}
        )

        def insert_phrase(endpoint: dict[str, Any]) -> str:
            phrase = str(endpoint["phrase"])
            if phrase.startswith(("foro ", "pin ")):
                return f"nel {phrase}"
            return f"in {phrase}"

        placed_wires.append(wire_id)
        tip_for_color = {
            "rosso": "Il filo rosso porta la corrente + (positiva).",
            "nero": "Il filo nero è il ritorno a terra GND (−).",
            "blu": "Il filo blu porta il segnale: collegalo con calma nel verso giusto.",
            "verde": "Il filo verde collega a GND (−) o porta il segnale: controlla bene i due fori prima di inserirlo.",
            "giallo": "Il filo giallo serve per un collegamento del segnale: seguilo con calma.",
            "viola": "Il filo viola ti aiuta a non confondere questo collegamento.",
            "azzurro": "Il filo azzurro ti aiuta a non confondere questo collegamento.",
        }.get(
            color_label,
            f"Il colore {color_label} ti aiuta a non confondere questo filo.",
        )
        add_step(
            step_id=f"wire-{wire_id}",
            phase="assembly",
            title=f"Collega il filo {color_label}",
            sub=f"Il filo unisce {first['short']} e {second['short']}.",
            parts=[{"widget": "wire", "label": f"Filo {color_label}", "qty": 1, "icon": "wire"}],
            instruction=(
                f"Prendi un filo {color_label}. Infila un'estremità {insert_phrase(first)} "
                f"e l'altra {insert_phrase(second)}."
            ),
            coords=[f"{first['short']} → {second['short']}"],
            tip=tip_for_color,
            visible_ids=[str(c["id"]) for c in supports] + [str(c["id"]) for c in active],
            new_ids=[],
            visible_wires=list(placed_wires),
            new_wires=[wire_id],
            target_holes=[
                endpoint["hole"]
                for endpoint in (first, second)
                if endpoint.get("kind") == "hole" and endpoint.get("hole")
            ],
        )

    leds = [c for c in active if c.get("kind") == "led"]
    resistors = [c for c in active if c.get("kind") == "resistor"]
    buttons = [c for c in active if c.get("kind") == "pushbutton"]
    checks = [f"La scheda è {hardware_label(hardware)} e il firmware è {firmware_version}."]
    for led in leds:
        cid = str(led["id"])
        seat = layout["full_seats"].get(cid) or {}
        color = widget_color_label(component_properties(led).get("color"))
        if "a" in seat and "k" in seat:
            checks.append(
                f"Guarda il LED {color}: la gamba lunga (+) è nel foro {seat['a']['id']} e quella corta (−) nel foro {seat['k']['id']}."
            )
        else:
            checks.append(
                f"Guarda il LED {color}: la gamba lunga (+) va verso il resistore, quella corta (−) verso GND."
            )
    for resistor in resistors:
        cid = str(resistor["id"])
        seat = layout["full_seats"].get(cid) or {}
        value = format_resistance(component_properties(resistor).get("resistanceOhm", 220))
        if "p1" in seat and "p2" in seat:
            checks.append(
                f"Il resistore da {value} è infilato nei fori {seat['p1']['id']} e {seat['p2']['id']} e non è schiacciato."
            )
        else:
            checks.append(f"Il resistore da {value} è infilato bene e non è schiacciato.")
    for button in buttons:
        cid = str(button["id"])
        seat = layout["full_seats"].get(cid) or {}
        if "p1" in seat and "p2" in seat:
            checks.append(
                f"Il pulsante ha i due piedini nei fori {seat['p1']['id']} e {seat['p2']['id']}."
            )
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
    language = str(project.get("language") or "c")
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
        "render_version": PLAYBOOK_RENDER_VERSION,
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
        "language": project.get("language", "c"),
        "code": project.get("code", ""),
        "robotfile_hash": robotfile_hash,
        "playbook_render_version": PLAYBOOK_RENDER_VERSION,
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


def _scene_hole_positions(layout: dict[str, Any]) -> dict[str, tuple[float, float]]:
    bb = layout.get("breadboard")
    if not isinstance(bb, dict):
        return {}
    columns = int(layout["columns"])
    rows = int(layout["rows"])
    x0, y0, width = 306.0, 318.0, 836.0
    step_x = (width - 54.0) / max(1, columns - 1)
    positions: dict[str, tuple[float, float]] = {}
    row_y_top = {row: y0 + 68.0 + index * 23.0 for index, row in enumerate("ABCDE")}
    row_y_bottom = {row: y0 + 166.0 + index * 23.0 for index, row in enumerate("FGHIJ")}
    for row in BREADBOARD_ROWS[:rows]:
        y = row_y_top.get(row, row_y_bottom.get(row, y0 + 100))
        for col in range(1, columns + 1):
            positions[f"{row}{col}"] = (x0 + 26.0 + (col - 1) * step_x, y)
    for index in range(1, 26):
        x = x0 + 26.0 + ((index - 1) / 24.0) * (width - 54.0)
        positions[f"T+{index}"] = (x, y0 + 20.0)
        positions[f"T-{index}"] = (x, y0 + 36.0)
        positions[f"B+{index}"] = (x, y0 + 224.0)
        positions[f"B-{index}"] = (x, y0 + 240.0)
    return positions


def _overview_board_pins(
    components_by_id: dict[str, dict[str, Any]],
    wires: list[dict[str, Any]],
    visible_w: set[str],
) -> list[str]:
    pins: list[str] = []
    for wire in wires:
        if str(wire.get("id")) not in visible_w:
            continue
        for side in ("from", "to"):
            endpoint = wire.get(side) or {}
            comp = components_by_id.get(str(endpoint.get("componentId")))
            if comp and comp.get("kind") == "board":
                port = str(endpoint.get("portId") or "").upper()
                if port and port not in pins:
                    pins.append(port)
    return pins or ["3V3", "GND", "D4", "D2"]


def _svg_resistor_seated(
    points: list[tuple[float, float]],
    ohms: Any,
    *,
    scale: float,
    new_glow: bool,
) -> str:
    if len(points) < 2:
        return ""
    left, right = sorted(points, key=lambda item: item[0])[:2]
    cx = (left[0] + right[0]) / 2.0
    body_w = max(48.0 * scale, min(150.0 * scale, abs(right[0] - left[0]) - 42.0 * scale))
    body_h = 24.0 * scale
    body_y = min(left[1], right[1]) - 54.0 * scale
    body_y = max(74.0, body_y)
    band_colors = resistor_band_colors(ohms)
    bands = []
    start = cx - body_w / 2.0 + 14.0 * scale
    for index, color in enumerate(band_colors):
        bands.append(
            f'<rect x="{start + index * 12.0 * scale:.1f}" y="{body_y + 2:.1f}" '
            f'width="{4.5 * scale:.1f}" height="{body_h - 4:.1f}" fill="{color}"/>'
        )
    return (
        f"<g>"
        f'<path d="M {left[0]:.1f} {left[1]:.1f} L {left[0]:.1f} {body_y + body_h / 2:.1f} L {cx - body_w / 2:.1f} {body_y + body_h / 2:.1f}" '
        f'fill="none" stroke="#9aa8b6" stroke-width="{3.2 * scale:.1f}" stroke-linecap="round"/>'
        f'<path d="M {right[0]:.1f} {right[1]:.1f} L {right[0]:.1f} {body_y + body_h / 2:.1f} L {cx + body_w / 2:.1f} {body_y + body_h / 2:.1f}" '
        f'fill="none" stroke="#9aa8b6" stroke-width="{3.2 * scale:.1f}" stroke-linecap="round"/>'
        f'<rect x="{cx - body_w / 2:.1f}" y="{body_y:.1f}" width="{body_w:.1f}" height="{body_h:.1f}" '
        f'rx="{body_h / 2:.1f}" fill="#e8d2a2" stroke="#8f6f3d" stroke-width="{1.6 * scale:.1f}"/>'
        f"{''.join(bands)}"
        f"</g>"
    )


def _svg_led_seated(
    points: list[tuple[float, float]],
    color_hex: str,
    *,
    scale: float,
) -> str:
    if len(points) < 2:
        return ""
    left, right = sorted(points, key=lambda item: item[0])[:2]
    cx = (left[0] + right[0]) / 2.0
    base_y = max(90.0, min(left[1], right[1]) - 28.0 * scale)
    radius = 20.0 * scale
    return (
        f"<g>"
        f'<circle cx="{cx:.1f}" cy="{base_y - radius * 0.8:.1f}" r="{radius * 1.8:.1f}" fill="{color_hex}" opacity="0.16"/>'
        f'<path d="M {cx - 9 * scale:.1f} {base_y:.1f} Q {cx - 11 * scale:.1f} {left[1] - 4:.1f}, {left[0]:.1f} {left[1]:.1f}" '
        f'fill="none" stroke="#9aa8b6" stroke-width="{3.0 * scale:.1f}" stroke-linecap="round"/>'
        f'<path d="M {cx + 9 * scale:.1f} {base_y:.1f} Q {cx + 11 * scale:.1f} {right[1] - 4:.1f}, {right[0]:.1f} {right[1]:.1f}" '
        f'fill="none" stroke="#9aa8b6" stroke-width="{3.0 * scale:.1f}" stroke-linecap="round"/>'
        f'<path d="M {cx - radius:.1f} {base_y:.1f} V {base_y - radius * 0.55:.1f} '
        f'a {radius:.1f} {radius:.1f} 0 0 1 {radius * 2:.1f} 0 V {base_y:.1f} Z" '
        f'fill="{color_hex}" stroke="#7f1d1d" stroke-width="{1.5 * scale:.1f}"/>'
        f'<rect x="{cx - radius - 1:.1f}" y="{base_y - 3 * scale:.1f}" width="{radius * 2 + 2:.1f}" height="{6 * scale:.1f}" rx="2" fill="#7f1d1d" opacity="0.75"/>'
        f'<ellipse cx="{cx - radius * 0.35:.1f}" cy="{base_y - radius * 0.9:.1f}" rx="{4 * scale:.1f}" ry="{2.5 * scale:.1f}" fill="#fff" opacity="0.5"/>'
        f"</g>"
    )


def _svg_button_seated(points: list[tuple[float, float]], *, scale: float) -> str:
    if len(points) < 2:
        return ""
    left, right = sorted(points, key=lambda item: item[0])[:2]
    cx = (left[0] + right[0]) / 2.0
    body_w = max(46.0 * scale, min(86.0 * scale, abs(right[0] - left[0]) + 28.0 * scale))
    body_h = 36.0 * scale
    body_y = max(74.0, min(left[1], right[1]) - 58.0 * scale)
    cap_r = 11.0 * scale
    return (
        f"<g>"
        f'<path d="M {cx - body_w * 0.28:.1f} {body_y + body_h:.1f} Q {cx - body_w * 0.28:.1f} {left[1] - 4:.1f}, {left[0]:.1f} {left[1]:.1f}" '
        f'fill="none" stroke="#9aa8b6" stroke-width="{3.0 * scale:.1f}" stroke-linecap="round"/>'
        f'<path d="M {cx + body_w * 0.28:.1f} {body_y + body_h:.1f} Q {cx + body_w * 0.28:.1f} {right[1] - 4:.1f}, {right[0]:.1f} {right[1]:.1f}" '
        f'fill="none" stroke="#9aa8b6" stroke-width="{3.0 * scale:.1f}" stroke-linecap="round"/>'
        f'<rect x="{cx - body_w / 2:.1f}" y="{body_y:.1f}" width="{body_w:.1f}" height="{body_h:.1f}" '
        f'rx="{6 * scale:.1f}" fill="#22384a" stroke="#101f2c" stroke-width="{1.5 * scale:.1f}"/>'
        f'<rect x="{cx - body_w / 2 + 4:.1f}" y="{body_y + 4:.1f}" width="{body_w - 8:.1f}" height="{5 * scale:.1f}" rx="2" fill="#36536b" opacity="0.8"/>'
        f'<circle cx="{cx:.1f}" cy="{body_y + body_h * 0.52:.1f}" r="{cap_r:.1f}" fill="#e0473e" stroke="#8f221c" stroke-width="{1.4 * scale:.1f}"/>'
        f'<circle cx="{cx - cap_r * 0.35:.1f}" cy="{body_y + body_h * 0.52 - cap_r * 0.4:.1f}" r="{cap_r * 0.28:.1f}" fill="#fff" opacity="0.42"/>'
        f"</g>"
    )


def render_placement_svg(
    dove: dict[str, Any],
    component: dict[str, Any] | None,
    layout: dict[str, Any],
) -> str:
    """Zoomed breadboard view with labelled holes and the component already seated."""
    entries = [entry for entry in dove.get("holes", []) if entry.get("row") and entry.get("column")]
    if len(entries) < 2:
        return render_scene_svg(
            [component] if isinstance(component, dict) else [],
            [],
            aria_label=str(dove.get("title") or "Dove va il componente"),
            layout=layout,
        )
    rows_available = BREADBOARD_ROWS[: int(layout["rows"])]
    columns = int(layout["columns"])
    target_rows = [str(entry["row"]) for entry in entries]
    if all(row in "ABCDE" for row in target_rows):
        display_rows = [row for row in "ABCDE" if row in rows_available]
    elif all(row in "FGHIJ" for row in target_rows):
        display_rows = [row for row in "FGHIJ" if row in rows_available]
    else:
        display_rows = [
            row for row in rows_available if min(target_rows) <= row <= max(target_rows)
        ]
    if not display_rows:
        display_rows = list(rows_available[: min(5, len(rows_available))])
    display_rows = display_rows[:5]
    target_cols = [int(entry["column"]) for entry in entries]
    min_col = max(1, min(target_cols) - 2)
    max_col = min(columns, max(target_cols) + 2)
    while max_col - min_col < 6 and (min_col > 1 or max_col < columns):
        if min_col > 1:
            min_col -= 1
        if max_col - min_col < 6 and max_col < columns:
            max_col += 1
    cols = list(range(min_col, max_col + 1))
    step_x = min(48.0, 560.0 / max(1, len(cols) - 1))
    start_x = 380.0 - ((len(cols) - 1) * step_x) / 2.0
    x_of = lambda col: start_x + (col - min_col) * step_x  # noqa: E731
    y_of = {row: 126.0 + index * 44.0 for index, row in enumerate(display_rows)}
    board_left = max(50.0, start_x - 42.0)
    board_right = min(710.0, x_of(max_col) + 42.0)

    kind = str(dove.get("type") or "")
    props = component_properties(component or {})
    color_hex = widget_color_hex(props.get("color"))
    color_label = widget_color_label(props.get("color"))
    ohms = props.get("resistanceOhm", 220)
    value = format_resistance(ohms)
    if kind == "pushbutton":
        badge = "NUOVO · Pulsante a pressione"
    elif kind == "led":
        badge = f"NUOVO · LED {color_label}"
    elif kind == "resistor":
        badge = f"NUOVO · Resistore {value}"
    elif kind == "power":
        badge = f"NUOVO · Alimentazione {format_voltage(props.get('voltage', 3.3))} V"
    else:
        badge = f"NUOVO · {dove.get('title', 'Componente')}"

    grid: list[str] = []
    unique_cols = sorted(set(target_cols))
    for col in unique_cols:
        x = x_of(col)
        grid.append(
            f'<rect x="{x - 16:.1f}" y="{y_of[display_rows[0]] - 20:.1f}" width="32" '
            f'height="{y_of[display_rows[-1]] - y_of[display_rows[0]] + 40:.1f}" rx="12" '
            'fill="rgba(240,162,2,.13)" stroke="rgba(240,162,2,.65)" stroke-width="1.4" stroke-dasharray="5 4"/>'
        )
    for col in cols:
        x = x_of(col)
        grid.append(
            f'<text x="{x:.1f}" y="49" text-anchor="middle" font-size="16" font-weight="800" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" fill="#334f66">{col}</text>'
        )
        for row in display_rows:
            y = y_of[row]
            grid.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="#5d6b78" opacity=".72"/>')
            grid.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.2" fill="#263544" opacity=".65"/>')
    for row in display_rows:
        grid.append(
            f'<text x="{board_left - 22:.1f}" y="{y_of[row] + 5:.1f}" text-anchor="middle" font-size="16" '
            f'font-weight="800" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" fill="#8a5a06">{row}</text>'
        )

    hole_pts = []
    for entry in entries:
        hole_pts.append(
            {
                "x": x_of(int(entry["column"])),
                "y": y_of[str(entry["row"])],
                "entry": entry,
            }
        )
    points = [(item["x"], item["y"]) for item in hole_pts]
    if kind == "pushbutton":
        part = _svg_button_seated(points, scale=1.0)
        extra_label = ""
    elif kind == "led":
        part = _svg_led_seated(points, color_hex, scale=1.0)
        extra_label = ""
    elif kind == "resistor":
        part = _svg_resistor_seated(points, ohms, scale=1.0, new_glow=True)
        extra_label = ""
    else:
        left = min(points)
        right = max(points)
        part = (
            f'<rect x="{left[0] - 22:.1f}" y="{min(left[1], right[1]) - 58:.1f}" '
            f'width="{max(54.0, right[0] - left[0] + 44):.1f}" height="32" rx="8" fill="#dbeafe" '
            'stroke="#0f172a" stroke-width="2"/>'
        )
        extra_label = ""

    targets = []
    for item in hole_pts:
        hx, hy = item["x"], item["y"]
        entry = item["entry"]
        sign = ""
        if kind == "led":
            sign = " +" if entry["port"] == "a" else " −"
        targets.append(
            f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="13" fill="#fff4dc" stroke="#f0a202" stroke-width="3"/>'
        )
        targets.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="4.8" fill="#f0a202"/>')

    pills: list[tuple[float, float, float, float]] = []
    pills_markup = []
    for i, item in enumerate(hole_pts):
        entry = item["entry"]
        hx, hy = item["x"], item["y"]
        sign = " +" if kind == "led" and entry["port"] == "a" else " −" if kind == "led" else ""
        pill_text = f"{entry['hole']}{sign}"
        pill_w = 78.0 if sign else 62.0
        px = min(max(8.0, hx - pill_w / 2.0), 752.0 - pill_w)
        py = hy + 20.0
        for prev in pills:
            if not (px + pill_w + 3 < prev[0] or px > prev[0] + prev[2] + 3):
                py = max(py, prev[1] + 27.0)
        pills.append((px, py, pill_w, 24.0))
        py = min(py, 334.0)
        pills_markup.append(
            f'<line x1="{hx:.1f}" y1="{hy + 13:.1f}" x2="{hx:.1f}" y2="{py:.1f}" stroke="#c58a12" stroke-width="1.6"/>'
            f'<rect x="{px:.1f}" y="{py:.1f}" width="{pill_w:.1f}" height="24" rx="7" fill="#fffaf0" stroke="#e0bd5b" stroke-width="1.5"/>'
            f'<circle cx="{px + 13:.1f}" cy="{py + 12:.1f}" r="8.5" fill="#f0a202"/>'
            f'<text x="{px + 13:.1f}" y="{py + 16:.1f}" text-anchor="middle" font-size="11" font-weight="900" fill="#3c2500" font-family="system-ui, sans-serif">{i + 1}</text>'
            f'<text x="{px + 27:.1f}" y="{py + 16:.1f}" font-size="12.5" font-weight="800" fill="#3c2500" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{_esc(pill_text)}</text>'
        )

    holes_aria = ", ".join(
        f"{entry['role']} nel foro {entry['hole']} (riga {entry['row']}, colonna {entry['column']})"
        for entry in entries
    )
    aria = f"{dove.get('title', 'Dove va il componente')}: {holes_aria}"
    side_note = (
        "parte alta (righe A–E)" if display_rows[0] in "ABCDE" else "parte bassa (righe F–J)"
    )
    return (
        f'<svg viewBox="0 0 760 360" role="img" aria-label="{_esc(aria)}" class="scene placement-scene">'
        '<rect x="0" y="0" width="760" height="360" rx="16" fill="#f7fafd"/>'
        '<rect x="18" y="14" width="330" height="27" rx="13.5" fill="#fff4dc" stroke="#efd48c" stroke-width="1.3"/>'
        f'<text x="30" y="32" font-size="12" font-weight="800" fill="#7a4b00" font-family="system-ui, sans-serif">{_esc(badge)}</text>'
        '<rect x="608" y="14" width="134" height="27" rx="13.5" fill="#ffffff" stroke="#c7dcf2" stroke-width="1.3"/>'
        '<text x="675" y="32" text-anchor="middle" font-size="10.5" font-weight="700" fill="#36536e" font-family="system-ui, sans-serif">Vista ingrandita</text>'
        f'<rect x="{board_left:.1f}" y="62" width="{board_right - board_left:.1f}" height="268" rx="12" fill="#f4f0e4" stroke="#c9c1aa" stroke-width="2"/>'
        f'<line x1="{board_left + 12:.1f}" y1="78" x2="{board_right - 12:.1f}" y2="78" stroke="#d9d2bf" stroke-width="1.2"/>'
        f"{''.join(grid)}{part}{extra_label}{''.join(targets)}{''.join(pills_markup)}"
        '<rect x="18" y="336" width="724" height="18" rx="7" fill="#eef4fa"/>'
        f'<text x="30" y="349" font-size="10.5" font-weight="600" fill="#5b7085" font-family="system-ui, sans-serif">'
        f"Breadboard {layout['columns']} × {layout['rows']} · ingrandimento colonne {min_col}–{max_col}, {side_note} · giallo = dove infilare</text>"
        "</svg>"
    )


def render_scene_svg(
    components: list[dict[str, Any]],
    wires: list[dict[str, Any]],
    *,
    visible_ids: list[str] | None = None,
    new_ids: list[str] | None = None,
    visible_wires: list[str] | None = None,
    new_wires: list[str] | None = None,
    aria_label: str = "Disegno del circuito",
    layout: dict[str, Any] | None = None,
    target_holes: list[str] | None = None,
    hero: bool = False,
) -> str:
    by_id = {str(c.get("id")): c for c in components if isinstance(c, dict) and c.get("id")}
    if layout is None:
        layout = build_circuit_layout(components, wires)
    visible = set(visible_ids) if visible_ids is not None else set(by_id)
    new = set(new_ids or [])
    visible_w = (
        set(visible_wires) if visible_wires is not None else {str(w.get("id")) for w in wires}
    )
    new_w = set(new_wires or [])
    hole_positions = _scene_hole_positions(layout)
    parts: list[str] = [
        f'<svg viewBox="0 0 1200 760" role="img" aria-label="{_esc(aria_label)}" class="scene">',
        '<rect x="0" y="0" width="1200" height="760" rx="28" fill="#eef5ff"/>',
        '<rect x="22" y="22" width="1156" height="700" rx="22" fill="#f8fbff" stroke="#dbe7f3" stroke-width="2"/>',
    ]

    board = layout.get("board")
    board_pins: dict[str, tuple[float, float]] = {}
    if isinstance(board, dict) and str(board.get("id")) in visible:
        used_pins = _overview_board_pins(by_id, wires, visible_w)
        bx, by, bw, bh = 52.0, 74.0, 208.0, 548.0
        is_new = str(board["id"]) in new
        if is_new:
            parts.append(
                f'<rect x="{bx - 10}" y="{by - 10}" width="{bw + 20}" height="{bh + 20}" rx="20" '
                'fill="rgba(245,158,11,.18)" stroke="#f59e0b" stroke-width="5" stroke-dasharray="12 7"/>'
            )
        parts.append(
            f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="16" fill="#14345a" stroke="#0a2442" stroke-width="2.5"/>'
            '<rect x="98" y="94" width="116" height="36" rx="6" fill="#c7d5e4"/>'
            '<rect x="126" y="104" width="60" height="17" rx="3" fill="#637a90"/>'
            f'<text x="{bx + bw / 2}" y="{by + 86}" text-anchor="middle" font-size="19" font-weight="800" fill="#dbeafe" font-family="system-ui, sans-serif">{_esc(hardware_label(str(board.get("hardware") or "")))}</text>'
        )
        parts.append(
            f'<rect x="{bx + 72}" y="{by + bh - 66}" width="64" height="24" rx="5" fill="#0a2442" stroke="#385577"/>'
            f'<text x="{bx + 104}" y="{by + bh - 50}" text-anchor="middle" font-size="10" font-weight="700" fill="#cfe0f1" font-family="system-ui, sans-serif">USB</text>'
        )
        count = max(1, len(used_pins))
        spacing = min(62.0, 380.0 / max(1, count - 1)) if count > 1 else 0.0
        start_y = by + 144.0 - ((count - 1) * spacing) / 2.0 + 60.0
        for index, pin in enumerate(used_pins):
            py = start_y + index * spacing
            py = min(max(by + 120.0, py), by + bh - 76.0)
            ax = bx + bw
            board_pins[pin] = (ax, py)
            parts.append(
                f'<circle cx="{ax}" cy="{py:.1f}" r="7" fill="#f1b64c" stroke="#7c4a03" stroke-width="1.6"/>'
                f'<line x1="{ax - 16}" y1="{py:.1f}" x2="{ax}" y2="{py:.1f}" stroke="#f1b64c" stroke-width="2"/>'
                f'<text x="{ax - 22}" y="{py + 5:.1f}" text-anchor="end" font-size="13" font-weight="800" fill="#e4eef8" '
                f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{_esc(pin)}</text>'
            )

    breadboard = layout.get("breadboard")
    if isinstance(breadboard, dict) and str(breadboard["id"]) in visible:
        is_new = str(breadboard["id"]) in new
        bb = layout
        x0, y0, width, height = 296.0, 300.0, 856.0, 274.0
        if is_new:
            parts.append(
                f'<rect x="{x0 - 8}" y="{y0 - 8}" width="{width + 16}" height="{height + 16}" rx="20" '
                'fill="rgba(245,158,11,.18)" stroke="#f59e0b" stroke-width="5" stroke-dasharray="12 7"/>'
            )
        parts.append(
            f'<rect x="{x0}" y="{y0}" width="{width}" height="{height}" rx="14" fill="#f2eee1" stroke="#c9c1aa" stroke-width="2"/>'
            f'<line x1="{x0 + 18}" y1="{y0 + 58}" x2="{x0 + width - 18}" y2="{y0 + 58}" stroke="#d9d2bf" stroke-width="1.4"/>'
            f'<line x1="{x0 + 18}" y1="{y0 + 208}" x2="{x0 + width - 18}" y2="{y0 + 208}" stroke="#d9d2bf" stroke-width="1.4"/>'
            f'<rect x="{x0 + 20}" y="{y0 + 130}" width="{width - 40}" height="16" rx="6" fill="#e3ddd0"/>'
            f'<text x="{x0 + 34}" y="{y0 + 27}" font-size="12" font-weight="800" fill="#b91c1c" font-family="system-ui, sans-serif">+ binario alto</text>'
            f'<text x="{x0 + 34}" y="{y0 + 45}" font-size="12" font-weight="800" fill="#334155" font-family="system-ui, sans-serif">− binario alto</text>'
            f'<text x="{x0 + 34}" y="{y0 + 232}" font-size="12" font-weight="800" fill="#b91c1c" font-family="system-ui, sans-serif">+ binario basso</text>'
            f'<text x="{x0 + 34}" y="{y0 + 250}" font-size="12" font-weight="800" fill="#334155" font-family="system-ui, sans-serif">− binario basso</text>'
        )
        cols = int(bb["columns"])
        rows = int(bb["rows"])
        for col in range(1, cols + 1):
            hx, _ = hole_positions.get(f"A{col}", (x0 + 26, y0))
            if col == 1 or col % 5 == 0 or col == cols:
                parts.append(
                    f'<text x="{hx:.1f}" y="{y0 + 49}" text-anchor="middle" font-size="11" font-weight="800" '
                    f'fill="#52606d" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{col}</text>'
                )
            for row in BREADBOARD_ROWS[:rows]:
                hy = hole_positions.get(f"{row}{col}", (hx, y0))[1]
                parts.append(
                    f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="2.7" fill="#8c98a6" opacity=".7"/>'
                )
            for _prefix, ry in (
                ("T+", y0 + 20),
                ("T-", y0 + 36),
                ("B+", y0 + 224),
                ("B-", y0 + 240),
            ):
                if col <= 25:
                    rx = x0 + 26.0 + ((col - 1) / 24.0) * (width - 54.0)
                    parts.append(
                        f'<circle cx="{rx:.1f}" cy="{ry}" r="2.4" fill="#bfa56f" opacity=".8"/>'
                    )
        for row in BREADBOARD_ROWS[:rows]:
            hy = hole_positions.get(f"{row}1", (x0, y0 + 90))[1]
            parts.append(
                f'<text x="{x0 + 13}" y="{hy + 4:.1f}" text-anchor="middle" font-size="11" font-weight="800" '
                f'fill="#7c6f57" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{row}</text>'
            )
        parts.append(
            f'<text x="{x0 + width / 2}" y="{y0 + 139}" text-anchor="middle" font-size="10" font-weight="700" fill="#8a7e68" font-family="system-ui, sans-serif">gola centrale</text>'
        )

    placed_labels: list[tuple[float, float, float]] = []
    for cid, component in sorted(by_id.items()):
        if cid not in visible:
            continue
        kind = str(component.get("kind"))
        if kind in ("board", "breadboard"):
            continue
        is_new = cid in new
        seat = layout["full_seats"].get(cid) or {}
        points = [
            hole_positions[str(seat[port]["id"])]
            for port in seat
            if str(seat[port]["id"]) in hole_positions
        ]
        if len(points) >= 2 and kind in ("resistor", "led", "pushbutton"):
            props = component_properties(component)
            if kind == "resistor":
                body = _svg_resistor_seated(
                    points, props.get("resistanceOhm", 220), scale=0.55, new_glow=is_new
                )
                min_y = max(74.0, min(p[1] for p in points) - 54.0 * 0.55)
            elif kind == "led":
                body = _svg_led_seated(points, widget_color_hex(props.get("color")), scale=0.55)
                min_y = max(90.0, min(p[1] for p in points) - 28.0 * 0.55) - 20
            else:
                body = _svg_button_seated(points, scale=0.55)
                min_y = max(74.0, min(p[1] for p in points) - 58.0 * 0.55)
            parts.append(body)
            if not hero:
                label = (
                    format_resistance(props.get("resistanceOhm", 220))
                    if kind == "resistor"
                    else f"LED {widget_color_label(props.get('color'))}"
                    if kind == "led"
                    else "Pulsante"
                )
                cx = sum(p[0] for p in points) / len(points)
                label_y = min_y - 8
                width_est = max(42.0, len(label) * 7.5)
                for lx, ly, lw in placed_labels:
                    if abs(lx - cx) < (lw + width_est) / 2 and abs(ly - label_y) < 18:
                        label_y -= 20
                placed_labels.append((cx, label_y, width_est))
                parts.append(
                    f'<text x="{cx:.1f}" y="{label_y:.1f}" text-anchor="middle" font-size="14" font-weight="800" '
                    f'fill="#102a43" font-family="system-ui, sans-serif">{_esc(label)}</text>'
                )
        elif kind != "power":
            raw_x = float(component.get("x", 0))
            raw_y = float(component.get("y", 0))
            px = 320.0 + (raw_x % 700.0) * 0.9
            py = 110.0 + (raw_y % 150.0)
            parts.append(
                f'<rect x="{px:.1f}" y="{py:.1f}" width="70" height="42" rx="10" fill="#fff7ed" '
                f'stroke="#f59e0b" stroke-width="3"/>'
                f'<text x="{px + 35:.1f}" y="{py + 62:.1f}" text-anchor="middle" font-size="14" font-weight="800" '
                f'fill="#102a43" font-family="system-ui, sans-serif">{_esc(component_label(component))}</text>'
            )

    # Wires are drawn above parts; endpoints use the real board pins or breadboard holes.
    for wire in wires:
        if not isinstance(wire, dict):
            continue
        wid = str(wire.get("id"))
        if wid not in visible_w:
            continue
        anchors = []
        for side in ("from", "to"):
            endpoint = wire.get(side) or {}
            cid = str(endpoint.get("componentId") or "")
            port = str(endpoint.get("portId") or "")
            comp = by_id.get(cid)
            anchor = (600.0, 200.0)
            if comp and comp.get("kind") == "board":
                anchor = board_pins.get(port.upper(), (260.0, 360.0))
            elif comp and comp.get("kind") == "breadboard":
                meta = parse_hole(port)
                hole_id = meta["id"] if meta else port.upper()
                anchor = hole_positions.get(hole_id, (600.0, 360.0))
            else:
                seat = layout["full_seats"].get(cid) or {}
                meta = seat.get(port)
                if meta and str(meta["id"]) in hole_positions:
                    anchor = hole_positions[str(meta["id"])]
            anchors.append(anchor)
        if len(anchors) < 2:
            continue
        (x1, y1), (x2, y2) = anchors
        color = wire_color_hex(wire.get("color"))
        is_new = wid in new_w
        mid_x = (x1 + x2) / 2.0
        sag = min(90.0, abs(x2 - x1) * 0.18 + 16.0)
        path = (
            f"M {x1:.1f} {y1:.1f} C {mid_x:.1f} {y1 - sag:.1f}, "
            f"{mid_x:.1f} {y2 + sag:.1f}, {x2:.1f} {y2:.1f}"
        )
        if is_new:
            parts.append(
                f'<path d="{path}" fill="none" stroke="#f59e0b" stroke-width="18" '
                'stroke-linecap="round" opacity="0.55"/>'
            )
        parts.append(
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{10 if is_new else 6}" '
            'stroke-linecap="round"/>'
        )
        parts.append(
            f'<circle cx="{x1:.1f}" cy="{y1:.1f}" r="{6 if is_new else 4}" fill="{color}"/>'
            f'<circle cx="{x2:.1f}" cy="{y2:.1f}" r="{6 if is_new else 4}" fill="{color}"/>'
        )

    for hole_id in target_holes or []:
        meta = parse_hole(hole_id)
        if meta and meta["id"] in hole_positions:
            hx, hy = hole_positions[meta["id"]]
            parts.append(
                f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="11" fill="#fff4dc" stroke="#f0a202" stroke-width="3"/>'
                f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="4" fill="#f0a202"/>'
            )

    parts.append(
        '<rect x="26" y="716" width="340" height="30" rx="10" fill="#ffffff" stroke="#c7dcf2"/>'
        '<text x="40" y="736" font-size="13" font-weight="700" fill="#526b82" font-family="system-ui, sans-serif">'
        "Piano di lavoro · giallo = nuovo di questo passo</text>"
        "</svg>"
    )
    return "".join(parts)


def render_breadboard_guide_svg() -> str:
    x0, y0, width = 58.0, 40.0, 784.0
    cols = 30
    step_x = (width - 50.0) / (cols - 1)
    parts = [
        '<svg viewBox="0 0 900 350" role="img" aria-label="Breadboard vista da vicino: colonne numerate, righe A-J, gola centrale e binari + e −">',
        '<rect x="0" y="0" width="900" height="350" rx="16" fill="#f7fafd"/>',
        f'<rect x="{x0}" y="{y0}" width="{width}" height="270" rx="14" fill="#f2eee1" stroke="#c9c1aa" stroke-width="2"/>',
        f'<line x1="{x0 + 16}" y1="{y0 + 62}" x2="{x0 + width - 16}" y2="{y0 + 62}" stroke="#d9d2bf" stroke-width="1.2"/>',
        f'<line x1="{x0 + 16}" y1="{y0 + 208}" x2="{x0 + width - 16}" y2="{y0 + 208}" stroke="#d9d2bf" stroke-width="1.2"/>',
        f'<rect x="{x0 + 18}" y="{y0 + 130}" width="{width - 36}" height="16" rx="7" fill="#e3ddd0"/>',
        f'<text x="{x0 + width / 2}" y="{y0 + 142}" text-anchor="middle" font-size="10" font-weight="700" fill="#8a7e68" font-family="system-ui, sans-serif">GOLA CENTRALE (separa le due rive)</text>',
        f'<rect x="{x0 + 12}" y="{y0 + 13}" width="{width - 24}" height="10" rx="5" fill="rgba(220,38,38,.18)" stroke="#dc2626" stroke-width="1.5"/>',
        f'<rect x="{x0 + 12}" y="{y0 + 29}" width="{width - 24}" height="10" rx="5" fill="rgba(15,23,42,.12)" stroke="#334155" stroke-width="1.5"/>',
        f'<rect x="{x0 + 12}" y="{y0 + 224}" width="{width - 24}" height="10" rx="5" fill="rgba(220,38,38,.18)" stroke="#dc2626" stroke-width="1.5"/>',
        f'<rect x="{x0 + 12}" y="{y0 + 240}" width="{width - 24}" height="10" rx="5" fill="rgba(15,23,42,.12)" stroke="#334155" stroke-width="1.5"/>',
        f'<text x="18" y="{y0 + 21}" font-size="11" font-weight="800" fill="#b91c1c" font-family="system-ui, sans-serif">+</text>',
        f'<text x="18" y="{y0 + 37}" font-size="11" font-weight="800" fill="#334155" font-family="system-ui, sans-serif">−</text>',
        f'<text x="18" y="{y0 + 232}" font-size="11" font-weight="800" fill="#b91c1c" font-family="system-ui, sans-serif">+</text>',
        f'<text x="18" y="{y0 + 248}" font-size="11" font-weight="800" fill="#334155" font-family="system-ui, sans-serif">−</text>',
    ]
    row_top = {row: y0 + 78 + index * 22 for index, row in enumerate("ABCDE")}
    row_bottom = {row: y0 + 178 + index * 22 for index, row in enumerate("FGHIJ")}
    highlight_start = None
    for col in range(1, cols + 1):
        hx = x0 + 26.0 + (col - 1) * step_x
        if col == 12:
            highlight_start = hx
        if col == 1 or col % 5 == 0 or col == cols:
            parts.append(
                f'<text x="{hx:.1f}" y="{y0 + 53}" text-anchor="middle" font-size="11" font-weight="800" '
                f'fill="#334f66" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{col}</text>'
            )
        for row in "ABCDEFGHIJ":
            hy = row_top[row] if row in row_top else row_bottom[row]
            parts.append(
                f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="2.8" fill="#7c8794" opacity=".78"/>'
            )
    for row in "ABCDEFGHIJ":
        hy = row_top[row] if row in row_top else row_bottom[row]
        parts.append(
            f'<text x="{x0 - 18}" y="{hy + 4:.1f}" text-anchor="middle" font-size="11" font-weight="800" '
            f'fill="#7c6f57" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{row}</text>'
        )
    if highlight_start is not None:
        parts.append(
            f'<rect x="{highlight_start - 8:.1f}" y="{row_top["A"] - 11:.1f}" width="16" '
            f'height="{row_top["E"] - row_top["A"] + 22:.1f}" rx="7" fill="rgba(11,92,173,.15)" '
            'stroke="#0b5cad" stroke-width="1.8" stroke-dasharray="4 3"/>'
        )
    parts.append(
        f'<text x="{x0 + width / 2}" y="334" text-anchor="middle" font-size="11" font-weight="600" fill="#52606d" font-family="system-ui, sans-serif">'
        "Numeri in alto = colonne · lettere a sinistra = righe · nella stessa colonna i 5 fori sono collegati in verticale</text>"
        "</svg>"
    )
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
    layout = build_circuit_layout(components, wires)
    hero_svg = render_scene_svg(
        components,
        wires,
        aria_label=f"Circuito finito del progetto {title}",
        layout=layout,
        hero=True,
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
        phase_label = PHASE_LABELS.get(str(step["phase"]), str(step["phase"]))
        dove = step.get("dove")
        if isinstance(dove, dict) and dove.get("holes"):
            component = next(
                (c for c in components if str(c.get("id")) == str(dove.get("component_id"))),
                None,
            )
            placement_svg = render_placement_svg(dove, component, layout)
            hole_pills = "".join(
                (
                    f'<span class="hole-pill"><span class="leg-num">{index + 1}</span>'
                    f"{esc(entry['hole'])}"
                    f"<small>{esc(entry['role'])} · riga {esc(entry['row'])}, colonna {esc(entry['column'])}</small></span>"
                )
                for index, entry in enumerate(dove["holes"])
            )
            placement_card = f"""<div class="placement-card">
  <div class="placement-head"><span class="placement-title">{esc(dove["title"])}</span><span class="legend-chip"><i class="legend-dot"></i> Giallo = dove infilare</span></div>
  <div class="placement-holes">{hole_pills}</div>
  <p class="placement-note">{esc(dove["note"])}</p>
</div>"""
            scene_block = f"""<figure class="scene-panel focus-zoom">{placement_svg}
  <figcaption><b>Guarda solo questa zona:</b> le lettere sono le righe, i numeri in alto sono le colonne. Il resto della breadboard resta uguale.</figcaption>
</figure>"""
        else:
            placement_card = ""
            scene = render_scene_svg(
                components,
                wires,
                visible_ids=visual.get("visible", []),
                new_ids=visual.get("new", []),
                visible_wires=visual.get("visibleWires", []),
                new_wires=visual.get("newWires", []),
                aria_label=f"Passo {step['n']}: {step['title']}",
                layout=layout,
                target_holes=visual.get("targetHoles", []),
            )
            scene_block = (
                f'<figure class="scene-panel">{scene}'
                "<figcaption>I pezzi gialli sono quelli nuovi di questo passo.</figcaption></figure>"
            )
        dots = "".join(
            f'<span class="dot{" is-done" if i + 1 < step["n"] else " is-current" if i + 1 == step["n"] else ""}"></span>'
            for i in range(len(steps))
        )
        runner_right = "Controllo finale" if step["phase"] == "inspection" else "Montaggio"
        step_pages.append(
            f"""<article class="page step-page" aria-labelledby="step-title-{step["n"]}">
  <header class="page-runner"><span>Passo {step["n"]} di {len(steps)}</span><span>{esc(runner_right)}</span></header>
  <div class="step-head">
    <div class="step-number" aria-hidden="true">{step["n"]}</div>
    <div class="step-titles">
      <p class="kicker">{esc(phase_label)}</p>
      <h2 id="step-title-{step["n"]}">{esc(step["title"])}</h2>
      <p class="sub">{esc(step["sub"])}</p>
    </div>
  </div>
  <div class="parts-ribbon"><p>Pezzi per questo passo</p><div class="part-chips">{parts}</div></div>
  {placement_card}
  {scene_block}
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

    guide_svg = render_breadboard_guide_svg()
    breadboard_guide = f"""<article class="page guide-page" aria-labelledby="guide-title">
  <header class="page-runner"><span>Guida alla breadboard</span><span>Prima di iniziare</span></header>
  <p class="kicker">Capire la basetta</p>
  <h2 id="guide-title">La breadboard è una piccola città di fori</h2>
  <div class="breadboard-diagram">
    {guide_svg}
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
.placement-card{border:2px solid #efd48c;background:#fffaf0;border-radius:14px;padding:10px 12px;display:grid;gap:8px;margin:8px 0 10px;break-inside:avoid}
.placement-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.placement-title{font-size:12px;text-transform:uppercase;letter-spacing:.07em;font-weight:800;color:#7a4b00}
.placement-holes{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.hole-pill{display:inline-flex;align-items:center;gap:6px;background:#fff;border:1.5px solid #e0bd5b;border-radius:10px;padding:5px 10px 5px 6px;font-size:16px;font-weight:800;color:#102a43;white-space:nowrap;flex-wrap:wrap}
.hole-pill .leg-num{width:23px;height:23px;border-radius:50%;background:#f59e0b;color:#3c2500;display:inline-grid;place-items:center;font-size:12px;font-weight:900}
.hole-pill small{font-size:10.5px;font-weight:700;color:var(--muted);margin-left:2px}
.placement-note{margin:0;font-size:12.5px;line-height:1.45;color:#5c4313}
.legend-chip{display:inline-flex;align-items:center;gap:6px;font-size:11px;font-weight:700;border:1px solid var(--line);border-radius:999px;padding:4px 9px;background:#fff;color:#36536e}
.legend-dot{width:10px;height:10px;border-radius:50%;border:2px solid var(--amber);display:inline-block}
.focus-zoom{padding:6px 8px}
.focus-zoom figcaption{text-align:left;padding:2px 5px 2px;font-size:11.5px;font-weight:600}
.focus-zoom figcaption b{color:#102a43}
.scene-panel{break-inside:avoid}
.rule-cards{grid-template-columns:repeat(3,1fr);gap:10px}
.rule-cards li{padding:12px 13px;background:#fff}
.rule-cards strong{color:var(--blue);font-size:15px}
.breadboard-diagram{background:#f7fafd;border:1px solid #bfdbfe;border-radius:16px;padding:8px}
@media (max-width:640px){body{font-size:15px}.toolbar{padding:8px 12px;gap:8px;flex-wrap:nowrap}.toolbar-title{font-size:13px}.toolbar-note{display:none}.toolbar a{min-height:44px;padding:0 10px;font-size:12px}.book{padding:0 8px 24px;margin:12px auto}.page{width:100%;min-height:0;padding:18px 14px;border-radius:12px;margin-bottom:14px}.kit-grid{grid-template-columns:1fr}.rule-cards{grid-template-columns:1fr}.placement-holes{align-items:flex-start}.hole-pill{white-space:normal;font-size:15px}h1{font-size:30px}h2{font-size:23px}.step-number{width:48px;height:48px;font-size:25px}.instruction{font-size:18px}.scene-panel{padding:4px}.page-footer{font-size:10px}}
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
