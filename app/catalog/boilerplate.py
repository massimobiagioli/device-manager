"""Firmware catalog "Scarica Boilerplate": the shared firmware project package.

The boilerplate is the same package the simulator exports ("Esporta
progetto"), filled with the defaults of a new project for the firmware's board
and an empty circuit. See :mod:`app.firmware_package`.
"""

from __future__ import annotations

from app.firmware_package import (
    FirmwarePackageTemplateError,
    PackageProject,
    boilerplate_root_name,
    build_project_package,
)


class BoilerplateTemplateError(RuntimeError):
    """The versioned package template is missing or cannot be rendered."""


def build_firmware_boilerplate_zip(
    *,
    hardware_code: str,
    firmware_code: str,
    firmware_version: str,
) -> tuple[bytes, str]:
    """Return ``(zip_bytes, filename)`` rendered for one firmware catalog row."""
    root = boilerplate_root_name(firmware_code, firmware_version)
    project = PackageProject(
        name=f"Firmware {firmware_code} {hardware_code} {firmware_version}",
        hardware=hardware_code,
        firmware_version=firmware_version,
        firmware_code=firmware_code,
    )
    try:
        archive = build_project_package(project, root=root, source="boilerplate")
    except FirmwarePackageTemplateError as exc:
        raise BoilerplateTemplateError(str(exc)) from exc
    return archive, f"{root}.zip"
