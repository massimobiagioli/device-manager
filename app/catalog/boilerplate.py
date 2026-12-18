"""Render the versioned AI-ready firmware boilerplate ZIP for a catalog row."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

from app.descriptor.parser import canonical_yaml
from app.simulator.boards import firmware_pins
from app.simulator.templates import robotfile_document

TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "templates" / "firmware-boilerplate"
PLACEHOLDER_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}")
SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)


class BoilerplateTemplateError(RuntimeError):
    """The versioned boilerplate template is missing or cannot be rendered."""


def _hardware_slug(hardware_code: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", hardware_code.lower()).strip("-") or "board"
    return slug[:50].rstrip("-") or "board"


def _robotfile_name(hardware_code: str) -> str:
    slug = _hardware_slug(hardware_code)
    name = f"boilerplate-{slug}"
    return name[:63].rstrip("-") if len(name) >= 2 else "boilerplate-board"


def _c_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t").replace("\r", "\\r")


def _robotfile_literals(hardware_code: str, firmware_version: str, firmware_code: str) -> str:
    document = robotfile_document(hardware_code, firmware_version)
    document["name"] = _robotfile_name(hardware_code)
    document["description"] = (
        f"Bare-metal C11 firmware {firmware_code} for {hardware_code} {firmware_version}."
    )
    yaml_source = canonical_yaml(document)
    lines = [f'    "{_c_escape(line)}\\n"' for line in yaml_source.splitlines()]
    return "\n".join(lines)


def _render(text: str, values: dict[str, str], relative_path: str) -> str:
    rendered = text
    for token, value in values.items():
        rendered = rendered.replace(token, value)
    leftover = PLACEHOLDER_RE.search(rendered)
    if leftover:
        raise BoilerplateTemplateError(
            f"Unresolved placeholder {leftover.group(0)} in {relative_path}"
        )
    return rendered


def _safe_filename(filename: str) -> str:
    cleaned = SAFE_FILENAME_RE.sub("_", filename).strip("._")
    return cleaned or "boilerplate.zip"


def build_firmware_boilerplate_zip(
    *,
    hardware_code: str,
    firmware_code: str,
    firmware_version: str,
) -> tuple[bytes, str]:
    """Return ``(zip_bytes, filename)`` rendered for one firmware catalog row."""
    if not TEMPLATE_DIR.is_dir():
        raise BoilerplateTemplateError(f"Template directory not found: {TEMPLATE_DIR}")
    files = sorted(
        path
        for path in TEMPLATE_DIR.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and path.name != ".DS_Store"
        and path.suffix != ".pyc"
    )
    if not files:
        raise BoilerplateTemplateError("Template directory is empty")

    slug = _hardware_slug(hardware_code)
    relay_pin, sensor_pin = firmware_pins(hardware_code)
    values = {
        "{{HARDWARE_CODE}}": hardware_code,
        "{{HARDWARE_SLUG}}": slug,
        "{{FIRMWARE_CODE}}": firmware_code,
        "{{FIRMWARE_VERSION}}": firmware_version,
        "{{ROBOTFILE_NAME}}": _robotfile_name(hardware_code),
        "{{ROBOTFILE_YAML_LITERALS}}": _robotfile_literals(
            hardware_code, firmware_version, firmware_code
        ),
        "{{RELAY_PIN}}": str(relay_pin),
        "{{SENSOR_PIN}}": str(sensor_pin),
    }
    filename = _safe_filename(f"boilerplate-{firmware_code}-{firmware_version}.zip")
    root = f"boilerplate-{firmware_code}-{firmware_version}"
    archive = io.BytesIO()
    try:
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for path in files:
                relative = path.relative_to(TEMPLATE_DIR).as_posix()
                try:
                    source = path.read_text(encoding="utf-8")
                except UnicodeDecodeError as exc:
                    raise BoilerplateTemplateError(
                        f"Template file is not valid UTF-8: {relative}"
                    ) from exc
                rendered = _render(source, values, relative)
                info = zipfile.ZipInfo(f"{root}/{relative}", date_time=ZIP_TIMESTAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                mode = 0o100755 if relative == "Makefile" else 0o100644
                info.external_attr = mode << 16
                bundle.writestr(info, rendered.encode("utf-8"))
    except OSError as exc:
        raise BoilerplateTemplateError(f"Cannot read template: {exc}") from exc
    return archive.getvalue(), filename
