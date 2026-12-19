"""Circuit simulator service: templates, virtual devices, ingress and Flash."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.catalog.service import active_compatibility_map, firmware_code_for, is_compatible
from app.channels.service import ingest_channel_data
from app.clock import ensure_utc, utcnow
from app.commands.service import apply_command_ack, apply_command_result
from app.config import Settings
from app.identity import sanitize_principal
from app.logging import get_logger
from app.messaging.envelope import Envelope
from app.persistence.models import (
    Device,
    DeviceState,
    RobotFileVersion,
    SimulatorDevice,
)
from app.registry.service import enroll, heartbeat
from app.simulator.compatibility import (
    CompatibilityResult,
    validate_project_compatibility,
)
from app.simulator.compiler import (
    CompileDiagnostic,
    CompileResult,
    compile_firmware,
    validate_language,
)
from app.simulator.templates import (
    FirmwareTemplate,
    list_templates,
    template_for_hardware,
)
from app.state.service import compute_online, heartbeat_interval_for

logger = get_logger(__name__)

MAX_CIRCUIT_JSON_BYTES = 200_000
MAX_NAME_LENGTH = 128
DEVICE_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class SimulatorError(Exception):
    def __init__(
        self,
        status_code: int,
        title: str,
        detail: str,
        code: str,
        *,
        diagnostics: list[dict[str, object]] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.code = code
        self.diagnostics = diagnostics or []


def _now(now: datetime | None = None) -> datetime:
    current = ensure_utc(now or utcnow())
    assert current is not None
    return current


def _template_or_error(session: Session, hardware: str, firmware_version: str) -> FirmwareTemplate:
    template = template_for_hardware(session, hardware, firmware_version)
    if template is None:
        raise SimulatorError(
            422,
            "Template non disponibile",
            "Hardware o firmware non sono attivi nel catalogo per il simulatore.",
            "template_unavailable",
        )
    return template


def _clean_name(name: str) -> str:
    value = name.strip() if isinstance(name, str) else ""
    if not value or len(value) > MAX_NAME_LENGTH:
        raise SimulatorError(
            422,
            "Nome dispositivo non valido",
            f"Il nome deve avere tra 1 e {MAX_NAME_LENGTH} caratteri.",
            "invalid_name",
        )
    return value


def _clean_hardware_uid(hardware_uid: str | None) -> str:
    value = hardware_uid.strip() if isinstance(hardware_uid, str) else ""
    if not value:
        return f"sim-{uuid.uuid4().hex[:12]}"
    if DEVICE_CODE_RE.fullmatch(value) is None:
        raise SimulatorError(
            422,
            "Codice dispositivo non valido",
            "Il codice dispositivo deve avere 8–64 caratteri tra lettere, numeri, - e _.",
            "invalid_device_code",
        )
    return value


def _normalize_circuit(circuit: dict[str, Any] | None) -> dict[str, Any]:
    value = dict(circuit or {})
    try:
        serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise SimulatorError(
            422,
            "Circuito non valido",
            "Il circuito non è serializzabile come JSON.",
            "invalid_circuit",
        ) from exc
    if len(serialized.encode("utf-8")) > MAX_CIRCUIT_JSON_BYTES:
        raise SimulatorError(
            422,
            "Circuito troppo grande",
            f"Il circuito supera il limite di {MAX_CIRCUIT_JSON_BYTES} byte.",
            "invalid_circuit",
        )
    return value


def list_simulator_templates(session: Session) -> list[FirmwareTemplate]:
    return list_templates(session)


def _compile_project_details(
    session: Session,
    *,
    hardware: str,
    firmware_version: str,
    language: str | None,
    code: str,
    circuit: dict[str, Any] | None,
    now: datetime | None = None,
    require_circuit: bool = False,
) -> tuple[CompileResult, CompatibilityResult]:
    template = _template_or_error(session, hardware, firmware_version)
    resolved_language = language or template.language
    compiled = compile_firmware(
        hardware=hardware,
        firmware_version=firmware_version,
        language=resolved_language,
        code=code,
        now=now,
    )
    if not compiled.success:
        return compiled, CompatibilityResult(language=compiled.language)
    compatibility = validate_project_compatibility(
        hardware=hardware,
        firmware_version=firmware_version,
        language=resolved_language,
        code=code,
        circuit=circuit,
        require_circuit=require_circuit,
    )
    if compatibility.errors:
        diagnostics = [
            CompileDiagnostic(line=1, column=1, severity="error", message=message)
            for message in compatibility.errors
        ]
        return (
            CompileResult(
                success=False,
                language=compiled.language,
                diagnostics=diagnostics,
                size_bytes=compiled.size_bytes,
                compiler=compiled.compiler,
                simulated=compiled.simulated,
                compiled_at=compiled.compiled_at,
            ),
            compatibility,
        )
    return compiled, compatibility


def compile_project(
    session: Session,
    *,
    hardware: str,
    firmware_version: str,
    language: str | None,
    code: str,
    circuit: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> CompileResult:
    result, _ = _compile_project_details(
        session,
        hardware=hardware,
        firmware_version=firmware_version,
        language=language,
        code=code,
        circuit=circuit,
        now=now,
        require_circuit=True,
    )
    return result


def _compile_or_error(
    session: Session,
    *,
    hardware: str,
    firmware_version: str,
    language: str | None,
    code: str,
    circuit: dict[str, Any] | None,
    now: datetime | None,
    require_circuit: bool,
) -> tuple[CompileResult, CompatibilityResult]:
    result, compatibility = _compile_project_details(
        session,
        hardware=hardware,
        firmware_version=firmware_version,
        language=language,
        code=code,
        circuit=circuit,
        now=now,
        require_circuit=require_circuit,
    )
    if not result.success:
        diagnostics = [item.to_dict() for item in result.diagnostics]
        first = diagnostics[0]["message"] if diagnostics else "Errore di compilazione"
        raise SimulatorError(
            422,
            "Progetto non compatibile",
            f"Il progetto non è valido: {first}",
            "compile_failed",
            diagnostics=diagnostics,
        )
    return result, compatibility


def _envelope(
    *,
    message_type: str,
    device_id: uuid.UUID | None,
    payload: dict[str, Any],
    topic: str,
    now: datetime,
    channel: str | None = None,
) -> Envelope:
    return Envelope(
        spec_version="1",
        message_id=uuid.uuid4(),
        type=message_type,
        device_id=device_id,
        channel=channel,
        sent_at=now,
        payload=payload,
        topic=topic,
        raw_size=0,
        device_token=None,
    )


def _send_heartbeat(
    session: Session,
    settings: Settings,
    device_id: uuid.UUID,
    firmware_version: str,
    now: datetime,
    *,
    commit: bool = True,
):
    envelope = _envelope(
        message_type="heartbeat",
        device_id=device_id,
        payload={"uptime_s": 0, "firmware_version": firmware_version},
        topic=f"dm/v1/{device_id}/up/heartbeat",
        now=now,
    )
    return heartbeat(session, envelope, settings, now=now, trusted=True, commit=commit)


def promote_device(
    session: Session,
    settings: Settings,
    *,
    name: str,
    hardware: str,
    firmware_version: str,
    language: str | None,
    code: str,
    circuit: dict[str, Any] | None,
    hardware_uid: str | None = None,
    now: datetime | None = None,
    actor: str | None = None,
) -> SimulatorDevice:
    current = _now(now)
    clean_name = _clean_name(name)
    device_code = _clean_hardware_uid(hardware_uid)
    existing = session.scalar(select(Device).where(Device.hardware_uid == device_code))
    if existing is not None:
        raise SimulatorError(
            409,
            "Codice dispositivo già in uso",
            "Esiste già un dispositivo con questo codice.",
            "device_code_conflict",
        )
    template = _template_or_error(session, hardware, firmware_version)
    resolved_language = language or template.language
    if validate_language(resolved_language) is None:
        raise SimulatorError(
            422,
            "Linguaggio firmware non supportato",
            "Tutti i progetti devono essere C11 bare-metal (`c`), non Arduino/C++ o "
            "MicroPython. Seleziona un template C bare-metal o rigeneralo.",
            "invalid_language",
        )
    clean_circuit = _normalize_circuit(circuit)
    compiled, compatibility = _compile_or_error(
        session,
        hardware=hardware,
        firmware_version=firmware_version,
        language=resolved_language,
        code=code,
        circuit=clean_circuit,
        now=current,
        require_circuit=True,
    )
    if compatibility.robotfile is None:
        raise SimulatorError(
            422,
            "RobotFile statico mancante",
            "Il progetto C bare-metal deve definire la costante statica ROBOTFILE_YAML.",
            "compile_failed",
        )
    enroll_envelope = _envelope(
        message_type="enroll",
        device_id=None,
        payload={
            "hardware_uid": device_code,
            "name": clean_name,
            "robotfile": compatibility.robotfile.source,
        },
        topic="dm/v1/enroll",
        now=current,
    )
    row: SimulatorDevice | None = None
    try:
        result = enroll(
            session,
            enroll_envelope,
            settings,
            now=current,
            commit=False,
            is_virtual=True,
        )
        if result.status != "accepted" or result.device_id is None:
            existing = session.scalar(select(Device).where(Device.hardware_uid == device_code))
            session.rollback()
            if existing is not None or (
                result.error and result.error.get("code") == "already_enrolled"
            ):
                raise SimulatorError(
                    409,
                    "Codice dispositivo già in uso",
                    "Esiste già un dispositivo con questo codice.",
                    "device_code_conflict",
                )
            raise SimulatorError(
                422,
                "Promozione virtual device non riuscita",
                "Il dispositivo virtuale non è stato registrato.",
                "promotion_failed",
            )
        heartbeat_result = _send_heartbeat(
            session, settings, result.device_id, firmware_version, current, commit=False
        )
        if heartbeat_result.status != "accepted":
            logger.warning(
                "simulator initial heartbeat rejected",
                extra={"event": "simulator_heartbeat_rejected", "device_id": str(result.device_id)},
            )
        row = SimulatorDevice(
            id=uuid.uuid4(),
            device_id=result.device_id,
            hardware=hardware,
            firmware_version=firmware_version,
            language=resolved_language,
            code=code,
            circuit=clean_circuit,
            compiled_checksum=compiled.checksum,
            compiled_size_bytes=compiled.size_bytes,
            created_at=current,
            updated_at=current,
        )
        session.add(row)
        session.commit()
    except SimulatorError:
        session.rollback()
        raise
    except IntegrityError as exc:
        session.rollback()
        duplicate = session.scalar(select(Device).where(Device.hardware_uid == device_code))
        if duplicate is not None:
            raise SimulatorError(
                409,
                "Codice dispositivo già in uso",
                "Esiste già un dispositivo con questo codice.",
                "device_code_conflict",
            ) from exc
        raise SimulatorError(
            422,
            "Promozione virtual device non riuscita",
            "Il dispositivo virtuale non è stato registrato.",
            "promotion_failed",
        ) from exc
    except Exception as exc:
        session.rollback()
        logger.exception(
            "simulator device promotion failed",
            extra={"event": "simulator_device_promotion_failed", "hardware_uid": device_code},
        )
        raise SimulatorError(
            422,
            "Promozione virtual device non riuscita",
            "Il dispositivo virtuale non è stato registrato.",
            "promotion_failed",
        ) from exc
    assert row is not None
    logger.info(
        "simulator device promoted",
        extra={
            "event": "simulator_device_promoted",
            "simulator_device_id": str(row.id),
            "device_id": str(row.device_id),
            "hardware": hardware,
            "firmware_version": firmware_version,
            "hardware_uid": device_code,
            "is_virtual": True,
            "actor": sanitize_principal(actor),
        },
    )
    return row


def _get_sim_device(session: Session, sim_device_id: uuid.UUID) -> SimulatorDevice:
    row = session.get(SimulatorDevice, sim_device_id)
    if row is None:
        raise SimulatorError(
            404,
            "Virtual device non trovato",
            f"Il virtual device {sim_device_id} non esiste.",
            "simulator_device_not_found",
        )
    return row


def flash_device(
    session: Session,
    settings: Settings,
    sim_device_id: uuid.UUID,
    *,
    language: str | None,
    code: str,
    circuit: dict[str, Any] | None,
    now: datetime | None = None,
    actor: str | None = None,
) -> tuple[SimulatorDevice, CompileResult]:
    current = _now(now)
    row = _get_sim_device(session, sim_device_id)
    template = _template_or_error(session, row.hardware, row.firmware_version)
    resolved_language = language or row.language or template.language
    if validate_language(resolved_language) is None:
        raise SimulatorError(
            422,
            "Linguaggio firmware non supportato",
            "Tutti i progetti devono essere C11 bare-metal (`c`), non Arduino/C++ o "
            "MicroPython. Seleziona un template C bare-metal o rigeneralo.",
            "invalid_language",
        )
    effective_circuit = _normalize_circuit(circuit if circuit is not None else row.circuit)
    compiled, compatibility = _compile_or_error(
        session,
        hardware=row.hardware,
        firmware_version=row.firmware_version,
        language=resolved_language,
        code=code,
        circuit=effective_circuit,
        now=current,
        require_circuit=True,
    )
    if compatibility.robotfile is None:
        raise SimulatorError(
            422,
            "RobotFile statico mancante",
            "Il progetto C bare-metal deve definire la costante statica ROBOTFILE_YAML.",
            "compile_failed",
        )
    device = session.get(Device, row.device_id)
    active_descriptor = (
        session.get(RobotFileVersion, device.active_descriptor_id)
        if device is not None and device.active_descriptor_id is not None
        else None
    )
    if (
        active_descriptor is None
        or active_descriptor.content_hash != compatibility.robotfile.robotfile.content_hash
    ):
        raise SimulatorError(
            422,
            "RobotFile statico diverso dal device",
            "Il RobotFile statico nel progetto è diverso da quello registrato per il "
            "virtual device: promuovi un nuovo virtual device con il progetto aggiornato.",
            "robotfile_mismatch",
        )
    row.circuit = effective_circuit
    row.language = resolved_language
    row.code = code
    row.compiled_checksum = compiled.checksum
    row.compiled_size_bytes = compiled.size_bytes
    row.flashed_checksum = compiled.checksum
    row.flashed_at = current
    row.updated_at = current
    session.commit()
    _send_heartbeat(session, settings, row.device_id, row.firmware_version, current)
    logger.info(
        "simulator device flashed",
        extra={
            "event": "simulator_device_flashed",
            "simulator_device_id": str(row.id),
            "device_id": str(row.device_id),
            "checksum": compiled.checksum,
            "size_bytes": compiled.size_bytes,
            "actor": sanitize_principal(actor),
        },
    )
    return row, compiled


def ingest_virtual_message(
    session: Session,
    settings: Settings,
    sim_device_id: uuid.UUID,
    *,
    kind: str,
    channel: str | None = None,
    payload: dict[str, Any] | None = None,
    command_id: uuid.UUID | None = None,
    status: str | None = None,
    reason: str | None = None,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = _now(now)
    row = _get_sim_device(session, sim_device_id)
    device = session.get(Device, row.device_id)
    if device is None:
        raise SimulatorError(
            404,
            "Dispositivo non trovato",
            "Il dispositivo del virtual device non esiste più.",
            "device_not_found",
        )
    data = dict(payload or {})
    envelope: Envelope
    if kind == "heartbeat":
        uptime = data.get("uptime_s", 0)
        firmware = data.get("firmware_version", row.firmware_version)
        if not isinstance(uptime, int) or isinstance(uptime, bool) or uptime < 0:
            raise SimulatorError(
                422,
                "Payload non valido",
                "`uptime_s` deve essere un intero non negativo.",
                "invalid_request",
            )
        if not isinstance(firmware, str) or not (1 <= len(firmware) <= 64):
            raise SimulatorError(
                422, "Payload non valido", "`firmware_version` non è valida.", "invalid_request"
            )
        envelope = _envelope(
            message_type="heartbeat",
            device_id=row.device_id,
            payload={"uptime_s": uptime, "firmware_version": firmware},
            topic=f"dm/v1/{row.device_id}/up/heartbeat",
            now=current,
        )
        outcome = heartbeat(session, envelope, settings, now=current, trusted=True)
        return {
            "kind": kind,
            "message_id": str(envelope.message_id),
            "status": outcome.status,
            "outcome": outcome.outcome,
            "device_id": str(row.device_id),
            "error": outcome.error,
        }
    if kind == "channel_data":
        if not channel or not isinstance(channel, str):
            raise SimulatorError(
                422, "Payload non valido", "Il canale è obbligatorio.", "invalid_request"
            )
        envelope = _envelope(
            message_type="channel_data",
            device_id=row.device_id,
            channel=channel,
            payload=data,
            topic=f"dm/v1/{row.device_id}/up/channel/{channel}",
            now=current,
        )
        channel_outcome = ingest_channel_data(
            session, envelope, settings, now=current, trusted=True
        )
        return {
            "kind": kind,
            "message_id": str(envelope.message_id),
            "status": channel_outcome.status,
            "outcome": channel_outcome.outcome,
            "device_id": str(row.device_id),
            "error": channel_outcome.error,
        }
    if kind in ("command_ack", "command_result"):
        if command_id is None:
            raise SimulatorError(
                422, "Payload non valido", "`command_id` è obbligatorio.", "invalid_request"
            )
        if kind == "command_ack":
            if status not in ("accepted", "rejected"):
                raise SimulatorError(
                    422,
                    "Payload non valido",
                    "`status` deve essere accepted oppure rejected.",
                    "invalid_request",
                )
            event_payload: dict[str, Any] = {"command_id": str(command_id), "status": status}
            if reason:
                event_payload["reason"] = reason
            envelope = _envelope(
                message_type="command_ack",
                device_id=row.device_id,
                payload=event_payload,
                topic=f"dm/v1/{row.device_id}/up/command-ack",
                now=current,
            )
            event_outcome = apply_command_ack(
                session, envelope, settings, now=current, trusted=True
            )
        else:
            if status not in ("succeeded", "failed"):
                raise SimulatorError(
                    422,
                    "Payload non valido",
                    "`status` deve essere succeeded oppure failed.",
                    "invalid_request",
                )
            result_payload: dict[str, Any] = {
                "command_id": str(command_id),
                "status": status,
            }
            if result is not None:
                result_payload["result"] = result
            if error:
                result_payload["error"] = error
            envelope = _envelope(
                message_type="command_result",
                device_id=row.device_id,
                payload=result_payload,
                topic=f"dm/v1/{row.device_id}/up/command-result",
                now=current,
            )
            event_outcome = apply_command_result(
                session, envelope, settings, now=current, trusted=True
            )
        return {
            "kind": kind,
            "message_id": str(envelope.message_id),
            "status": event_outcome.status,
            "outcome": event_outcome.outcome,
            "device_id": str(row.device_id),
            "command_id": str(event_outcome.command_id) if event_outcome.command_id else None,
            "command_status": event_outcome.command_status,
            "late": event_outcome.late,
            "error": event_outcome.error,
        }
    raise SimulatorError(
        422,
        "Tipo messaggio non valido",
        f"Tipo simulator non supportato: {kind}",
        "invalid_request",
    )


def device_view(
    session: Session, row: SimulatorDevice, settings: Settings, now: datetime
) -> dict[str, Any]:
    device = session.get(Device, row.device_id)
    if device is None:
        raise SimulatorError(
            404,
            "Dispositivo non trovato",
            "Il dispositivo del virtual device non esiste.",
            "device_not_found",
        )
    state = session.get(DeviceState, row.device_id)
    interval = heartbeat_interval_for(session, device)
    online = compute_online(
        device_status=device.status,
        last_seen_at=(state.last_seen_at if state else None) or device.last_seen_at,
        heartbeat_interval_s=interval,
        settings=settings,
        now=now,
        contact_required_from=state.contact_required_from if state else None,
    )
    compatibility = active_compatibility_map(session)
    return {
        "id": row.id,
        "device_id": row.device_id,
        "name": device.name,
        "hardware_uid": device.hardware_uid,
        "hardware": row.hardware,
        "firmware_version": row.firmware_version,
        "firmware_code": firmware_code_for(session, row.hardware, row.firmware_version),
        "is_virtual": True,
        "language": row.language,
        "code": row.code,
        "circuit": row.circuit,
        "compiled_checksum": row.compiled_checksum,
        "compiled_size_bytes": row.compiled_size_bytes,
        "flashed_checksum": row.flashed_checksum,
        "flashed_at": row.flashed_at,
        "status": device.status,
        "online": online,
        "compatible": is_compatible(device.hardware, device.firmware_version, compatibility),
        "last_seen_at": (state.last_seen_at if state else None) or device.last_seen_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def list_sim_devices(
    session: Session, settings: Settings, now: datetime | None = None
) -> list[dict[str, Any]]:
    current = _now(now)
    rows = session.scalars(
        select(SimulatorDevice).order_by(SimulatorDevice.created_at.desc())
    ).all()
    return [device_view(session, row, settings, current) for row in rows]


def get_sim_device_view(
    session: Session, sim_device_id: uuid.UUID, settings: Settings, now: datetime | None = None
) -> dict[str, Any]:
    row = _get_sim_device(session, sim_device_id)
    return device_view(session, row, settings, _now(now))
