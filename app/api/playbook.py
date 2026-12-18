"""Simulator Playbook API: generate, store, view HTML and download PDF."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.errors import ProblemException
from app.api.schemas import SimulatorPlaybookRequest, SimulatorPlaybookResponse
from app.assistant.schemas import AssistantCircuit
from app.clock import Clock, ensure_utc
from app.config import Settings
from app.simulator.playbook_service import (
    PlaybookError,
    create_playbook,
    get_playbook,
    manifest_for_response,
)

router = APIRouter(prefix="/api/v1", tags=["simulator-playbook"])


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


def _raise_playbook_error(exc: PlaybookError) -> None:
    raise ProblemException(
        exc.status_code,
        exc.title,
        exc.detail,
        exc.code,
        extensions={"errors": exc.errors} if exc.errors else None,
    ) from exc


@router.post(
    "/simulator/playbook",
    response_model=SimulatorPlaybookResponse,
    status_code=201,
)
def post_simulator_playbook(
    body: SimulatorPlaybookRequest,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> SimulatorPlaybookResponse:
    try:
        circuit = AssistantCircuit.model_validate(
            {"components": body.components, "wires": body.wires}
        )
    except ValidationError as exc:
        errors = []
        for error in exc.errors()[:8]:
            location = ".".join(str(item) for item in error.get("loc", ())) or "circuit"
            errors.append(f"{location}: {error.get('msg', 'valore non valido')}")
        raise ProblemException(
            422,
            "Progetto non valido",
            "Il circuito inviato per il Playbook non è valido.",
            "playbook_invalid_project",
            extensions={"errors": errors},
        ) from exc
    circuit_payload = circuit.model_dump(by_alias=True, exclude_none=True)
    now = ensure_utc(clock())
    assert now is not None
    try:
        outcome = create_playbook(
            session,
            settings,
            name=body.name,
            hardware=body.hardware,
            firmware_version=body.firmware_version,
            language=body.language,
            code=body.code,
            components=circuit_payload["components"],
            wires=circuit_payload["wires"],
            simulator_device_id=body.simulator_device_id,
            now=now,
        )
    except PlaybookError as exc:
        session.rollback()
        _raise_playbook_error(exc)
    response.status_code = 201 if outcome.created else 200
    return SimulatorPlaybookResponse(**manifest_for_response(outcome.row, created=outcome.created))


@router.get(
    "/simulator/playbook/{playbook_id}",
    response_model=SimulatorPlaybookResponse,
)
def get_simulator_playbook(
    playbook_id: uuid.UUID,
    session: SessionDep,
) -> SimulatorPlaybookResponse:
    try:
        row = get_playbook(session, playbook_id)
    except PlaybookError as exc:
        _raise_playbook_error(exc)
    return SimulatorPlaybookResponse(**manifest_for_response(row))


@router.get("/simulator/playbook/{playbook_id}/view", response_class=HTMLResponse)
def get_simulator_playbook_view(
    playbook_id: uuid.UUID,
    session: SessionDep,
) -> HTMLResponse:
    try:
        row = get_playbook(session, playbook_id)
    except PlaybookError as exc:
        _raise_playbook_error(exc)
    return HTMLResponse(
        content=row.html_text,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            ),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Content-Language": "it",
        },
    )


@router.get("/simulator/playbook/{playbook_id}/pdf")
def get_simulator_playbook_pdf(
    playbook_id: uuid.UUID,
    session: SessionDep,
) -> Response:
    try:
        row = get_playbook(session, playbook_id)
    except PlaybookError as exc:
        _raise_playbook_error(exc)
    filename = str(
        row.manifest.get("pdf_filename") or f"playbook-{row.project_key}-r{row.revision}.pdf"
    )
    return Response(
        content=row.pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
