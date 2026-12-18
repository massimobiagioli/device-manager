# ruff: noqa: E501
"""Dependency-free A4 PDF renderer for the circuit Playbook.

Uses the standard PDF built-in Type1 fonts (Helvetica / Helvetica-Bold) and
vector drawing operators so the PDF is generated from the same structured
manifest as the standalone HTML, with no system browser/PDF package needed.
"""

from __future__ import annotations

import hashlib
from typing import Any

PAGE_W = 595.28
PAGE_H = 841.89
MARGIN = 42.0
CONTENT_W = PAGE_W - 2 * MARGIN
NAVY = (0.06, 0.09, 0.16)
BLUE = (0.11, 0.31, 0.85)
SKY = (0.93, 0.96, 1.0)
AMBER = (0.96, 0.62, 0.04)
AMBER_SOFT = (0.99, 0.95, 0.78)
MUTED = (0.28, 0.33, 0.41)
LINE = (0.8, 0.84, 0.89)
WHITE = (1.0, 1.0, 1.0)
GREEN = (0.09, 0.64, 0.29)

_SYMBOL_REPLACEMENTS = {
    "Ω": "ohm",
    "×": "x",
    "→": "->",
    "↔": "<->",
    "−": "-",
    "–": "-",
    "—": "-",
    "“": '"',
    "”": '"',
    "’": "'",
    "‘": "'",
    "·": "*",
    "≈": "~",
    "✓": "v",
    "°": "deg",
}


