"""Single firmware project package shared by the catalog and the simulator.

"Scarica Boilerplate" (Firmware catalog) and "Esporta progetto" (circuit
simulator) both call :func:`build_project_package`, so the two downloads always
have the same layout and the same harness (AGENTS.md, .docs/, .agents/,
.vscode/, Makefile, BSP). They differ only in the project files: the
boilerplate uses the defaults of a new simulator project, the export uses the
files edited in the simulator.

Layout (``<root>/`` inside the ZIP)::

    AGENTS.md  README.md  Makefile  project.json  robotfile.yaml  .gitignore
    .docs/  .agents/skills/  .vscode/
    src/main.c  src/robotfile.h  src/bsp.c
    include/bsp.h  include/broker_config.h
"""

from __future__ import annotations

import io
import json
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.descriptor import RobotFileError, parse_robotfile_yaml
from app.simulator.robotfile import RobotFileExtractionError, extract_static_robotfile

TEMPLATE_ROOT = Path(__file__).resolve().parents[1] / "templates" / "firmware-project"
SKELETON_DIR = TEMPLATE_ROOT / "skeleton"
DEFAULTS_DIR = TEMPLATE_ROOT / "defaults"

PACKAGE_FORMAT = "device-manager-simulator-project"
PACKAGE_VERSION = 1
PACKAGE_GENERATOR = "Device Manager"
MANIFEST_PATH = "project.json"
ROBOTFILE_YAML_PATH = "robotfile.yaml"

# Logical simulator file name -> path inside the package.
PROJECT_FILE_PATHS: dict[str, str] = {
    "main.c": "src/main.c",
    "robotfile.h": "src/robotfile.h",
    "broker_config.h": "include/broker_config.h",
    "bsp.h": "include/bsp.h",
    "README.md": "README.md",
}
PROJECT_FILE_NAMES = tuple(PROJECT_FILE_PATHS)
# The simulator shows bsp.h read-only and normalizes it on import: the package
# always ships the canonical one from the skeleton.
CANONICAL_BSP_PATH = "include/bsp.h"
KNOWN_BOARDS = ("MOCK", "ESP8266", "RPI_PICO")

MAX_PROJECT_FILE_BYTES = 256 * 1024
MAX_CIRCUIT_ITEMS = 500
PLACEHOLDER_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}")
ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
ROBOTFILE_DECLARATION_RE = re.compile(
    r'^[ \t]*static\s+const\s+char\s+ROBOTFILE_YAML\s*\[\]\s*=\s*"(?:[^"\\]|\\.)*"\s*;[ \t]*$',
    re.MULTILINE,
)


class FirmwarePackageTemplateError(RuntimeError):
    """The versioned package template is missing or cannot be rendered."""


@dataclass(frozen=True)
class InvalidProjectPackage(ValueError):
    """The project sent by the simulator cannot be packaged."""

    code: str
    message: str

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True)
class PackageProject:
    name: str
    hardware: str
    firmware_version: str
    firmware_code: str
    virtual_device_id: str | None = None
    components: list[Any] = field(default_factory=list)
    wires: list[Any] = field(default_factory=list)


def project_slug(name: str) -> str:
    """Same slug as the simulator's ``projectBundleFilename``."""
    normalized = unicodedata.normalize("NFKD", name)
    ascii_only = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")[:48]
    return slug or "progetto-simulatore"


def export_root_name(project_name: str) -> str:
    return f"progetto-{project_slug(project_name or 'progetto-simulatore')}"


def boilerplate_root_name(firmware_code: str, firmware_version: str) -> str:
    raw = f"boilerplate-{firmware_code}-{firmware_version}"
    return re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._") or "boilerplate"


