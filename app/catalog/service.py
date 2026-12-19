"""Hardware/firmware catalogs, validation and device compatibility sweeps."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clock import ensure_utc, utcnow
from app.descriptor.models import RobotFile
from app.descriptor.parser import HARDWARE_CODE_RE, SEMVER_RE
from app.identity import sanitize_principal
from app.logging import get_logger
from app.persistence.models import (
    Device,
    DeviceState,
    Firmware,
    Hardware,
    RobotFileVersion,
    SimulatorDevice,
)

logger = get_logger(__name__)

MAX_DESCRIPTION_LENGTH = 512
MAX_VERSION_LENGTH = 64
FIRMWARE_CODE_RE = re.compile(r"^[A-Z0-9]{6}$")


class CatalogError(Exception):
    """Domain error for catalog validation/uniqueness with an RFC 7807 payload."""

    def __init__(self, status_code: int, title: str, detail: str, code: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.code = code


@dataclass
class ReconcileResult:
    disabled: list[str] = field(default_factory=list)
    enabled: list[str] = field(default_factory=list)


def active_compatibility_map(session: Session) -> dict[str, set[str]]:
    """Return active hardware codes mapped to their active firmware versions."""
    active_hardware = {
        row.id: row.code
        for row in session.scalars(select(Hardware).where(Hardware.active.is_(True))).all()
    }
    compat: dict[str, set[str]] = {code: set() for code in active_hardware.values()}
    firmware_rows = session.scalars(select(Firmware).where(Firmware.active.is_(True))).all()
    for row in firmware_rows:
        code = active_hardware.get(row.hardware_id)
        if code is not None:
            compat[code].add(row.version)
    return compat


def firmware_code_map(session: Session) -> dict[tuple[str, str], str]:
    """Map (hardware code, firmware version) to the immutable catalog firmware code."""
    rows = session.execute(
        select(Hardware.code, Firmware.version, Firmware.code).join(
            Firmware, Firmware.hardware_id == Hardware.id
        )
    ).all()
    return {(hardware_code, version): code for hardware_code, version, code in rows}


def firmware_code_for(session: Session, hardware_code: str, firmware_version: str) -> str | None:
    return session.execute(
        select(Firmware.code)
        .join(Hardware, Firmware.hardware_id == Hardware.id)
        .where(Hardware.code == hardware_code, Firmware.version == firmware_version)
    ).scalar_one_or_none()


def is_compatible(
    hardware_code: str | None,
    firmware_version: str | None,
    compatibility: dict[str, set[str]],
) -> bool:
    if not hardware_code or not firmware_version:
        return False
    return firmware_version in compatibility.get(hardware_code, set())


def device_is_compatible(
    session: Session,
    device: Device,
    compatibility: dict[str, set[str]] | None = None,
) -> bool:
    compat = compatibility if compatibility is not None else active_compatibility_map(session)
    return is_compatible(device.hardware, device.firmware_version, compat)


def robotfile_compatibility_error(session: Session, robotfile: RobotFile) -> dict[str, str] | None:
    """Validate RobotFile hardware/firmware against the active catalog tables."""
    hardware = session.scalar(select(Hardware).where(Hardware.code == robotfile.hardware))
    if hardware is None:
        return {
            "code": "invalid_robotfile",
            "message": f"Hardware `{robotfile.hardware}` is not registered",
            "path": "hardware",
        }
    if not hardware.active:
        return {
            "code": "invalid_robotfile",
            "message": f"Hardware `{robotfile.hardware}` is not active",
            "path": "hardware",
        }
    firmware = session.scalar(
        select(Firmware).where(
            Firmware.hardware_id == hardware.id,
            Firmware.version == robotfile.firmware_version,
        )
    )
    if firmware is None:
        return {
            "code": "invalid_robotfile",
            "message": (
                f"Firmware `{robotfile.firmware_version}` is not registered for hardware "
                f"`{robotfile.hardware}`"
            ),
            "path": "firmware_version",
        }
    if not firmware.active:
        return {
            "code": "invalid_robotfile",
            "message": (
                f"Firmware `{robotfile.firmware_version}` is not active for hardware "
                f"`{robotfile.hardware}`"
            ),
            "path": "firmware_version",
        }
    return None


def _clean_description(description: str | None) -> str:
    if description is None:
        return ""
    if not isinstance(description, str):
        raise CatalogError(
            422, "Invalid description", "description must be a string.", "invalid_description"
        )
    value = description.strip()
    if len(value) > MAX_DESCRIPTION_LENGTH:
        raise CatalogError(
            422,
            "Invalid description",
            f"description must be at most {MAX_DESCRIPTION_LENGTH} characters.",
            "invalid_description",
        )
    return value


def _clean_code(code: str) -> str:
    if not isinstance(code, str):
        raise CatalogError(422, "Invalid hardware code", "code must be a string.", "invalid_code")
    value = code.strip()
    if not HARDWARE_CODE_RE.fullmatch(value):
        raise CatalogError(
            422,
            "Invalid hardware code",
            "code must be 2-64 characters: letters, digits, underscore or hyphen.",
            "invalid_code",
        )
    return value


def _clean_version(version: str) -> str:
    if not isinstance(version, str):
        raise CatalogError(
            422, "Invalid firmware version", "version must be a string.", "invalid_version"
        )
    value = version.strip()
    if len(value) > MAX_VERSION_LENGTH or not SEMVER_RE.fullmatch(value):
        raise CatalogError(
            422,
            "Invalid firmware version",
            "version must be a SemVer MAJOR.MINOR.PATCH value.",
            "invalid_version",
        )
    return value


def _clean_firmware_code(code: str) -> str:
    if not isinstance(code, str):
        raise CatalogError(
            422,
            "Invalid firmware code",
            "code must be a string.",
            "invalid_firmware_code",
        )
    value = code.strip().upper()
    if not FIRMWARE_CODE_RE.fullmatch(value):
        raise CatalogError(
            422,
            "Invalid firmware code",
            "code must be exactly 6 alphanumeric characters (A-Z, 0-9).",
            "invalid_firmware_code",
        )
    return value


def create_hardware(
    session: Session,
    *,
    code: str,
    description: str | None = "",
    active: bool = True,
    now: datetime | None = None,
) -> Hardware:
    current = ensure_utc(now or utcnow())
    assert current is not None
    clean_code = _clean_code(code)
    clean_description = _clean_description(description)
    if session.scalar(select(Hardware).where(Hardware.code == clean_code)) is not None:
        raise CatalogError(
            409,
            "Hardware already exists",
            f"Hardware `{clean_code}` already exists.",
            "hardware_exists",
        )
    row = Hardware(
        id=uuid.uuid4(),
        code=clean_code,
        description=clean_description,
        active=bool(active),
        created_at=current,
        updated_at=current,
    )
    session.add(row)
    session.flush()
    return row


def update_hardware(
    session: Session,
    hardware: Hardware,
    *,
    description: str | None = None,
    active: bool | None = None,
    now: datetime | None = None,
) -> Hardware:
    """Update mutable hardware fields. The code is immutable once created."""
    current = ensure_utc(now or utcnow())
    assert current is not None
    if description is not None:
        hardware.description = _clean_description(description)
    if active is not None:
        hardware.active = bool(active)
    hardware.updated_at = current
    session.flush()
    return hardware


def create_firmware(
    session: Session,
    *,
    hardware_id: uuid.UUID,
    code: str,
    version: str,
    description: str | None = "",
    active: bool = True,
    now: datetime | None = None,
) -> Firmware:
    current = ensure_utc(now or utcnow())
    assert current is not None
    hardware = session.get(Hardware, hardware_id)
    if hardware is None:
        raise CatalogError(
            404,
            "Hardware not found",
            f"Hardware {hardware_id} was not found.",
            "hardware_not_found",
        )
    clean_code = _clean_firmware_code(code)
    clean_version = _clean_version(version)
    clean_description = _clean_description(description)
    existing = session.scalar(
        select(Firmware).where(
            Firmware.hardware_id == hardware_id, Firmware.version == clean_version
        )
    )
    if existing is not None:
        raise CatalogError(
            409,
            "Firmware already exists",
            f"Firmware `{clean_version}` already exists for hardware `{hardware.code}`.",
            "firmware_exists",
        )
    duplicate_code = session.scalar(select(Firmware).where(Firmware.code == clean_code))
    if duplicate_code is not None:
        raise CatalogError(
            409,
            "Firmware code already exists",
            f"Firmware code `{clean_code}` already exists.",
            "firmware_code_exists",
        )
    row = Firmware(
        id=uuid.uuid4(),
        hardware_id=hardware_id,
        code=clean_code,
        version=clean_version,
        description=clean_description,
        active=bool(active),
        created_at=current,
        updated_at=current,
    )
    session.add(row)
    session.flush()
    return row


def update_firmware(
    session: Session,
    firmware: Firmware,
    *,
    description: str | None = None,
    active: bool | None = None,
    now: datetime | None = None,
) -> Firmware:
    """Update mutable firmware fields. Code, hardware and version are immutable."""
    current = ensure_utc(now or utcnow())
    assert current is not None
    if description is not None:
        firmware.description = _clean_description(description)
    if active is not None:
        firmware.active = bool(active)
    firmware.updated_at = current
    session.flush()
    return firmware


def _count(session: Session, statement) -> int:
    return int(session.scalar(statement) or 0)


def _plural(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


def delete_hardware(session: Session, hardware: Hardware) -> None:
    """Delete an unreferenced hardware row; never cascade or orphan references."""
    firmware_count = _count(
        session,
        select(func.count()).select_from(Firmware).where(Firmware.hardware_id == hardware.id),
    )
    device_count = _count(
        session, select(func.count()).select_from(Device).where(Device.hardware == hardware.code)
    )
    descriptor_count = _count(
        session,
        select(func.count())
        .select_from(RobotFileVersion)
        .where(RobotFileVersion.hardware == hardware.code),
    )
    simulator_count = _count(
        session,
        select(func.count())
        .select_from(SimulatorDevice)
        .where(SimulatorDevice.hardware == hardware.code),
    )
    if firmware_count or device_count or descriptor_count or simulator_count:
        parts: list[str] = []
        if firmware_count:
            parts.append(_plural(firmware_count, "firmware", "firmware"))
        if device_count:
            parts.append(_plural(device_count, "dispositivo", "dispositivi"))
        elif descriptor_count:
            parts.append(_plural(descriptor_count, "descrittore", "descrittori"))
        elif simulator_count:
            parts.append(_plural(simulator_count, "dispositivo virtuale", "dispositivi virtuali"))
        suffix = (
            "Disattivalo invece di eliminarlo."
            if hardware.active
            else "È già disattivato: rimuovi prima i riferimenti."
        )
        detail = f"Hardware {hardware.code} è in uso da {' e '.join(parts)}. {suffix}"
        raise CatalogError(409, "Hardware in use", detail, "hardware_in_use")
    session.delete(hardware)
    session.flush()


def delete_firmware(session: Session, firmware: Firmware, hardware_code: str) -> None:
    """Delete an unreferenced firmware row; reject if devices/descriptors use it."""
    device_count = _count(
        session,
        select(func.count())
        .select_from(Device)
        .where(
            Device.hardware == hardware_code,
            Device.firmware_version == firmware.version,
        ),
    )
    descriptor_count = _count(
        session,
        select(func.count())
        .select_from(RobotFileVersion)
        .where(
            RobotFileVersion.hardware == hardware_code,
            RobotFileVersion.firmware_version == firmware.version,
        ),
    )
    simulator_count = _count(
        session,
        select(func.count())
        .select_from(SimulatorDevice)
        .where(
            SimulatorDevice.hardware == hardware_code,
            SimulatorDevice.firmware_version == firmware.version,
        ),
    )
    if device_count or descriptor_count or simulator_count:
        if device_count:
            refs = _plural(device_count, "dispositivo", "dispositivi")
        elif descriptor_count:
            refs = _plural(descriptor_count, "descrittore", "descrittori")
        else:
            refs = _plural(simulator_count, "dispositivo virtuale", "dispositivi virtuali")
        suffix = (
            "Disattivalo invece di eliminarlo."
            if firmware.active
            else "È già disattivato: rimuovi prima i riferimenti."
        )
        detail = f"Firmware {firmware.code} · {firmware.version} è in uso da {refs}. {suffix}"
        raise CatalogError(409, "Firmware in use", detail, "firmware_in_use")
    session.delete(firmware)
    session.flush()


def _state_for(session: Session, device: Device, now: datetime) -> DeviceState:
    state = session.get(DeviceState, device.id)
    if state is None:
        state = DeviceState(
            device_id=device.id,
            online=False,
            last_seen_at=None,
            last_heartbeat_at=None,
            contact_required_from=None,
            updated_at=now,
        )
        session.add(state)
    return state


def reconcile_device_compatibility(
    session: Session,
    *,
    now: datetime | None = None,
    actor: str | None = None,
    commit: bool = True,
) -> ReconcileResult:
    """Disable incompatible devices and restore ones auto-disabled previously."""
    current = ensure_utc(now or utcnow())
    assert current is not None
    session.flush()
    compatibility = active_compatibility_map(session)
    result = ReconcileResult()
    clean_actor = sanitize_principal(actor) if actor else None
    devices = session.scalars(select(Device)).all()
    for device in devices:
        compatible = is_compatible(device.hardware, device.firmware_version, compatibility)
        state = _state_for(session, device, current)
        if not compatible:
            if device.status != "disabled":
                device.status = "disabled"
                device.compatibility_disabled = True
                device.updated_at = current
                state.online = False
                state.contact_required_from = None
                state.updated_at = current
                result.disabled.append(str(device.id))
                logger.info(
                    "device disabled: hardware/firmware incompatible",
                    extra={
                        "event": "device_compatibility_disabled",
                        "device_id": str(device.id),
                        "hardware_uid": device.hardware_uid,
                        "hardware": device.hardware,
                        "firmware_version": device.firmware_version,
                        "actor": clean_actor,
                    },
                )
        elif device.compatibility_disabled:
            device.status = "active"
            device.compatibility_disabled = False
            device.updated_at = current
            state.online = False
            state.contact_required_from = current
            state.updated_at = current
            result.enabled.append(str(device.id))
            logger.info(
                "device enabled: hardware/firmware compatible",
                extra={
                    "event": "device_compatibility_enabled",
                    "device_id": str(device.id),
                    "hardware_uid": device.hardware_uid,
                    "hardware": device.hardware,
                    "firmware_version": device.firmware_version,
                    "actor": clean_actor,
                },
            )
    if commit:
        session.commit()
    return result


def natural_version_key(version: str) -> tuple[tuple[int, int | str], ...]:
    """Sort versions naturally (1.2.0 < 1.10.0) regardless of string width."""
    tokens = re.split(r"(\d+)", version.lower())
    return tuple((0, int(token)) if token.isdigit() else (1, token) for token in tokens if token)