def _pdf_text(value: Any) -> bytes:
    text = str(value)
    for source, target in _SYMBOL_REPLACEMENTS.items():
        text = text.replace(source, target)
    raw = text.encode("cp1252", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _wrap(text: str, size: float, *, bold: bool = False, max_width: float = CONTENT_W) -> list[str]:
    factor = 0.56 if bold else 0.51
    max_chars = max(8, int(max_width / (size * factor)))
    lines: list[str] = []
    for paragraph in str(text).splitlines() or [""]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    lines.append(current)
                while len(word) > max_chars:
                    lines.append(word[:max_chars])
                    word = word[max_chars:]
                current = word
        if current:
            lines.append(current)
    return lines or [""]


class Page:
    def __init__(
        self, number: int, title: str, runner_left: str = "Playbook", runner_right: str = ""
    ):
        self.number = number
        self.title = title
        self.runner_left = runner_left
        self.runner_right = runner_right
        self.ops: list[str] = []

    def _color(self, color: tuple[float, float, float], stroke: bool = False) -> str:
        op = "RG" if stroke else "rg"
        return f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} {op}"

    def rect(
        self,
        x: float,
        top: float,
        width: float,
        height: float,
        *,
        fill: tuple[float, float, float] | None = None,
        stroke: tuple[float, float, float] | None = None,
        line_width: float = 1.0,
        radius: float = 0.0,
    ) -> None:
        y = PAGE_H - top - height
        parts = ["q"]
        if fill is not None:
            parts.append(self._color(fill))
        if stroke is not None:
            parts.append(self._color(stroke, True))
            parts.append(f"{line_width:.2f} w")
        if radius > 0:
            r = min(radius, width / 2, height / 2)
            k = 0.5522847498
            x0, x1, y0, y1 = x, x + width, y, y + height
            path = [
                f"{x0 + r:.2f} {y0:.2f} m",
                f"{x1 - r:.2f} {y0:.2f} l",
                f"{x1 - r + r * k:.2f} {y0:.2f} {x1:.2f} {y0 + r - r * k:.2f} {x1:.2f} {y0 + r:.2f} c",
                f"{x1:.2f} {y1 - r:.2f} l",
                f"{x1:.2f} {y1 - r + r * k:.2f} {x1 - r + r * k:.2f} {y1:.2f} {x1 - r:.2f} {y1:.2f} c",
                f"{x0 + r:.2f} {y1:.2f} l",
                f"{x0 + r - r * k:.2f} {y1:.2f} {x0:.2f} {y1 - r + r * k:.2f} {x0:.2f} {y1 - r:.2f} c",
                f"{x0:.2f} {y0 + r:.2f} l",
                f"{x0:.2f} {y0 + r - r * k:.2f} {x0 + r - r * k:.2f} {y0:.2f} {x0 + r:.2f} {y0:.2f} c",
            ]
            parts.extend(path)
            parts.append(
                "B" if fill is not None and stroke is not None else "f" if fill is not None else "S"
            )
        else:
            parts.append(f"{x:.2f} {y:.2f} {width:.2f} {height:.2f} re")
            parts.append(
                "B" if fill is not None and stroke is not None else "f" if fill is not None else "S"
            )
        parts.append("Q")
        self.ops.append(" ".join(parts))

    def circle(
        self,
        cx: float,
        top: float,
        r: float,
        *,
        fill: tuple[float, float, float] | None = None,
        stroke: tuple[float, float, float] | None = None,
        line_width: float = 1.5,
    ) -> None:
        cy = PAGE_H - top
        k = 0.5522847498
        parts = ["q"]
        if fill is not None:
            parts.append(self._color(fill))
        if stroke is not None:
            parts.append(self._color(stroke, True))
            parts.append(f"{line_width:.2f} w")
        path = [
            f"{cx + r:.2f} {cy:.2f} m",
            f"{cx + r:.2f} {cy + r * k:.2f} {cx + r * k:.2f} {cy + r:.2f} {cx:.2f} {cy + r:.2f} c",
            f"{cx - r * k:.2f} {cy + r:.2f} {cx - r:.2f} {cy + r * k:.2f} {cx - r:.2f} {cy:.2f} c",
            f"{cx - r:.2f} {cy - r * k:.2f} {cx - r * k:.2f} {cy - r:.2f} {cx:.2f} {cy - r:.2f} c",
            f"{cx + r * k:.2f} {cy - r:.2f} {cx + r:.2f} {cy - r * k:.2f} {cx + r:.2f} {cy:.2f} c",
        ]
        parts.extend(path)
        parts.append(
            "B" if fill is not None and stroke is not None else "f" if fill is not None else "S"
        )
        parts.append("Q")
        self.ops.append(" ".join(parts))

    def line(
        self,
        x1: float,
        top1: float,
        x2: float,
        top2: float,
        *,
        color: tuple[float, float, float] = NAVY,
        width: float = 1.0,
        dash: str | None = None,
    ) -> None:
        parts = [
            "q",
            self._color(color, True),
            f"{width:.2f} w",
        ]
        if dash:
            parts.append(f"[{dash}] 0 d")
        parts.append(f"{x1:.2f} {PAGE_H - top1:.2f} m {x2:.2f} {PAGE_H - top2:.2f} l S Q")
        self.ops.append(" ".join(parts))

    def text(
        self,
        x: float,
        top: float,
        value: Any,
        *,
        size: float = 11.0,
        bold: bool = False,
        color: tuple[float, float, float] = NAVY,
    ) -> None:
        font = "/F2" if bold else "/F1"
        self.ops.append(
            f"BT {self._color(color)} {font} {size:.2f} Tf 1 0 0 1 {x:.2f} {PAGE_H - top:.2f} Tm "
            f"({_pdf_text(value).decode('latin-1')}) Tj ET"
        )

    def wrapped(
        self,
        x: float,
        top: float,
        value: Any,
        *,
        size: float = 11.0,
        bold: bool = False,
        color: tuple[float, float, float] = NAVY,
        max_width: float = CONTENT_W,
        line_height: float | None = None,
        max_lines: int | None = None,
    ) -> float:
        spacing = line_height or size * 1.35
        lines = _wrap(str(value), size, bold=bold, max_width=max_width)
        if max_lines is not None:
            lines = lines[:max_lines]
        cursor = top
        for line in lines:
            if line:
                self.text(x, cursor, line, size=size, bold=bold, color=color)
            cursor += spacing
        return cursor

    def finish(self, project_title: str, hardware: str, firmware: str) -> None:
        self.line(MARGIN, 800, PAGE_W - MARGIN, 800, color=LINE, width=0.8)
        self.text(
            MARGIN,
            818,
            f"{project_title} * {hardware} * firmware {firmware}",
            size=8.5,
            color=MUTED,
        )
        self.text(PAGE_W - MARGIN - 24, 818, str(self.number), size=8.5, color=MUTED)
        if self.runner_left:
            self.text(MARGIN, 40, self.runner_left, size=8.5, bold=True, color=MUTED)
            if self.runner_right:
                width_est = len(self.runner_right) * 4.8
                self.text(
                    PAGE_W - MARGIN - width_est,
                    40,
                    self.runner_right,
                    size=8.5,
                    bold=False,
                    color=MUTED,
                )
            self.line(MARGIN, 48, PAGE_W - MARGIN, 48, color=LINE, width=0.8)
        self.rect(MARGIN, 30, 3, 12, fill=BLUE)