def _read_template(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise FirmwarePackageTemplateError(f"Template file not found: {path.name}") from exc
    except UnicodeDecodeError as exc:
        raise FirmwarePackageTemplateError(f"Template file is not valid UTF-8: {path}") from exc
    except OSError as exc:
        raise FirmwarePackageTemplateError(f"Cannot read template: {exc}") from exc


def _render(text: str, values: dict[str, str], relative_path: str) -> str:
    rendered = text
    for token, value in values.items():
        rendered = rendered.replace(token, value)
    leftover = PLACEHOLDER_RE.search(rendered)
    if leftover:
        raise FirmwarePackageTemplateError(
            f"Unresolved placeholder {leftover.group(0)} in {relative_path}"
        )
    return rendered


def _placeholders(project: PackageProject) -> dict[str, str]:
    from app.simulator.templates import robotfile_name_for_hardware

    boards = [project.hardware, *(board for board in KNOWN_BOARDS if board != project.hardware)]
    return {
        "{{HARDWARE_CODE}}": project.hardware,
        "{{HARDWARE_MACRO}}": project.hardware.replace("-", "_"),
        "{{FIRMWARE_CODE}}": project.firmware_code,
        "{{FIRMWARE_VERSION}}": project.firmware_version,
        "{{BOARD_OPTIONS_JSON}}": json.dumps(boards),
        "{{ROBOTFILE_NAME}}": robotfile_name_for_hardware(project.hardware),
    }


def canonical_bsp_header() -> str:
    return _read_template(SKELETON_DIR / CANONICAL_BSP_PATH)


def default_project_files(hardware_code: str, firmware_version: str) -> dict[str, str]:
    """Files of a brand-new simulator project (mirrors ``deriveProjectFiles``).

    The simulator starts a project from the catalog template source and splits
    the static RobotFile declaration into ``robotfile.h``; this reproduces that
    split byte for byte (guarded by a shared golden fixture test).
    """
    from app.simulator.templates import firmware_code

    code = firmware_code(hardware_code, firmware_version)
    match = ROBOTFILE_DECLARATION_RE.search(code)
    if match is None:
        raise FirmwarePackageTemplateError("Template source has no static ROBOTFILE_YAML")
    declaration = match.group(0).strip()
    main = code.replace(match.group(0), '#include "robotfile.h"', 1)
    if not re.search(r'^[ \t]*#\s*include\s+"broker_config\.h"', main, re.MULTILINE):
        main = re.sub(
            r'^([ \t]*#\s*include\s+"robotfile\.h"[ \t]*)$',
            r'\1\n#include "broker_config.h"',
            main,
            count=1,
            flags=re.MULTILINE,
        )
    readme = _read_template(DEFAULTS_DIR / "README.md")
    readme = readme.replace("{{HARDWARE_CODE}}", hardware_code).replace(
        "{{FIRMWARE_VERSION}}", firmware_version
    )
    return {
        "main.c": main,
        "robotfile.h": f"#ifndef ROBOTFILE_H\n#define ROBOTFILE_H\n\n{declaration}\n\n#endif\n",
        "broker_config.h": _read_template(DEFAULTS_DIR / "broker_config.h"),
        "bsp.h": canonical_bsp_header(),
        "README.md": readme,
    }


def _robotfile_yaml(robotfile_header: str, requested_yaml: str | None) -> str:
    try:
        extracted = extract_static_robotfile(robotfile_header)
    except RobotFileExtractionError as exc:
        raise InvalidProjectPackage(
            "project_robotfile_invalid",
            f"robotfile.h non valido (riga {exc.line}, colonna {exc.column}): {exc.message}",
        ) from exc
    if requested_yaml and requested_yaml.strip():
        try:
            requested = parse_robotfile_yaml(requested_yaml)
        except RobotFileError:
            requested = None
        if requested is not None and requested.content_hash == extracted.robotfile.content_hash:
            # Same RobotFile: keep the YAML exactly as formatted in the simulator editor.
            return requested_yaml if requested_yaml.endswith("\n") else f"{requested_yaml}\n"
    source = extracted.source
    return source if source.endswith("\n") else f"{source}\n"


def _normalized_files(files: dict[str, str], defaults: dict[str, str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for name in PROJECT_FILE_NAMES:
        value = files.get(name)
        if name == "bsp.h" or not isinstance(value, str) or not value.strip():
            value = defaults[name]
        if len(value.encode("utf-8")) > MAX_PROJECT_FILE_BYTES:
            raise InvalidProjectPackage(
                "project_file_too_large",
                f"Il file {name} supera il limite di {MAX_PROJECT_FILE_BYTES // 1024} KB.",
            )
        result[name] = value
    return result


def build_project_package(
    project: PackageProject,
    *,
    files: dict[str, str] | None = None,
    robotfile_yaml: str | None = None,
    root: str,
    source: str,
) -> bytes:
    """Return the ZIP bytes of the firmware project package.

    ``files`` are the simulator project files (``main.c``, ``robotfile.h``,
    ``broker_config.h``, ``README.md``; ``bsp.h`` is always canonical). Missing
    files fall back to the defaults of a new project for the same board.
    """
    if not SKELETON_DIR.is_dir() or not DEFAULTS_DIR.is_dir():
        raise FirmwarePackageTemplateError(f"Template directory not found: {TEMPLATE_ROOT}")
    if len(project.components) > MAX_CIRCUIT_ITEMS or len(project.wires) > MAX_CIRCUIT_ITEMS:
        raise InvalidProjectPackage(
            "project_circuit_too_large",
            f"Il circuito supera il limite di {MAX_CIRCUIT_ITEMS} componenti o collegamenti.",
        )
    defaults = default_project_files(project.hardware, project.firmware_version)
    project_files = _normalized_files(files or {}, defaults)
    if not project_files["main.c"].strip():
        raise InvalidProjectPackage("project_main_missing", "Il progetto non contiene main.c.")
    yaml_text = _robotfile_yaml(project_files["robotfile.h"], robotfile_yaml)

    values = _placeholders(project)
    skeleton = sorted(
        path
        for path in SKELETON_DIR.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and path.name != ".DS_Store"
        and path.suffix != ".pyc"
    )
    if not skeleton:
        raise FirmwarePackageTemplateError("Template skeleton is empty")

    entries: dict[str, str] = {}
    for path in skeleton:
        relative = path.relative_to(SKELETON_DIR).as_posix()
        entries[relative] = _render(_read_template(path), values, relative)
    for name, relative in PROJECT_FILE_PATHS.items():
        if relative == CANONICAL_BSP_PATH:
            continue
        entries[relative] = project_files[name]
    entries[ROBOTFILE_YAML_PATH] = yaml_text
    manifest = {
        "format": PACKAGE_FORMAT,
        "version": PACKAGE_VERSION,
        "generator": PACKAGE_GENERATOR,
        "source": source,
        "project": {
            "name": project.name,
            "hardware": project.hardware,
            "firmwareVersion": project.firmware_version,
            "firmwareCode": project.firmware_code,
            "language": "c",
            "virtualDeviceId": project.virtual_device_id,
            "components": project.components,
            "wires": project.wires,
        },
        "files": {name: entries[relative] for name, relative in PROJECT_FILE_PATHS.items()},
        "layout": PROJECT_FILE_PATHS,
    }
    entries[MANIFEST_PATH] = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"

    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for relative in sorted(entries):
            info = zipfile.ZipInfo(f"{root}/{relative}", date_time=ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, entries[relative].encode("utf-8"))
    return archive.getvalue()
