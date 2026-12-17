"""Command API: issue declared commands and read their lifecycle."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.devices import (
    ClockDep,
    SessionDep,
    SettingsDep,
    _get_device_or_404,
    _pagination,
)
from app.api.errors import ProblemException
from app.api.schemas import (
    CommandAccepted,
    CommandCreateRequest,
    CommandDetail,
    CommandListResponse,
)
from app.clock import ensure_utc
from app.commands.service import CommandError, create_command, retry_command, sanitize_issued_by
from app.config import Settings
from app.logging import get_logger, sanitize_text
from app.persistence.models import Command

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1", tags=["commands"])
COMMAND_STATUSES = {"pending", "sent", "acked", "succeeded", "failed", "timeout"}


def _issued_by_for_request(request: Request, settings: Settings) -> str:
    authenticated = getattr(request.state, "authenticated_operator", None)
    if settings.api_auth_enabled and authenticated:
        return sanitize_issued_by(str(authenticated))
    trusted_header = settings.authenticated_operator_header.strip()
    raw_principal = request.headers.get(trusted_header) if trusted_header else None
    return sanitize_issued_by(raw_principal)


def _enqueue_or_fail(
    request: Request,
    session: Session,
    command,
    settings: Settings,
    now,
) -> CommandAccepted:
    publisher = getattr(request.app.state, "command_publisher", None)
    publisher_error: Exception | None = None
    if publisher is None:
        publisher_error = RuntimeError("command publisher is not configured")
    else:
        try:
            publisher.publish_command(command.id)
        except Exception as exc:
            publisher_error = exc
    if publisher_error is not None:
        logger.warning(
            "command queue publish failed",
            extra={
                "event": "command_publish_failed",
                "command_id": str(command.id),
                "device_id": str(command.device_id),
                "error": sanitize_text(f"{type(publisher_error).__name__}: {publisher_error}")[
                    :300
                ],
            },
        )
        command.status = "failed"
        command.completed_at = now
        command.error = "Command queue unavailable"
        session.commit()
        raise ProblemException(
            503,
            "Command queue unavailable",
            "The command could not be queued for dispatch; send a new command.",
            "command_queue_unavailable",
        )
    return CommandAccepted(
        command_id=command.id,
        status=command.status,
        expires_at=command.expires_at,
    )


@router.post(
    "/devices/{device_id}/commands",
    response_model=CommandAccepted,
    status_code=202,
)
def post_command(
    device_id: uuid.UUID,
    body: CommandCreateRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> CommandAccepted:
    now = ensure_utc(clock())
    assert now is not None
    issued_by = _issued_by_for_request(request, settings)
    try:
        command = create_command(
            session,
            device_id,
            name=body.name,
            params=body.params,
            issued_by=issued_by,
            settings=settings,
            now=now,
        )
    except CommandError as exc:
        raise ProblemException(
            exc.status_code,
            exc.title,
            exc.detail,
            exc.code,
            extensions={"errors": exc.errors} if exc.errors else None,
        ) from exc
    return _enqueue_or_fail(request, session, command, settings, now)


@router.post(
    "/commands/{command_id}/retry",
    response_model=CommandAccepted,
    status_code=202,
)
def post_command_retry(
    command_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> CommandAccepted:
    now = ensure_utc(clock())
    assert now is not None
    issued_by = _issued_by_for_request(request, settings)
    try:
        command = retry_command(
            session,
            command_id,
            issued_by=issued_by,
            settings=settings,
            now=now,
        )
    except CommandError as exc:
        raise ProblemException(
            exc.status_code,
            exc.title,
            exc.detail,
            exc.code,
            extensions={"errors": exc.errors} if exc.errors else None,
        ) from exc
    return _enqueue_or_fail(request, session, command, settings, now)


@router.get("/devices/{device_id}/commands", response_model=CommandListResponse)
def list_commands(
    device_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    status: str | None = None,
    limit: Annotated[int | None, Query(ge=1)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CommandListResponse:
    _get_device_or_404(session, device_id)
    effective_limit, effective_offset = _pagination(settings, limit, offset)
    if status is not None and status not in COMMAND_STATUSES:
        raise ProblemException(
            422,
            "Invalid filter",
            f"status must be one of: {', '.join(sorted(COMMAND_STATUSES))}.",
            "invalid_query",
        )
    conditions = [Command.device_id == device_id]
    if status is not None:
        conditions.append(Command.status == status)
    total = int(session.scalar(select(func.count()).select_from(Command).where(*conditions)) or 0)
    rows = session.scalars(
        select(Command)
        .where(*conditions)
        .order_by(Command.issued_at.desc(), Command.id.asc())
        .offset(effective_offset)
        .limit(effective_limit)
    ).all()
    return CommandListResponse(
        items=[CommandDetail.model_validate(row) for row in rows],
        total=total,
        limit=effective_limit,
        offset=effective_offset,
    )


@router.get("/commands/{command_id}", response_model=CommandDetail)
def get_command(
    command_id: uuid.UUID,
    request: Request,
    session: SessionDep,
) -> CommandDetail:
    command = session.get(Command, command_id)
    if command is None:
        raise ProblemException(
            404,
            "Command not found",
            f"Command {command_id} was not found.",
            "command_not_found",
        )
    return CommandDetail.model_validate(command)