class PdfBook:
    def __init__(self) -> None:
        self.pages: list[Page] = []

    def add_page(self, runner_left: str = "Playbook", runner_right: str = "") -> Page:
        page = Page(len(self.pages) + 1, "", runner_left, runner_right)
        self.pages.append(page)
        return page

    def build(self) -> bytes:
        objects: list[bytes] = []

        def add(obj: bytes) -> int:
            objects.append(obj)
            return len(objects)

        catalog_id = add(b"")
        pages_id = add(b"")
        font_regular = add(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
        )
        font_bold = add(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
        )
        page_ids: list[int] = []
        for page in self.pages:
            content = "\n".join(page.ops).encode("latin-1", errors="replace")
            content_id = add(
                b"<< /Length "
                + str(len(content)).encode()
                + b" >>\nstream\n"
                + content
                + b"\nendstream"
            )
            page_obj = (
                b"<< /Type /Page /Parent "
                + f"{pages_id} 0 R".encode()
                + f" /MediaBox [0 0 {PAGE_W:.2f} {PAGE_H:.2f}] ".encode()
                + f"/Resources << /Font << /F1 {font_regular} 0 R /F2 {font_bold} 0 R >> >> ".encode()
                + f"/Contents {content_id} 0 R >>".encode()
            )
            page_ids.append(add(page_obj))
        objects[pages_id - 1] = (
            f"<< /Type /Pages /Count {len(page_ids)} /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] >>".encode()
        )
        objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
        info_id = add(
            b"<< /Title (Playbook Device Manager) /Author (Device Manager) /Producer (Device Manager Playbook) >>"
        )
        output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for index, obj in enumerate(objects, start=1):
            offsets.append(len(output))
            output.extend(f"{index} 0 obj\n".encode())
            output.extend(obj)
            output.extend(b"\nendobj\n")
        xref = len(output)
        output.extend(f"xref\n0 {len(objects) + 1}\n".encode())
        output.extend(b"0000000000 65535 f \n")
        for offset in offsets[1:]:
            output.extend(f"{offset:010d} 00000 n \n".encode())
        output.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R /Info {info_id} 0 R >>\n"
                f"startxref\n{xref}\n%%EOF\n"
            ).encode()
        )
        return bytes(output)


