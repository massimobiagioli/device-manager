"""Hardware and firmware catalog management API."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.errors import ProblemException
from app.api.schemas import (
    FirmwareCreateRequest,
    FirmwareItem,
    FirmwareListResponse,
    FirmwareUpdateRequest,
    HardwareCreateRequest,
    HardwareItem,
    HardwareListResponse,
    HardwareUpdateRequest,
)
from app.catalog.service import (
    CatalogError,
    create_firmware,
    create_hardware,
    delete_firmware,
    delete_hardware,
    natural_version_key,
    reconcile_device_compatibility,
    update_firmware,
    update_hardware,
)
from app.clock import Clock, ensure_utc
from app.config import Settings
from app.identity import operator_identity
from app.logging import get_logger
from app.persistence.models import Firmware, Hardware

router = APIRouter(prefix="/api/v1", tags=["catalog"])
logger = get_logger(__name__)


def get_session(request: Request):
    session_factory = request.app.state.session_factory
    with session_factory() as session:
        yield session


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_clock(request: Request) -> Clock:
    return request.app.state.clock


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
ClockDep = Annotated[Clock, Depends(get_clock)]


def _raise_problem(exc: CatalogError) -> None:
    raise ProblemException(
        exc.status_code,
        exc.title,
        exc.detail,
        exc.code,
    ) from exc


def _firmware_item(row: Firmware, hardware_code: str) -> FirmwareItem:
    return FirmwareItem(
        id=row.id,
        hardware_id=row.hardware_id,
        hardware_code=hardware_code,
        code=row.code,
        version=row.version,
        description=row.description,
        active=row.active,
    )


@router.get("/hardware", response_model=HardwareListResponse)
def list_hardware(
    session: SessionDep,
    active: bool | None = None,
) -> HardwareListResponse:
    statement = select(Hardware)
    if active is not None:
        statement = statement.where(Hardware.active == active)
    rows = session.scalars(statement.order_by(Hardware.code.asc())).all()
    items = [HardwareItem.model_validate(row) for row in rows]
    return HardwareListResponse(items=items, total=len(items))


@router.post("/hardware", response_model=HardwareItem, status_code=201)
def post_hardware(
    body: HardwareCreateRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> HardwareItem:
    now = ensure_utc(clock())
    assert now is not None
    actor = operator_identity(request, settings)
    try:
        row = create_hardware(
            session,
            code=body.code,
            description=body.description,
            active=body.active,
            now=now,
        )
        reconcile_device_compatibility(session, now=now, actor=actor, commit=True)
    except CatalogError as exc:
        session.rollback()
        _raise_problem(exc)
    except IntegrityError as exc:
        session.rollback()
        raise ProblemException(
            409,
            "Hardware already exists",
            f"Hardware `{body.code.strip()}` already exists.",
            "hardware_exists",
        ) from exc
    logger.info(
        "hardware catalog row created",
        extra={
            "event": "hardware_created",
            "hardware_id": str(row.id),
            "code": row.code,
            "active": row.active,
            "actor": actor,
        },
    )
    return HardwareItem.model_validate(row)


@router.patch("/hardware/{hardware_id}", response_model=HardwareItem)
def patch_hardware(
    hardware_id: uuid.UUID,
    body: HardwareUpdateRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> HardwareItem:
    now = ensure_utc(clock())
    assert now is not None
    actor = operator_identity(request, settings)
    row = session.get(Hardware, hardware_id)
    if row is None:
        raise ProblemException(
            404,
            "Hardware not found",
            f"Hardware {hardware_id} was not found.",
            "hardware_not_found",
        )
    try:
        row = update_hardware(
            session,
            row,
            description=body.description,
            active=body.active,
            now=now,
        )
        reconcile_device_compatibility(session, now=now, actor=actor, commit=True)
    except CatalogError as exc:
        session.rollback()
        _raise_problem(exc)
    except IntegrityError as exc:
        session.rollback()
        raise ProblemException(
            409,
            "Hardware already exists",
            "Hardware code already exists.",
            "hardware_exists",
        ) from exc
    logger.info(
        "hardware catalog row updated",
        extra={
            "event": "hardware_updated",
            "hardware_id": str(row.id),
            "code": row.code,
            "active": row.active,
            "actor": actor,
        },
    )
    return HardwareItem.model_validate(row)


@router.delete("/hardware/{hardware_id}", status_code=204)
def remove_hardware(
    hardware_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> Response:
    now = ensure_utc(clock())
    assert now is not None
    actor = operator_identity(request, settings)
    row = session.get(Hardware, hardware_id)
    if row is None:
        raise ProblemException(
            404,
            "Hardware not found",
            f"Hardware {hardware_id} was not found.",
            "hardware_not_found",
        )
    try:
        delete_hardware(session, row)
        session.commit()
    except CatalogError as exc:
        session.rollback()
        _raise_problem(exc)
    logger.info(
        "hardware catalog row deleted",
        extra={
            "event": "hardware_deleted",
            "hardware_id": str(hardware_id),
            "actor": actor,
        },
    )
    return Response(status_code=204)


@router.get("/firmware", response_model=FirmwareListResponse)
def list_firmware(
    session: SessionDep,
    hardware_id: uuid.UUID | None = None,
    active: bool | None = None,
) -> FirmwareListResponse:
    statement = select(Firmware, Hardware.code).join(Hardware, Firmware.hardware_id == Hardware.id)
    if hardware_id is not None:
        statement = statement.where(Firmware.hardware_id == hardware_id)
    if active is not None:
        statement = statement.where(Firmware.active == active)
    rows = session.execute(statement.order_by(Hardware.code.asc())).all()
    rows = sorted(rows, key=lambda pair: (pair[1], natural_version_key(pair[0].version)))
    items = [_firmware_item(firmware, hardware_code) for firmware, hardware_code in rows]
    return FirmwareListResponse(items=items, total=len(items))


@router.post("/firmware", response_model=FirmwareItem, status_code=201)
def post_firmware(
    body: FirmwareCreateRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> FirmwareItem:
    now = ensure_utc(clock())
    assert now is not None
    actor = operator_identity(request, settings)
    try:
        row = create_firmware(
            session,
            hardware_id=body.hardware_id,
            code=body.code,
            version=body.version,
            description=body.description,
            active=body.active,
            now=now,
        )
        reconcile_device_compatibility(session, now=now, actor=actor, commit=True)
    except CatalogError as exc:
        session.rollback()
        _raise_problem(exc)
    except IntegrityError as exc:
        session.rollback()
        raise ProblemException(
            409,
            "Firmware already exists",
            "Firmware code or version already exists.",
            "firmware_exists",
        ) from exc
    hardware = session.get(Hardware, row.hardware_id)
    assert hardware is not None
    logger.info(
        "firmware catalog row created",
        extra={
            "event": "firmware_created",
            "firmware_id": str(row.id),
            "hardware_id": str(row.hardware_id),
            "code": row.code,
            "version": row.version,
            "active": row.active,
            "actor": actor,
        },
    )
    return _firmware_item(row, hardware.code)


@router.patch("/firmware/{firmware_id}", response_model=FirmwareItem)
def patch_firmware(
    firmware_id: uuid.UUID,
    body: FirmwareUpdateRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> FirmwareItem:
    now = ensure_utc(clock())
    assert now is not None
    actor = operator_identity(request, settings)
    row = session.get(Firmware, firmware_id)
    if row is None:
        raise ProblemException(
            404,
            "Firmware not found",
            f"Firmware {firmware_id} was not found.",
            "firmware_not_found",
        )
    try:
        row = update_firmware(
            session,
            row,
            description=body.description,
            active=body.active,
            now=now,
        )
        reconcile_device_compatibility(session, now=now, actor=actor, commit=True)
    except CatalogError as exc:
        session.rollback()
        _raise_problem(exc)
    except IntegrityError as exc:
        session.rollback()
        raise ProblemException(
            409,
            "Firmware already exists",
            "Firmware version already exists for this hardware.",
            "firmware_exists",
        ) from exc
    hardware = session.get(Hardware, row.hardware_id)
    assert hardware is not None
    logger.info(
        "firmware catalog row updated",
        extra={
            "event": "firmware_updated",
            "firmware_id": str(row.id),
            "hardware_id": str(row.hardware_id),
            "code": row.code,
            "version": row.version,
            "active": row.active,
            "actor": actor,
        },
    )
    return _firmware_item(row, hardware.code)


@router.delete("/firmware/{firmware_id}", status_code=204)
def remove_firmware(
    firmware_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> Response:
    now = ensure_utc(clock())
    assert now is not None
    actor = operator_identity(request, settings)
    row = session.get(Firmware, firmware_id)
    if row is None:
        raise ProblemException(
            404,
            "Firmware not found",
            f"Firmware {firmware_id} was not found.",
            "firmware_not_found",
        )
    hardware = session.get(Hardware, row.hardware_id)
    assert hardware is not None
    hardware_code = hardware.code
    firmware_hardware_id = row.hardware_id
    try:
        delete_firmware(session, row, hardware_code)
        session.commit()
    except CatalogError as exc:
        session.rollback()
        _raise_problem(exc)
    logger.info(
        "firmware catalog row deleted",
        extra={
            "event": "firmware_deleted",
            "firmware_id": str(firmware_id),
            "hardware_id": str(firmware_hardware_id),
            "actor": actor,
        },
    )
    return Response(status_code=204)


@router.get("/firmware/{firmware_id}/boilerplate")
def get_firmware_boilerplate(
    firmware_id: uuid.UUID,
    session: SessionDep,
) -> Response:
    row = session.get(Firmware, firmware_id)
    if row is None:
        raise ProblemException(
            404,
            "Firmware not found",
            f"Firmware {firmware_id} was not found.",
            "firmware_not_found",
        )
    hardware = session.get(Hardware, row.hardware_id)
    if hardware is None:
        raise ProblemException(
            404,
            "Hardware not found",
            f"Hardware {row.hardware_id} was not found.",
            "hardware_not_found",
        )
    from app.catalog.boilerplate import BoilerplateTemplateError, build_firmware_boilerplate_zip

    try:
        archive, filename = build_firmware_boilerplate_zip(
            hardware_code=hardware.code,
            firmware_code=row.code,
            firmware_version=row.version,
        )
    except BoilerplateTemplateError as exc:
        raise ProblemException(
            500,
            "Boilerplate template unavailable",
            "Il template del Boilerplate firmware non è disponibile sul server.",
            "boilerplate_template_unavailable",
        ) from exc
    safe_filename = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in filename)
    return Response(
        content=archive,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
            "Cache-Control": "no-store",
        },
    )
