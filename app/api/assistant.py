"""Embedded AI circuit assistant API (PydanticAI + DeepSeek)."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.errors import ProblemException
from app.assistant.attachments import AttachmentError, extract_upload
from app.assistant.schemas import (
    AssistantProjectInput,
    AssistantProposalResponse,
    AssistantStatusResponse,
)
from app.assistant.service import (
    AssistantError,
    assistant_status,
    run_assistant_proposal,
)
from app.clock import Clock, ensure_utc
from app.config import Settings

router = APIRouter(prefix="/api/v1", tags=["simulator-assistant"])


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


@router.get("/simulator/assistant/status", response_model=AssistantStatusResponse)
def get_assistant_status(
    request: Request,
    settings: SettingsDep,
) -> AssistantStatusResponse:
    return assistant_status(
        settings,
        injected_model=getattr(request.app.state, "assistant_model", None),
    )


@router.post("/simulator/assistant/propose", response_model=AssistantProposalResponse)
def post_assistant_propose(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    prompt: Annotated[str, Form()] = "",
    project: Annotated[str, Form()] = "",
    file: Annotated[list[UploadFile] | None, File()] = None,
) -> AssistantProposalResponse:
    try:
        raw_project = json.loads(project)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ProblemException(
            422,
            "Progetto corrente non valido",
            "Il progetto corrente inviato all'assistente non è un JSON valido.",
            "invalid_assistant_project",
        ) from exc
    try:
        project_input = AssistantProjectInput.model_validate(raw_project)
    except ValidationError as exc:
        errors = []
        for error in exc.errors()[:8]:
            location = ".".join(str(item) for item in error.get("loc", ())) or "project"
            message = str(error.get("msg", "valore non valido"))
            errors.append(f"{location}: {message}")
        raise ProblemException(
            422,
            "Progetto corrente non valido",
            "Il progetto corrente inviato all'assistente non è valido.",
            "invalid_assistant_project",
            extensions={"errors": errors},
        ) from exc

    attachments = []
    uploads = [item for item in (file or []) if item.filename]
    if len(uploads) > settings.assistant_max_attachments:
        raise ProblemException(
            422,
            "Troppi allegati",
            f"Puoi allegare al massimo {settings.assistant_max_attachments} file per richiesta.",
            "attachment_count_exceeded",
        )
    remaining = settings.assistant_max_upload_bytes
    for upload in uploads:
        try:
            extracted = extract_upload(upload, settings, max_bytes=remaining)
        except AttachmentError as exc:
            raise ProblemException(
                exc.status_code,
                exc.title,
                exc.detail,
                exc.code,
            ) from exc
        if extracted is not None:
            attachments.append(extracted)
            remaining -= extracted.size_bytes

    now = ensure_utc(clock())
    assert now is not None
    try:
        return run_assistant_proposal(
            session,
            settings,
            prompt=prompt,
            project=project_input,
            attachments=attachments,
            injected_model=getattr(request.app.state, "assistant_model", None),
            now=now,
        )
    except AssistantError as exc:
        raise ProblemException(
            exc.status_code,
            exc.title,
            exc.detail,
            exc.code,
            extensions={"errors": exc.errors} if exc.errors else None,
        ) from exc
