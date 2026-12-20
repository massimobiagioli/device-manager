"""Circuit simulator API: templates, compile, virtual devices and Flash."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.errors import ProblemException
from app.api.schemas import (
    SimulatorCompileRequest,
    SimulatorCompileResponse,
    SimulatorDeviceItem,
    SimulatorDeviceListResponse,
    SimulatorFlashRequest,
    SimulatorFlashResponse,
    SimulatorIngestRequest,
    SimulatorIngestResponse,
    SimulatorProjectPackageRequest,
    SimulatorPromoteRequest,
    SimulatorTemplateItem,
    SimulatorTemplateListResponse,
)
from app.clock import Clock, ensure_utc
from app.config import Settings
from app.firmware_package import (
    FirmwarePackageTemplateError,
    InvalidProjectPackage,
    PackageProject,
    build_project_package,
    export_root_name,
)
from app.identity import operator_identity
from app.simulator.compiler import CompileResult
from app.simulator.service import (
    SimulatorError,
    compile_project,
    device_view,
    flash_device,
    get_sim_device_view,
    ingest_virtual_message,
    list_sim_devices,
    list_simulator_templates,
    promote_device,
)
from app.simulator.templates import template_for_hardware

router = APIRouter(prefix="/api/v1", tags=["simulator"])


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


def _raise_simulator_error(exc: SimulatorError) -> None:
    extensions = {}
    if exc.diagnostics:
        extensions["diagnostics"] = exc.diagnostics
    raise ProblemException(
        exc.status_code,
        exc.title,
        exc.detail,
        exc.code,
        extensions=extensions or None,
    ) from exc


def _compile_response(result: CompileResult) -> SimulatorCompileResponse:
    return SimulatorCompileResponse(**result.to_dict())


@router.get("/simulator/templates", response_model=SimulatorTemplateListResponse)
def get_simulator_templates(session: SessionDep) -> SimulatorTemplateListResponse:
    items = [SimulatorTemplateItem(**item.to_dict()) for item in list_simulator_templates(session)]
    return SimulatorTemplateListResponse(items=items, total=len(items))


@router.post("/simulator/compile", response_model=SimulatorCompileResponse)
def post_simulator_compile(
    body: SimulatorCompileRequest,
    session: SessionDep,
    clock: ClockDep,
) -> SimulatorCompileResponse:
    now = ensure_utc(clock())
    assert now is not None
    try:
        result = compile_project(
            session,
            hardware=body.hardware,
            firmware_version=body.firmware_version,
            language=body.language,
            code=body.code,
            circuit=body.circuit,
            now=now,
        )
    except SimulatorError as exc:
        _raise_simulator_error(exc)
    return _compile_response(result)


@router.get("/simulator/devices", response_model=SimulatorDeviceListResponse)
def get_simulator_devices(
    session: SessionDep, settings: SettingsDep, clock: ClockDep
) -> SimulatorDeviceListResponse:
    items = [
        SimulatorDeviceItem(**item) for item in list_sim_devices(session, settings, now=clock())
    ]
    return SimulatorDeviceListResponse(items=items, total=len(items))


@router.post(
    "/simulator/devices",
    response_model=SimulatorDeviceItem,
    status_code=201,
)
def post_simulator_device(
    body: SimulatorPromoteRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> SimulatorDeviceItem:
    now = ensure_utc(clock())
    assert now is not None
    actor = operator_identity(request, settings)
    try:
        row = promote_device(
            session,
            settings,
            name=body.name,
            hardware_uid=body.hardware_uid,
            hardware=body.hardware,
            firmware_version=body.firmware_version,
            language=body.language,
            code=body.code,
            circuit=body.circuit,
            now=now,
            actor=actor,
        )
        view = device_view(session, row, settings, now)
    except SimulatorError as exc:
        session.rollback()
        _raise_simulator_error(exc)
    return SimulatorDeviceItem(**view)


@router.get("/simulator/devices/{sim_device_id}", response_model=SimulatorDeviceItem)
def get_simulator_device(
    sim_device_id: uuid.UUID,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> SimulatorDeviceItem:
    try:
        view = get_sim_device_view(session, sim_device_id, settings, now=clock())
    except SimulatorError as exc:
        _raise_simulator_error(exc)
    return SimulatorDeviceItem(**view)


@router.post(
    "/simulator/devices/{sim_device_id}/ingest",
    response_model=SimulatorIngestResponse,
)
def post_simulator_ingest(
    sim_device_id: uuid.UUID,
    body: SimulatorIngestRequest,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> SimulatorIngestResponse:
    now = ensure_utc(clock())
    assert now is not None
    try:
        outcome = ingest_virtual_message(
            session,
            settings,
            sim_device_id,
            kind=body.kind,
            channel=body.channel,
            payload=body.payload,
            command_id=body.command_id,
            status=body.status,
            reason=body.reason,
            result=body.result,
            error=body.error,
            now=now,
        )
    except SimulatorError as exc:
        session.rollback()
        _raise_simulator_error(exc)
    return SimulatorIngestResponse(**outcome)


@router.post(
    "/simulator/devices/{sim_device_id}/flash",
    response_model=SimulatorFlashResponse,
)
def post_simulator_flash(
    sim_device_id: uuid.UUID,
    body: SimulatorFlashRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> SimulatorFlashResponse:
    now = ensure_utc(clock())
    assert now is not None
    actor = operator_identity(request, settings)
    try:
        row, compiled = flash_device(
            session,
            settings,
            sim_device_id,
            language=body.language,
            code=body.code,
            circuit=body.circuit,
            now=now,
            actor=actor,
        )
        view = device_view(session, row, settings, now)
    except SimulatorError as exc:
        session.rollback()
        _raise_simulator_error(exc)
    return SimulatorFlashResponse(
        device=SimulatorDeviceItem(**view),
        compile=_compile_response(compiled),
    )


@router.post("/simulator/project-package")
def post_simulator_project_package(
    body: SimulatorProjectPackageRequest,
    session: SessionDep,
) -> Response:
    """Export the simulator project as the shared firmware project package.

    Same ZIP layout and harness as the Firmware catalog "Scarica Boilerplate";
    see ``app.firmware_package``.
    """
    hardware = body.hardware.strip()
    firmware_version = body.firmware_version.strip()
    template = template_for_hardware(session, hardware, firmware_version)
    if template is None or not template.firmware_code:
        raise ProblemException(
            422,
            "Template firmware non disponibile",
            f"Nessun firmware attivo nel catalogo per {hardware} {firmware_version}: "
            "impossibile esportare il progetto.",
            "project_template_unavailable",
        )
    name = body.name.strip() or "Progetto simulatore"
    root = export_root_name(name)
    project = PackageProject(
        name=name,
        hardware=hardware,
        firmware_version=firmware_version,
        firmware_code=template.firmware_code,
        virtual_device_id=(body.virtual_device_id or "").strip() or None,
        components=body.components,
        wires=body.wires,
    )
    try:
        archive = build_project_package(
            project,
            files=body.files,
            robotfile_yaml=body.robotfile_yaml,
            root=root,
            source="simulator",
        )
    except InvalidProjectPackage as exc:
        raise ProblemException(422, "Progetto non esportabile", exc.message, exc.code) from exc
    except FirmwarePackageTemplateError as exc:
        raise ProblemException(
            500,
            "Template progetto non disponibile",
            "Il template del pacchetto firmware non è disponibile sul server.",
            "project_package_template_unavailable",
        ) from exc
    return Response(
        content=archive,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{root}.zip"',
            "Cache-Control": "no-store",
        },
    )
