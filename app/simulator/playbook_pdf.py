# ruff: noqa: E501
"""Dependency-free A4 PDF renderer for the circuit Playbook.

Uses the standard PDF built-in Type1 fonts (Helvetica / Helvetica-Bold) and
vector drawing operators so the PDF is generated from the same structured
manifest as the standalone HTML, with no system browser/PDF package needed.
"""

from __future__ import annotations

import hashlib
from typing import Any

from app.simulator.playbook import (
    PHASE_LABELS,
    _overview_board_pins,
    _scene_hole_positions,
    build_circuit_layout,
    component_properties,
    format_resistance,
    parse_hole,
    resistor_band_colors,
    widget_color_hex,
)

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


def _rgb(hex_color: str, fallback: tuple[float, float, float] = BLUE) -> tuple[float, float, float]:
    text = str(hex_color or "").strip().lstrip("#")
    if len(text) != 6:
        return fallback
    try:
        return tuple(int(text[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return fallback


def _draw_placement(
    page: Page,
    dove: dict[str, Any],
    component: dict[str, Any] | None,
    layout: dict[str, Any],
    *,
    top: float,
    height: float,
) -> None:
    entries = [entry for entry in dove.get("holes", []) if entry.get("row") and entry.get("column")]
    if len(entries) < 2:
        return
    x0 = MARGIN
    width = CONTENT_W
    page.rect(x0, top, width, height, fill=SKY, stroke=LINE, radius=10)
    rows_available = "ABCDEFGHIJ"[: int(layout["rows"])]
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
    display_rows = display_rows[:5] or list(rows_available[:5])
    target_cols = [int(entry["column"]) for entry in entries]
    min_col = max(1, min(target_cols) - 2)
    max_col = min(columns, max(target_cols) + 2)
    while max_col - min_col < 6 and (min_col > 1 or max_col < columns):
        if min_col > 1:
            min_col -= 1
        if max_col - min_col < 6 and max_col < columns:
            max_col += 1
    cols = list(range(min_col, max_col + 1))
    step_x = min(33.0, (width - 82.0) / max(1, len(cols) - 1))
    start_x = x0 + width / 2.0 - ((len(cols) - 1) * step_x) / 2.0
    x_of = lambda col: start_x + (col - min_col) * step_x  # noqa: E731
    y_of = {
        row: top + 48.0 + index * min(30.0, (height - 82.0) / max(1, len(display_rows) - 1))
        for index, row in enumerate(display_rows)
    }
    board_left = max(x0 + 26.0, start_x - 26.0)
    board_right = min(x0 + width - 14.0, x_of(max_col) + 26.0)
    page.rect(
        board_left,
        top + 24.0,
        board_right - board_left,
        height - 34.0,
        fill=(0.95, 0.93, 0.86),
        stroke=(0.75, 0.72, 0.62),
        line_width=1.2,
        radius=8,
    )
    kind = str(dove.get("type") or "")
    props = component_properties(component or {})
    ohms = props.get("resistanceOhm", 220)
    value = format_resistance(ohms)
    color_hex = widget_color_hex(props.get("color"))
    if kind == "pushbutton":
        badge = "NUOVO - Pulsante a pressione"
    elif kind == "led":
        badge = f"NUOVO - LED {str(props.get('color') or 'rosso')}"
    elif kind == "resistor":
        badge = f"NUOVO - Resistore {value}"
    else:
        badge = f"NUOVO - {dove.get('title', 'Componente')}"
    page.rect(x0 + 10, top + 6, 190, 16, fill=AMBER_SOFT, stroke=(0.94, 0.83, 0.55), radius=8)
    page.text(x0 + 18, top + 17, badge, size=7.2, bold=True, color=(0.48, 0.29, 0.0))
    page.text(x0 + width - 104, top + 17, "Vista ingrandita", size=7.0, bold=True, color=MUTED)

    unique_cols = sorted(set(target_cols))
    for col in unique_cols:
        hx = x_of(col)
        page.rect(
            hx - 10.5,
            y_of[display_rows[0]] - 13,
            21,
            y_of[display_rows[-1]] - y_of[display_rows[0]] + 26,
            fill=(1.0, 0.95, 0.82),
            stroke=AMBER,
            line_width=1.0,
            radius=7,
        )
    for col in cols:
        hx = x_of(col)
        page.text(hx - 3.2, top + 37.0, str(col), size=7.4, bold=True, color=(0.2, 0.31, 0.4))
        for row in display_rows:
            page.circle(hx, y_of[row], 2.2, fill=(0.36, 0.42, 0.47))
    for row in display_rows:
        page.text(
            board_left - 16, y_of[row] + 2.5, row, size=7.4, bold=True, color=(0.54, 0.35, 0.02)
        )

    points = [(x_of(int(entry["column"])), y_of[str(entry["row"])]) for entry in entries]
    sorted_points = sorted(points, key=lambda item: item[0])
    left, right = sorted_points[0], sorted_points[-1]
    cx = (left[0] + right[0]) / 2.0
    min_y = min(point[1] for point in points)
    if kind == "pushbutton":
        body_w = max(34.0, min(68.0, abs(right[0] - left[0]) + 18.0))
        body_h = 27.0
        body_top = max(top + 28.0, min_y - 46.0)
        page.line(
            cx - body_w * 0.28,
            body_top + body_h,
            left[0],
            left[1],
            color=(0.62, 0.67, 0.73),
            width=2.2,
        )
        page.line(
            cx + body_w * 0.28,
            body_top + body_h,
            right[0],
            right[1],
            color=(0.62, 0.67, 0.73),
            width=2.2,
        )
        page.rect(
            cx - body_w / 2,
            body_top,
            body_w,
            body_h,
            fill=(0.13, 0.22, 0.29),
            stroke=(0.05, 0.1, 0.15),
            radius=5,
        )
        page.circle(
            cx,
            body_top + body_h * 0.52,
            8.0,
            fill=(0.88, 0.28, 0.24),
            stroke=(0.55, 0.13, 0.11),
            line_width=1.2,
        )
    elif kind == "led":
        base_y = max(top + 32.0, min_y - 20.0)
        page.line(cx - 5.5, base_y, left[0], left[1], color=(0.62, 0.67, 0.73), width=2.0)
        page.line(cx + 5.5, base_y, right[0], right[1], color=(0.62, 0.67, 0.73), width=2.0)
        page.circle(
            cx, base_y - 10.0, 12.0, fill=_rgb(color_hex), stroke=(0.5, 0.1, 0.1), line_width=1.2
        )
        page.text(
            cx - 24,
            base_y - 28,
            "Gamba lunga = +  gamba corta = -",
            size=6.4,
            bold=True,
            color=NAVY,
        )
        page.text(left[0] - 4, left[1] + 11, "+", size=8, bold=True, color=(0.08, 0.45, 0.18))
        page.text(right[0] - 3, right[1] + 11, "-", size=8, bold=True, color=(0.55, 0.1, 0.1))
    elif kind == "resistor":
        body_w = max(42.0, min(92.0, abs(right[0] - left[0]) * 0.58))
        body_h = 15.0
        body_top = max(top + 28.0, min_y - 40.0)
        mid_y = body_top + body_h / 2
        page.line(left[0], left[1], left[0], mid_y, color=(0.62, 0.67, 0.73), width=2.0)
        page.line(left[0], mid_y, cx - body_w / 2, mid_y, color=(0.62, 0.67, 0.73), width=2.0)
        page.line(right[0], right[1], right[0], mid_y, color=(0.62, 0.67, 0.73), width=2.0)
        page.line(right[0], mid_y, cx + body_w / 2, mid_y, color=(0.62, 0.67, 0.73), width=2.0)
        page.rect(
            cx - body_w / 2,
            body_top,
            body_w,
            body_h,
            fill=(0.91, 0.82, 0.63),
            stroke=(0.56, 0.43, 0.24),
            radius=6,
        )
        bands = resistor_band_colors(ohms)
        for index, band in enumerate(bands):
            page.rect(
                cx - body_w / 2 + 8 + index * (body_w - 30) / 3.0,
                body_top + 1,
                4.0,
                body_h - 2,
                fill=_rgb(band, NAVY),
            )
        page.text(cx - 18, body_top - 4, value, size=6.8, bold=True)
    else:
        page.rect(
            left[0] - 14,
            min_y - 36,
            max(36.0, right[0] - left[0] + 28),
            22,
            fill=(0.86, 0.92, 1.0),
            stroke=NAVY,
            radius=5,
        )

    for index, (px, py) in enumerate(points):
        page.circle(px, py, 6.0, fill=AMBER_SOFT, stroke=AMBER, line_width=1.6)
        page.circle(px, py, 2.0, fill=AMBER)
        pill_w = 42.0 if kind == "led" else 34.0
        pill_x = max(x0 + 4, min(px - pill_w / 2, x0 + width - pill_w - 4))
        pill_y = min(top + height - 20.0, py + 9.0)
        if (
            index > 0
            and abs(
                pill_x
                - max(x0 + 4, min(points[index - 1][0] - pill_w / 2, x0 + width - pill_w - 4))
            )
            < pill_w + 3
        ):
            pill_y = min(top + height - 20.0, pill_y + 13.0)
        label = str(entries[index]["hole"])
        if kind == "led":
            label += " +" if entries[index]["port"] == "a" else " -"
        page.rect(
            pill_x, pill_y, pill_w, 13, fill=(1.0, 0.98, 0.94), stroke=(0.88, 0.74, 0.36), radius=4
        )
        page.text(
            pill_x + 4,
            pill_y + 9.4,
            f"{index + 1} {label}",
            size=6.8,
            bold=True,
            color=(0.32, 0.19, 0.0),
        )
    page.text(
        x0 + 8,
        top + height - 5,
        f"Breadboard {columns} x {layout['rows']} - colonne {min_col}-{max_col}, giallo = dove infilare",
        size=6.3,
        color=MUTED,
    )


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
    layout: dict[str, Any] | None = None,
    target_holes: list[str] | None = None,
) -> None:
    x0 = MARGIN
    width = CONTENT_W
    page.rect(x0, top, width, height, fill=SKY, stroke=LINE, radius=10)
    by_id = {str(c.get("id")): c for c in components if isinstance(c, dict) and c.get("id")}
    if layout is None:
        layout = build_circuit_layout(components, wires)
    visible = set(visible_ids) if visible_ids is not None else set(by_id)
    new = set(new_ids or [])
    visible_w = (
        set(visible_wires) if visible_wires is not None else {str(w.get("id")) for w in wires}
    )
    new_w = set(new_wires or [])
    scale_x = (width - 14.0) / 1200.0
    scale_y = (height - 10.0) / 760.0

    def sx(value: float) -> float:
        return x0 + 7.0 + value * scale_x

    def sy(value: float) -> float:
        return top + 5.0 + value * scale_y

    hole_positions = _scene_hole_positions(layout)
    board_pins: dict[str, tuple[float, float]] = {}
    board = layout.get("board")
    if isinstance(board, dict) and str(board.get("id")) in visible:
        bx, by, bw, bh = 52.0, 74.0, 208.0, 548.0
        is_new = str(board["id"]) in new
        page.rect(
            sx(bx),
            sy(by),
            bw * scale_x,
            bh * scale_y,
            fill=(0.85, 0.65, 0.2) if is_new else (0.08, 0.2, 0.35),
            stroke=AMBER if is_new else (0.04, 0.13, 0.25),
            line_width=2.0 if is_new else 1.2,
            radius=8,
        )
        page.rect(
            sx(bx + 46), sy(by + 20), 116 * scale_x, 36 * scale_y, fill=(0.78, 0.84, 0.9), radius=4
        )
        page.text(
            sx(bx + 60),
            sy(by + 82),
            str(board.get("hardware") or "scheda"),
            size=8.0,
            bold=True,
            color=WHITE,
        )
        used_pins = _overview_board_pins(by_id, wires, visible_w)
        count = max(1, len(used_pins))
        spacing = min(62.0, 380.0 / max(1, count - 1)) if count > 1 else 0.0
        start_y = by + 144.0 - ((count - 1) * spacing) / 2.0 + 60.0
        for index, pin in enumerate(used_pins):
            py = start_y + index * spacing
            py = min(max(by + 120.0, py), by + bh - 76.0)
            ax = bx + bw
            board_pins[pin] = (ax, py)
            page.circle(sx(ax), sy(py), 2.6, fill=(0.9, 0.64, 0.18), stroke=(0.48, 0.29, 0.02))
            page.text(sx(ax - 95), sy(py + 4), pin, size=6.8, bold=True, color=(0.9, 0.94, 0.98))

    breadboard = layout.get("breadboard")
    if isinstance(breadboard, dict) and str(breadboard["id"]) in visible:
        is_new = str(breadboard["id"]) in new
        bb_x, bb_y, bb_w, bb_h = 296.0, 300.0, 856.0, 274.0
        page.rect(
            sx(bb_x),
            sy(bb_y),
            bb_w * scale_x,
            bb_h * scale_y,
            fill=(0.95, 0.93, 0.86),
            stroke=AMBER if is_new else (0.75, 0.72, 0.62),
            line_width=2.0 if is_new else 1.0,
            radius=7,
        )
        page.rect(
            sx(bb_x + 20),
            sy(bb_y + 130),
            (bb_w - 40) * scale_x,
            16 * scale_y,
            fill=(0.86, 0.84, 0.77),
            radius=3,
        )
        for row in "ABCDEFGHIJ"[: int(layout["rows"])]:
            for col in range(1, int(layout["columns"]) + 1):
                point = hole_positions.get(f"{row}{col}")
                if point:
                    page.circle(sx(point[0]), sy(point[1]), 0.55, fill=(0.45, 0.5, 0.56))
        for col in (1, 5, 10, 15, 20, 25, 30):
            point = hole_positions.get(f"A{col}")
            if point:
                page.text(
                    sx(point[0] - 3),
                    sy(bb_y + 52),
                    str(col),
                    size=5.4,
                    bold=True,
                    color=(0.3, 0.38, 0.46),
                )
        for row in "ABCDEFGHIJ"[: int(layout["rows"])]:
            point = hole_positions.get(f"{row}1")
            if point:
                page.text(
                    sx(bb_x + 6),
                    sy(point[1] + 4),
                    row,
                    size=5.4,
                    bold=True,
                    color=(0.45, 0.38, 0.28),
                )

    labels: list[tuple[float, float]] = []
    for cid, component in sorted(by_id.items()):
        if cid not in visible:
            continue
        kind = str(component.get("kind"))
        if kind in ("board", "breadboard", "power"):
            continue
        seat = layout["full_seats"].get(cid) or {}
        pts = [
            (
                sx(hole_positions[str(seat[port]["id"])][0]),
                sy(hole_positions[str(seat[port]["id"])][1]),
            )
            for port in seat
            if str(seat[port]["id"]) in hole_positions
        ]
        props = component_properties(component)
        is_new = cid in new
        if len(pts) >= 2 and kind in ("resistor", "led", "pushbutton"):
            left, right = sorted(pts, key=lambda item: item[0])[:2]
            cx = (left[0] + right[0]) / 2.0
            min_y = min(left[1], right[1])
            if kind == "resistor":
                body_w = max(20.0, min(62.0, abs(right[0] - left[0]) * 0.58))
                body_h = 8.5
                body_y = max(top + 16.0, min_y - 28.0)
                mid_y = body_y + body_h / 2
                page.line(left[0], left[1], left[0], mid_y, color=(0.6, 0.65, 0.7), width=1.4)
                page.line(left[0], mid_y, cx - body_w / 2, mid_y, color=(0.6, 0.65, 0.7), width=1.4)
                page.line(right[0], right[1], right[0], mid_y, color=(0.6, 0.65, 0.7), width=1.4)
                page.line(
                    right[0], mid_y, cx + body_w / 2, mid_y, color=(0.6, 0.65, 0.7), width=1.4
                )
                page.rect(
                    cx - body_w / 2,
                    body_y,
                    body_w,
                    body_h,
                    fill=(0.91, 0.82, 0.63),
                    stroke=(0.56, 0.43, 0.24),
                    radius=3,
                )
                for index, band in enumerate(resistor_band_colors(props.get("resistanceOhm", 220))):
                    page.rect(
                        cx - body_w / 2 + 4 + index * (body_w - 12) / 3.0,
                        body_y + 0.5,
                        1.8,
                        body_h - 1,
                        fill=_rgb(band, NAVY),
                    )
                label = format_resistance(props.get("resistanceOhm", 220))
                label_top = body_y - 6
            elif kind == "led":
                base_y = max(top + 18.0, min_y - 12.0)
                page.line(cx - 3.5, base_y, left[0], left[1], color=(0.6, 0.65, 0.7), width=1.3)
                page.line(cx + 3.5, base_y, right[0], right[1], color=(0.6, 0.65, 0.7), width=1.3)
                page.circle(
                    cx,
                    base_y - 5.5,
                    7.0,
                    fill=_rgb(widget_color_hex(props.get("color"))),
                    stroke=(0.5, 0.1, 0.1),
                )
                label = f"LED {str(props.get('color') or 'rosso')}"
                label_top = base_y - 20
            else:
                body_w = max(23.0, min(46.0, abs(right[0] - left[0]) + 10.0))
                body_h = 16.0
                body_y = max(top + 16.0, min_y - 30.0)
                page.line(
                    cx - body_w * 0.28,
                    body_y + body_h,
                    left[0],
                    left[1],
                    color=(0.6, 0.65, 0.7),
                    width=1.3,
                )
                page.line(
                    cx + body_w * 0.28,
                    body_y + body_h,
                    right[0],
                    right[1],
                    color=(0.6, 0.65, 0.7),
                    width=1.3,
                )
                page.rect(
                    cx - body_w / 2,
                    body_y,
                    body_w,
                    body_h,
                    fill=(0.13, 0.22, 0.29),
                    stroke=(0.05, 0.1, 0.15),
                    radius=3,
                )
                page.circle(cx, body_y + body_h * 0.52, 4.8, fill=(0.88, 0.28, 0.24))
                label = "Pulsante"
                label_top = body_y - 6
            if is_new:
                page.rect(
                    left[0] - 2,
                    min_y - 26,
                    right[0] - left[0] + 4,
                    30,
                    fill=None,
                    stroke=AMBER,
                    line_width=2.0,
                    radius=5,
                )
            label_y = label_top
            for lx, ly in labels:
                if abs(lx - cx) < 45 and abs(ly - label_y) < 8:
                    label_y -= 9
            labels.append((cx, label_y))
            page.text(cx - min(28.0, len(label) * 1.9), label_y, label, size=6.4, bold=True)
        else:
            raw_x = float(component.get("x", 0))
            raw_y = float(component.get("y", 0))
            px = sx(320.0 + (raw_x % 700.0) * 0.9)
            py = sy(110.0 + (raw_y % 150.0))
            page.rect(
                px,
                py,
                34,
                20,
                fill=AMBER_SOFT if is_new else WHITE,
                stroke=AMBER if is_new else NAVY,
                radius=4,
            )

    for wire in wires:
        if not isinstance(wire, dict):
            continue
        wid = str(wire.get("id"))
        if wid not in visible_w:
            continue
        anchors: list[tuple[float, float]] = []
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
            anchors.append((sx(anchor[0]), sy(anchor[1])))
        if len(anchors) < 2:
            continue
        (x1, y1), (x2, y2) = anchors
        color = _rgb(str(wire.get("color") or "#0b5cad"))
        is_new = wid in new_w
        mid_x = (x1 + x2) / 2.0
        sag = min(14.0, abs(x2 - x1) * 0.12 + 3.0)
        points = [
            (x1, y1),
            (mid_x, y1 - sag),
            (mid_x, y2 + sag),
            (x2, y2),
        ]
        for index in range(len(points) - 1):
            if is_new:
                page.line(
                    points[index][0],
                    points[index][1],
                    points[index + 1][0],
                    points[index + 1][1],
                    color=AMBER,
                    width=5.0,
                )
            page.line(
                points[index][0],
                points[index][1],
                points[index + 1][0],
                points[index + 1][1],
                color=color,
                width=2.6 if is_new else 1.6,
            )
        page.circle(x1, y1, 2.0 if is_new else 1.4, fill=color)
        page.circle(x2, y2, 2.0 if is_new else 1.4, fill=color)

    for hole_id in target_holes or []:
        meta = parse_hole(hole_id)
        if meta and meta["id"] in hole_positions:
            hx = sx(hole_positions[meta["id"]][0])
            hy = sy(hole_positions[meta["id"]][1])
            page.circle(hx, hy, 4.0, fill=AMBER_SOFT, stroke=AMBER, line_width=1.6)
            page.circle(hx, hy, 1.5, fill=AMBER)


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
    layout = build_circuit_layout(components, wires)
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
        f"Difficoltà: {manifest['difficulty']}",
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
    _draw_scene(page, components, wires, top=scene_top, height=270, layout=layout)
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
    page.text(MARGIN, 102, "La breadboard è una piccola città di fori", size=22, bold=True)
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
        runner_right = "Controllo finale" if step["phase"] == "inspection" else "Montaggio"
        phase_label = PHASE_LABELS.get(str(step["phase"]), str(step["phase"]))
        page = book.add_page(f"Passo {step['n']} di {len(steps)}", runner_right)
        page.circle(MARGIN + 30, 88, 30, fill=BLUE, stroke=BLUE)
        page.text(MARGIN + 16, 98, str(step["n"]), size=28, bold=True, color=WHITE)
        page.text(MARGIN + 76, 68, phase_label, size=8.5, bold=True, color=BLUE)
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
        dove = step.get("dove")
        if isinstance(dove, dict) and dove.get("holes"):
            component = next(
                (
                    item
                    for item in components
                    if str(item.get("id")) == str(dove.get("component_id"))
                ),
                None,
            )
            card_top = y
            page.rect(
                MARGIN,
                card_top,
                CONTENT_W,
                86,
                fill=(1.0, 0.98, 0.88),
                stroke=AMBER,
                line_width=1.5,
                radius=10,
            )
            page.text(
                MARGIN + 12,
                card_top + 17,
                str(dove.get("title") or "Dove va il componente").upper(),
                size=8.8,
                bold=True,
                color=(0.57, 0.25, 0.05),
            )
            for index, entry in enumerate(dove["holes"]):
                row_top = card_top + 25 + index * 18
                page.rect(
                    MARGIN + 12,
                    row_top,
                    CONTENT_W - 24,
                    16,
                    fill=WHITE,
                    stroke=(0.88, 0.76, 0.42),
                    radius=5,
                )
                page.text(
                    MARGIN + 20,
                    row_top + 11,
                    f"{index + 1}  {entry['hole']}  -  {entry['role']}, riga {entry['row']}, colonna {entry['column']}",
                    size=8.8,
                    bold=True,
                )
            page.wrapped(
                MARGIN + 12,
                card_top + 66,
                str(dove.get("note") or ""),
                size=7.3,
                color=(0.38, 0.28, 0.08),
                max_width=CONTENT_W - 24,
                line_height=9,
                max_lines=2,
            )
            y = card_top + 96
            scene_height = 180
            _draw_placement(page, dove, component, layout, top=y, height=scene_height)
            y += scene_height + 10
        else:
            scene_height = min(240, max(160, 320 - (len(step.get("checks") or []) * 12)))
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
                layout=layout,
                target_holes=visual.get("targetHoles", []),
            )
            page.text(
                MARGIN,
                y + scene_height + 12,
                "I pezzi gialli sono quelli nuovi di questo passo.",
                size=7.5,
                color=MUTED,
            )
            y += scene_height + 24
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