def _draw_scene(
    page: Page,
    components: list[dict[str, Any]],
    wires: list[dict[str, Any]],
    *,
    top: float,
    height: float,
    visible_ids: list[str] | None = None,
    new_ids: list[str] | None = None,
    visible_wires: list[str] | None = None,
    new_wires: list[str] | None = None,
) -> None:
    x0 = MARGIN
    width = CONTENT_W
    page.rect(x0, top, width, height, fill=SKY, stroke=LINE, radius=10)
    by_id = {str(c.get("id")): c for c in components if isinstance(c, dict) and c.get("id")}
    visible = set(visible_ids) if visible_ids is not None else set(by_id)
    new = set(new_ids or [])
    visible_w = (
        set(visible_wires) if visible_wires is not None else {str(w.get("id")) for w in wires}
    )
    new_w = set(new_wires or [])
    coords: list[tuple[str, float, float, float, float]] = []
    for cid, comp in by_id.items():
        if cid not in visible:
            continue
        kind = str(comp.get("kind"))
        w = 66.0 if kind == "board" else 96.0 if kind == "breadboard" else 34.0
        h = 44.0 if kind == "board" else 30.0 if kind == "breadboard" else 26.0
        raw_x = float(comp.get("x", 0))
        raw_y = float(comp.get("y", 0))
        px = x0 + 14 + (raw_x / 1200.0) * (width - 150)
        py = top + 16 + (raw_y / 760.0) * (height - 70)
        px = max(x0 + 6, min(px, x0 + width - w - 110))
        py = max(top + 8, min(py, top + height - h - 26))
        coords.append((cid, px, py, w, h))
    pos = {cid: (px, py, w, h) for cid, px, py, w, h in coords}

    def point_for(component_id: str) -> tuple[float, float]:
        px, py, w, h = pos.get(component_id, (x0 + width / 2, top + height / 2, 1, 1))
        return px + w / 2, py + h / 2

    for wire in wires:
        if not isinstance(wire, dict):
            continue
        wid = str(wire.get("id"))
        if wid not in visible_w:
            continue
        endpoints = []
        for side in ("from", "to"):
            endpoint = wire.get(side) if isinstance(wire.get(side), dict) else {}
            endpoints.append(point_for(str(endpoint.get("componentId", ""))))
        (x1, y1), (x2, y2) = endpoints
        color_hex = str(wire.get("color", "#0b5cad")).lstrip("#")
        try:
            color = tuple(int(color_hex[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
        except ValueError, IndexError:
            color = BLUE
        if wid in new_w:
            page.line(x1, y1, x2, y2, color=AMBER, width=8)
        page.line(x1, y1, x2, y2, color=color, width=4 if wid in new_w else 2)

    for cid, component in by_id.items():
        if cid not in visible:
            continue
        px, py, w, h = pos[cid]
        kind = str(component.get("kind"))
        is_new = cid in new
        fill = AMBER_SOFT if is_new else WHITE
        stroke = AMBER if is_new else NAVY
        if kind == "board" and not is_new:
            fill = (0.11, 0.25, 0.55)
        if kind == "breadboard" and not is_new:
            fill = (0.97, 0.98, 0.99)
        page.rect(
            px, py, w, h, fill=fill, stroke=stroke, line_width=3.0 if is_new else 1.2, radius=4
        )
        label = str(component.get("label") or kind)
        if kind == "board":
            hw = str(component.get("hardware") or "scheda")
            label = f"Scheda {hw}"
        elif kind == "breadboard":
            label = "Breadboard"
        elif kind == "led":
            color = str((component.get("properties") or {}).get("color") or "red")
            label = f"LED {color}"
        elif kind == "resistor":
            ohms = (component.get("properties") or {}).get("resistanceOhm", 220)
            label = f"R {ohms}"
        page.text(px + 2, py + h + 10, label, size=7.5, bold=True)
        if is_new:
            page.text(px, py - 7, "NUOVO", size=7.5, bold=True, color=AMBER)


def render_playbook_pdf(
    manifest: dict[str, Any], circuit: dict[str, Any], *, playbook_id: str
) -> bytes:
    """Render the Playbook manifest and circuit into a readable A4 PDF."""
    components = [c for c in circuit.get("components", []) if isinstance(c, dict)]
    wires = [w for w in circuit.get("wires", []) if isinstance(w, dict)]
    title = str(manifest["project_name"])
    hardware = str(manifest.get("hardware_label") or manifest["hardware"])
    firmware = str(manifest["firmware_version"])
    kit_count = int(manifest["kit_count"])
    steps = manifest["steps"]
    book = PdfBook()

    # Cover
    page = book.add_page("Playbook del circuito", "Copertina")
    page.rect(MARGIN, 54, CONTENT_W, 86, fill=BLUE, radius=14)
    page.text(MARGIN + 18, 76, "Device Manager", size=12, bold=True, color=WHITE)
    page.text(MARGIN + 18, 100, "Playbook del circuito", size=26, bold=True, color=WHITE)
    page.text(MARGIN + 18, 124, "Libretto di montaggio passo passo", size=12, color=WHITE)
    y = page.wrapped(MARGIN, 170, title, size=30, bold=True, line_height=36, max_lines=3)
    y = page.wrapped(
        MARGIN, y + 4, "Costruiamo insieme un circuito passo dopo passo.", size=14, color=MUTED
    )
    chips = [
        f"Difficolta: {manifest['difficulty']}",
        str(manifest["estimated_time"]),
        str(manifest["age_text"]),
        f"Kit {kit_count} pezzi",
        f"{manifest['steps_count']} passi",
    ]
    chip_x = MARGIN
    for chip in chips:
        width = min(150, 12 + len(chip) * 5.6)
        page.rect(chip_x, y + 6, width, 24, fill=SKY, stroke=LINE, radius=12)
        page.text(chip_x + 8, y + 22, chip, size=8.5, bold=True)
        chip_x += width + 6
        if chip_x > PAGE_W - MARGIN - 110:
            chip_x = MARGIN
            y += 30
    scene_top = y + 44
    _draw_scene(page, components, wires, top=scene_top, height=270)
    page.text(
        MARGIN,
        scene_top + 288,
        f"Circuito finito: {hardware} - firmware {firmware}.",
        size=9,
        color=MUTED,
    )
    safety_top = scene_top + 306
    page.rect(
        MARGIN, safety_top, CONTENT_W, 128, fill=AMBER_SOFT, stroke=AMBER, line_width=2, radius=12
    )
    page.text(
        MARGIN + 14, safety_top + 22, "Prima di iniziare: 3 regole di sicurezza", size=14, bold=True
    )
    rules = [
        "1. Non serve il saldatore: i pezzi si infilano solo a mano.",
        "2. Tieni il cavo USB staccato mentre monti il circuito.",
        "3. La prima volta che accendi, chiama un adulto.",
    ]
    rule_y = safety_top + 44
    for rule in rules:
        rule_y = page.wrapped(MARGIN + 14, rule_y, rule, size=10.5, line_height=15)
    page.wrapped(
        MARGIN,
        safety_top + 143,
        "Solo bassa tensione e banco virtuale. Non collegare mai la breadboard alla corrente di casa (230 V).",
        size=8.5,
        color=MUTED,
    )
    page.finish(title, hardware, firmware)

    # Kit
    page = book.add_page("Distinta dei componenti", "Kit")
    page.text(MARGIN, 72, "Prepara i pezzi", size=10, bold=True, color=BLUE)
    page.text(MARGIN, 102, f"Kit del circuito: {kit_count} pezzi", size=23, bold=True)
    y = page.wrapped(
        MARGIN,
        118,
        "Spunta ogni pezzo quando l'hai trovato sul tavolo. Nel kit non contiamo il cavo USB e il computer.",
        size=10.5,
        color=MUTED,
    )
    if manifest.get("warnings"):
        y += 6
        page.rect(MARGIN, y, CONTENT_W, 32, fill=AMBER_SOFT, stroke=AMBER, radius=8)
        page.wrapped(
            MARGIN + 8, y + 15, " ".join(manifest["warnings"]), size=8.5, max_width=CONTENT_W - 16
        )
        y += 42
    for group in manifest["kit"]:
        y += 8
        page.text(MARGIN, y + 12, group["title"], size=11.5, bold=True, color=BLUE)
        y += 20
        for item in group["items"]:
            page.rect(MARGIN, y + 2, 11, 11, stroke=NAVY, line_width=1.0)
            page.text(
                MARGIN + 18, y + 11, f"{item['label']} x{item['quantity']}", size=10.5, bold=True
            )
            y = page.wrapped(
                MARGIN + 18,
                y + 25,
                item["detail"],
                size=9,
                color=MUTED,
                max_width=CONTENT_W - 24,
                line_height=12,
                max_lines=2,
            )
            y += 4
            if y > 710:
                break
    page.text(MARGIN, 744, f"Totale pezzi: {kit_count} - {len(wires)} fili", size=15, bold=True)
    page.text(
        MARGIN,
        765,
        "Serve anche a casa: cavo USB e computer con browser (non contati nel kit).",
        size=9,
        color=MUTED,
    )
    page.finish(title, hardware, firmware)

    # Breadboard guide
    page = book.add_page("Guida alla breadboard", "Prima di iniziare")
    page.text(MARGIN, 72, "Capire la basetta", size=10, bold=True, color=BLUE)
    page.text(MARGIN, 102, "La breadboard e una piccola citta di fori", size=22, bold=True)
    page.rect(MARGIN, 124, CONTENT_W, 190, fill=SKY, stroke=LINE, radius=12)
    page.line(MARGIN + 20, 166, PAGE_W - MARGIN - 20, 166, color=(0.86, 0.15, 0.15), width=4)
    page.line(MARGIN + 20, 188, PAGE_W - MARGIN - 20, 188, color=NAVY, width=4)
    page.line(MARGIN + 20, 252, PAGE_W - MARGIN - 20, 252, color=(0.86, 0.15, 0.15), width=4)
    page.line(MARGIN + 20, 274, PAGE_W - MARGIN - 20, 274, color=NAVY, width=4)
    page.line(MARGIN + 20, 220, PAGE_W - MARGIN - 20, 220, color=MUTED, width=9)
    page.text(MARGIN + 24, 156, "+ binario rosso", size=10, bold=True, color=(0.73, 0.11, 0.11))
    page.text(MARGIN + 24, 206, "- binario blu/nero", size=10, bold=True)
    page.text(
        MARGIN + 24,
        302,
        "Ogni colonna collega i fori in verticale. La gola separa le due rive.",
        size=9,
        color=MUTED,
    )
    rules = [
        (
            "1. I binari + e -",
            "Portano l'energia a tutti i pezzi. Il rosso e il +, il nero o il blu e il -.",
        ),
        (
            "2. Le colonne",
            "Ogni colonna e una piccola corriera: i fori della stessa colonna sono collegati.",
        ),
        ("3. La gola centrale", "E un fiume: la parte sopra e quella sotto non si toccano."),
    ]
    y = 336
    for heading, body in rules:
        page.rect(MARGIN, y, CONTENT_W, 56, fill=WHITE, stroke=LINE, radius=10)
        page.text(MARGIN + 12, y + 19, heading, size=11.5, bold=True)
        page.wrapped(
            MARGIN + 12,
            y + 35,
            body,
            size=9.5,
            color=MUTED,
            max_width=CONTENT_W - 24,
            line_height=12,
        )
        y += 66
    page.text(
        MARGIN,
        y + 16,
        "Colori: rosso = corrente +, nero = terra -, blu = segnale, giallo = pezzo nuovo.",
        size=10,
        color=MUTED,
    )
    page.finish(title, hardware, firmware)

    # Steps
    for step in steps:
        page = book.add_page(f"Passo {step['n']} di {len(steps)}", "Montaggio")
        page.circle(MARGIN + 30, 88, 30, fill=BLUE, stroke=BLUE)
        page.text(MARGIN + 16, 98, str(step["n"]), size=28, bold=True, color=WHITE)
        page.text(MARGIN + 76, 68, str(step["phase"]).capitalize(), size=8.5, bold=True, color=BLUE)
        y = page.wrapped(
            MARGIN + 76, 92, step["title"], size=20, bold=True, line_height=24, max_lines=2
        )
        y = page.wrapped(
            MARGIN + 76,
            y,
            step["sub"],
            size=9.5,
            color=MUTED,
            max_width=CONTENT_W - 80,
            line_height=12,
            max_lines=2,
        )
        y = max(126, y + 6)
        ribbon_parts = ", ".join(f"{p['label']} x{p['qty']}" for p in step["parts"])
        page.rect(MARGIN, y, CONTENT_W, 32, fill=(1.0, 0.98, 0.88), stroke=AMBER, radius=8)
        page.text(
            MARGIN + 10,
            y + 13,
            "PEZZI PER QUESTO PASSO",
            size=7.5,
            bold=True,
            color=(0.57, 0.25, 0.05),
        )
        page.text(MARGIN + 10, y + 25, ribbon_parts, size=9.5, bold=True)
        y += 44
        visual = step["visual"]
        scene_height = min(250, max(170, 330 - (len(step.get("checks") or []) * 12)))
        _draw_scene(
            page,
            components,
            wires,
            top=y,
            height=scene_height,
            visible_ids=visual.get("visible", []),
            new_ids=visual.get("new", []),
            visible_wires=visual.get("visibleWires", []),
            new_wires=visual.get("newWires", []),
        )
        page.text(
            MARGIN,
            y + scene_height + 13,
            "I pezzi gialli sono quelli nuovi di questo passo.",
            size=8,
            color=MUTED,
        )
        y += scene_height + 28
        page.rect(MARGIN, y, 4, 34, fill=AMBER)
        y = (
            page.wrapped(
                MARGIN + 12,
                y + 13,
                step["instruction"],
                size=13.5,
                bold=True,
                max_width=CONTENT_W - 20,
                line_height=18,
                max_lines=3,
            )
            + 6
        )
        for coord in step["coords"]:
            page.rect(MARGIN, y, CONTENT_W, 20, fill=SKY, radius=10)
            page.text(MARGIN + 10, y + 14, coord, size=8.8, bold=True)
            y += 25
        if step.get("checks"):
            page.text(MARGIN, y + 12, "Controlla:", size=10, bold=True)
            y += 20
            for check in step["checks"]:
                y = page.wrapped(
                    MARGIN + 4,
                    y + 10,
                    f"- {check}",
                    size=9.3,
                    max_width=CONTENT_W - 8,
                    line_height=12,
                    max_lines=2,
                )
                y += 2
        y += 6
        if y < 746:
            page.rect(
                MARGIN,
                y,
                CONTENT_W,
                36,
                fill=(0.94, 0.99, 0.95),
                stroke=(0.53, 0.94, 0.68),
                radius=8,
            )
            page.wrapped(
                MARGIN + 8,
                y + 14,
                f"Consiglio: {step['tip']}",
                size=9.3,
                max_width=CONTENT_W - 16,
                line_height=12,
                max_lines=2,
            )
            y += 46
        page.rect(MARGIN, 758, 12, 12, stroke=NAVY, line_width=1.0)
        page.text(MARGIN + 18, 768, "Ho fatto questo passo", size=10, bold=True)
        page.text(
            PAGE_W - MARGIN - 120, 768, f"Passo {step['n']} / {len(steps)}", size=9, color=MUTED
        )
        page.finish(title, hardware, firmware)

    # Final page
    page = book.add_page("Accendi e gioca", "Finale")
    page.text(MARGIN, 72, "Hai finito il montaggio!", size=10, bold=True, color=BLUE)
    page.text(MARGIN, 102, "Accendi e gioca", size=25, bold=True)
    actions = [
        (
            "Collega la scheda",
            f"Con un adulto, collega la scheda {hardware} al computer con il cavo USB.",
        ),
        ("Apri il simulatore", "Nel browser apri il Simulatore e carica questo progetto."),
        (
            "Compila e fai il Flash",
            "Premi Compila, poi Flash per caricare il firmware sul dispositivo virtuale.",
        ),
        ("Osserva e gioca", "Il LED si accende sul banco virtuale: non e un LED vero."),
    ]
    y = 130
    for index, (heading, body) in enumerate(actions, start=1):
        page.circle(MARGIN + 12, y + 12, 10, fill=BLUE)
        page.text(MARGIN + 8, y + 15, str(index), size=10, bold=True, color=WHITE)
        page.text(MARGIN + 30, y + 10, heading, size=11.5, bold=True)
        y = (
            page.wrapped(
                MARGIN + 30,
                y + 24,
                body,
                size=9.5,
                color=MUTED,
                max_width=CONTENT_W - 30,
                line_height=12,
                max_lines=2,
            )
            + 10
        )
    page.text(MARGIN, y + 12, "Se qualcosa non funziona", size=12, bold=True)
    y += 26
    problems = [
        (
            "Il LED non si accende",
            "Controlla la gamba lunga (+) e la gamba corta (-), poi il valore del resistore.",
        ),
        (
            "Il firmware non compila",
            "Leggi il messaggio rosso e controlla il RobotFile statico nel progetto.",
        ),
        ("Il circuito non e collegato", "Segui di nuovo i passi dei fili e controlla ogni foro."),
        ("Un pezzo si muove", "Spingilo bene senza forzare. Se serve, chiedi a un adulto."),
    ]
    for problem, remedy in problems:
        y = (
            page.wrapped(
                MARGIN,
                y + 10,
                f"{problem}: {remedy}",
                size=9.2,
                max_width=CONTENT_W,
                line_height=12,
                max_lines=2,
            )
            + 2
        )
    page.text(
        MARGIN,
        y + 16,
        "Hai imparato: leggere un circuito, seguire istruzioni, rispettare la polarita, usare un resistore.",
        size=9.5,
        bold=True,
    )
    page.rect(MARGIN, 690, CONTENT_W, 86, fill=(0.97, 0.98, 0.99), stroke=LINE, radius=10)
    page.text(MARGIN + 12, 708, "Per i grandi", size=10, bold=True)
    page.wrapped(
        MARGIN + 12,
        724,
        f"Playbook generato dal circuito salvato: {title} - {hardware} - firmware {firmware} - revisione {manifest['revision']}. "
        f"Kit {kit_count} pezzi, {manifest['steps_count']} passi. Il LED si accende solo sul banco virtuale; nessun hardware fisico viene programmato. "
        f"Playbook ID {playbook_id}.",
        size=8,
        color=MUTED,
        max_width=CONTENT_W - 24,
        line_height=11,
        max_lines=5,
    )
    page.finish(title, hardware, firmware)

    return book.build()


def pdf_checksum(pdf_bytes: bytes) -> str:
    return hashlib.sha256(pdf_bytes).hexdigest()
