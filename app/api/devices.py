"""Device read API: list, detail, descriptors and recent messages."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.errors import ProblemException
from app.api.schemas import (
    CommandSummary,
    DescriptorDetail,
    DescriptorListResponse,
    DescriptorMetadata,
    DeviceDetail,
    DeviceListItem,
    DeviceListResponse,
    DevicePatchRequest,
    MessageItem,
    MessageListResponse,
    TokenRotateResponse,
)
from app.catalog.service import active_compatibility_map, firmware_code_map, is_compatible
from app.clock import Clock, ensure_utc
from app.commands.service import CommandError, set_device_status
from app.config import Settings
from app.descriptor import normalize_robotfile_yaml
from app.descriptor.parser import HARDWARE_CODE_RE
from app.identity import operator_identity
from app.messaging.envelope import (
    CHANNEL_NAME_RE,
    MESSAGE_TYPES,
    parse_rfc3339_timestamp,
)
from app.messaging.errors import EnvelopeError
from app.persistence.models import (
    Command,
    Device,
    DeviceState,
    Hardware,
    Message,
    RobotFileVersion,
    SimulatorDevice,
)
from app.registry.service import rotate_device_token
from app.state.service import compute_online, heartbeat_interval_for

router = APIRouter(prefix="/api/v1", tags=["devices"])

DEVICE_SORT_FIELDS = ("name", "hardware", "firmware_version", "status", "last_seen_at")
_DEVICE_STATUS_RANK = {"disabled": 0, "offline": 1, "online": 2}


def _firmware_sort_key(item: DeviceListItem) -> tuple[tuple[int, int | str], ...]:
    tokens = re.split(r"(\d+)", item.firmware_version.lower())
    return tuple((0, int(token)) if token.isdigit() else (1, token) for token in tokens if token)


def _device_status_key(item: DeviceListItem) -> int:
    if item.status == "disabled":
        return _DEVICE_STATUS_RANK["disabled"]
    return _DEVICE_STATUS_RANK["online" if item.online else "offline"]


def _sort_devices(items: list[DeviceListItem], sort: str, order: str) -> list[DeviceListItem]:
    reverse = order == "desc"
    if sort == "last_seen_at":
        seen = [item for item in items if item.last_seen_at is not None]
        unseen = [item for item in items if item.last_seen_at is None]
        seen.sort(key=lambda item: item.last_seen_at, reverse=reverse)  # type: ignore[arg-type,return-value]
        unseen.sort(key=lambda item: (item.name.casefold(), item.hardware_uid.casefold()))
        return seen + unseen
    if sort == "name":
        items.sort(
            key=lambda item: (item.name.casefold(), item.hardware_uid.casefold()), reverse=reverse
        )
    elif sort == "hardware":
        items.sort(
            key=lambda item: (item.hardware.casefold(), item.name.casefold()), reverse=reverse
        )
    elif sort == "firmware_version":
        items.sort(
            key=lambda item: (
                _firmware_sort_key(item),
                item.descriptor_version or 0,
                item.name.casefold(),
            ),
            reverse=reverse,
        )
    else:
        items.sort(
            key=lambda item: (_device_status_key(item), item.name.casefold()), reverse=reverse
        )
    return items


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


def _pagination(settings: Settings, limit: int | None, offset: int) -> tuple[int, int]:
    effective_limit = settings.api_page_default if limit is None else limit
    if effective_limit < 1 or effective_limit > settings.api_page_max:
        raise ProblemException(
            422,
            "Invalid pagination",
            f"limit must be between 1 and {settings.api_page_max}.",
            "invalid_query",
        )
    if offset < 0:
        raise ProblemException(422, "Invalid pagination", "offset must be >= 0.", "invalid_query")
    return effective_limit, offset


def _descriptor_metadata(
    descriptor: RobotFileVersion, *, active_id: uuid.UUID | None
) -> DescriptorMetadata:
    return DescriptorMetadata(
        id=descriptor.id,
        version=descriptor.version,
        schema_version=descriptor.schema_version,
        hardware=descriptor.hardware,
        firmware_version=descriptor.firmware_version,
        content_hash=descriptor.content_hash,
        created_at=descriptor.created_at,
        is_active=descriptor.id == active_id,
    )


def _device_item(
    session: Session,
    device: Device,
    state: DeviceState | None,
    settings: Settings,
    now: datetime,
    *,
    compatibility: dict[str, set[str]] | None = None,
    firmware_codes: dict[tuple[str, str], str] | None = None,
) -> DeviceListItem:
    active = (
        session.get(RobotFileVersion, device.active_descriptor_id)
        if device.active_descriptor_id
        else None
    )
    interval = heartbeat_interval_for(session, device)
    online = compute_online(
        device_status=device.status,
        last_seen_at=(state.last_seen_at if state else None) or device.last_seen_at,
        heartbeat_interval_s=interval,
        settings=settings,
        now=now,
        contact_required_from=state.contact_required_from if state else None,
    )
    descriptor_version = active.version if active else None
    compat_map = compatibility if compatibility is not None else active_compatibility_map(session)
    codes = firmware_codes if firmware_codes is not None else firmware_code_map(session)
    return DeviceListItem(
        id=device.id,
        hardware_uid=device.hardware_uid,
        name=device.name,
        hardware=device.hardware,
        firmware_version=device.firmware_version,
        is_virtual=device.is_virtual,
        firmware_code=codes.get((device.hardware, device.firmware_version)),
        status=device.status,
        compatible=is_compatible(device.hardware, device.firmware_version, compat_map),
        online=online,
        state="online" if online else "offline",
        last_seen_at=(state.last_seen_at if state else None) or device.last_seen_at,
        last_heartbeat_at=state.last_heartbeat_at if state else None,
        enrolled_at=device.enrolled_at,
        updated_at=device.updated_at,
        active_descriptor_id=device.active_descriptor_id,
        descriptor_version=descriptor_version,
    )


DEVICE_SEARCH_MAX_LENGTH = 64


@router.get("/devices", response_model=DeviceListResponse)
def list_devices(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    status: str | None = None,
    online: bool | None = None,
    hardware: str | None = None,
    firmware_version: str | None = None,
    is_virtual: str | None = None,
    compatible: bool | None = None,
    q: str | None = None,
    sort: str | None = None,
    order: str = "asc",
    limit: Annotated[int | None, Query(ge=1)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DeviceListResponse:
    effective_limit, effective_offset = _pagination(settings, limit, offset)
    if order not in ("asc", "desc"):
        raise ProblemException(
            422,
            "Invalid sort",
            "order must be one of: asc, desc.",
            "invalid_query",
        )
    if sort is not None and sort not in DEVICE_SORT_FIELDS:
        raise ProblemException(
            422,
            "Invalid sort",
            f"sort must be one of: {', '.join(DEVICE_SORT_FIELDS)}.",
            "invalid_query",
        )
    if status is not None and status not in ("active", "disabled"):
        raise ProblemException(
            422,
            "Invalid filter",
            "status must be one of: active, disabled.",
            "invalid_query",
        )
    if hardware is not None:
        valid_code = HARDWARE_CODE_RE.fullmatch(hardware) is not None
        hardware_exists = valid_code and bool(
            session.scalar(
                select(func.count()).select_from(Hardware).where(Hardware.code == hardware)
            )
            or session.scalar(
                select(func.count()).select_from(Device).where(Device.hardware == hardware)
            )
        )
        if not hardware_exists:
            raise ProblemException(
                422,
                "Invalid filter",
                "hardware must be a catalog code or a hardware code present on a device.",
                "invalid_query",
            )
    if firmware_version is not None and (
        not firmware_version.strip() or len(firmware_version) > 64
    ):
        raise ProblemException(
            422,
            "Invalid filter",
            "firmware_version must be a non-empty string of at most 64 characters.",
            "invalid_query",
        )
    virtual_filter: bool | None = None
    if is_virtual is not None:
        normalized_virtual = is_virtual.strip().lower()
        if normalized_virtual in ("true", "1"):
            virtual_filter = True
        elif normalized_virtual in ("false", "0"):
            virtual_filter = False
        else:
            raise ProblemException(
                422,
                "Invalid filter",
                "is_virtual must be one of: true, false, 1, 0.",
                "invalid_query",
            )
    search = q.strip().lower() if q is not None else ""
    if len(search) > DEVICE_SEARCH_MAX_LENGTH:
        raise ProblemException(
            422,
            "Invalid filter",
            f"q must be at most {DEVICE_SEARCH_MAX_LENGTH} characters.",
            "invalid_query",
        )
    now = ensure_utc(clock())
    assert now is not None

    statement = select(Device)
    if search:
        # Case-insensitive substring match on the display name or the device
        # code (hardware_uid); LIKE wildcards in the input stay literal.
        statement = statement.where(
            or_(
                func.lower(Device.name).contains(search, autoescape=True),
                func.lower(Device.hardware_uid).contains(search, autoescape=True),
            )
        )
    if status is not None:
        statement = statement.where(Device.status == status)
    if hardware is not None:
        statement = statement.where(Device.hardware == hardware)
    if firmware_version is not None:
        statement = statement.where(Device.firmware_version == firmware_version)
    if virtual_filter is not None:
        statement = statement.where(Device.is_virtual.is_(virtual_filter))
    statement = statement.order_by(Device.enrolled_at.desc(), Device.hardware_uid.asc())
    devices = session.scalars(statement).all()

    compatibility = active_compatibility_map(session)
    firmware_codes = firmware_code_map(session)
    items: list[DeviceListItem] = []
    for device in devices:
        state = session.get(DeviceState, device.id)
        item = _device_item(
            session,
            device,
            state,
            settings,
            now,
            compatibility=compatibility,
            firmware_codes=firmware_codes,
        )
        if online is not None and item.online != online:
            continue
        if compatible is not None and item.compatible != compatible:
            continue
        items.append(item)

    if sort is not None:
        items = _sort_devices(items, sort, order)

    total = len(items)
    page = items[effective_offset : effective_offset + effective_limit]
    return DeviceListResponse(
        items=page, total=total, limit=effective_limit, offset=effective_offset
    )


def _get_device_or_404(session: Session, device_id: uuid.UUID) -> Device:
    device = session.get(Device, device_id)
    if device is None:
        raise ProblemException(
            404,
            "Device not found",
            f"Device {device_id} was not found.",
            "device_not_found",
        )
    return device


def _device_detail(
    session: Session,
    device: Device,
    settings: Settings,
    now: datetime,
) -> DeviceDetail:
    state = session.get(DeviceState, device.id)
    base = _device_item(
        session,
        device,
        state,
        settings,
        now,
        firmware_codes=firmware_code_map(session),
    )
    active = (
        session.get(RobotFileVersion, device.active_descriptor_id)
        if device.active_descriptor_id
        else None
    )
    active_detail = (
        DescriptorDetail(
            **_descriptor_metadata(active, active_id=device.active_descriptor_id).model_dump(),
            parsed=active.parsed,
        )
        if active is not None
        else None
    )
    last_command_row = session.scalar(
        select(Command)
        .where(Command.device_id == device.id)
        .order_by(Command.issued_at.desc())
        .limit(1)
    )
    last_command = CommandSummary.model_validate(last_command_row) if last_command_row else None
    simulator_device_id = session.scalar(
        select(SimulatorDevice.id).where(SimulatorDevice.device_id == device.id)
    )
    return DeviceDetail(
        **base.model_dump(),
        active_descriptor=active_detail,
        last_command=last_command,
        simulator_device_id=simulator_device_id,
    )


@router.get("/devices/{device_id}", response_model=DeviceDetail)
def get_device(
    device_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> DeviceDetail:
    device = _get_device_or_404(session, device_id)
    now = ensure_utc(clock())
    assert now is not None
    return _device_detail(session, device, settings, now)


@router.patch("/devices/{device_id}", response_model=DeviceDetail)
def patch_device(
    device_id: uuid.UUID,
    body: DevicePatchRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> DeviceDetail:
    now = ensure_utc(clock())
    assert now is not None
    actor = operator_identity(request, settings)
    try:
        device = set_device_status(session, device_id, body.status, now=now, actor=actor)
    except CommandError as exc:
        raise ProblemException(
            exc.status_code,
            exc.title,
            exc.detail,
            exc.code,
            extensions={"errors": exc.errors} if exc.errors else None,
        ) from exc
    return _device_detail(session, device, settings, now)


@router.get("/devices/{device_id}/descriptors", response_model=DescriptorListResponse)
def list_descriptors(
    device_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    limit: Annotated[int | None, Query(ge=1)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DescriptorListResponse:
    device = _get_device_or_404(session, device_id)
    effective_limit, effective_offset = _pagination(settings, limit, offset)
    total = int(
        session.scalar(
            select(func.count())
            .select_from(RobotFileVersion)
            .where(RobotFileVersion.device_id == device.id)
        )
        or 0
    )
    rows = session.scalars(
        select(RobotFileVersion)
        .where(RobotFileVersion.device_id == device.id)
        .order_by(RobotFileVersion.version.desc())
        .offset(effective_offset)
        .limit(effective_limit)
    ).all()
    items = [_descriptor_metadata(row, active_id=device.active_descriptor_id) for row in rows]
    return DescriptorListResponse(
        items=items,
        total=total,
        limit=effective_limit,
        offset=effective_offset,
    )


@router.get("/devices/{device_id}/descriptors/{descriptor_id}/robotfile")
def download_robotfile(
    device_id: uuid.UUID,
    descriptor_id: uuid.UUID,
    session: SessionDep,
) -> Response:
    device = _get_device_or_404(session, device_id)
    descriptor = session.get(RobotFileVersion, descriptor_id)
    if descriptor is None or descriptor.device_id != device.id:
        raise ProblemException(
            404,
            "RobotFile not found",
            f"Descriptor {descriptor_id} was not found for device {device_id}.",
            "descriptor_not_found",
        )
    raw_name = str(descriptor.parsed.get("name") or "robotfile")
    safe_name = raw_name if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", raw_name) else "robotfile"
    filename = f"{safe_name}-v{descriptor.version}.robot.yaml"
    return Response(
        content=normalize_robotfile_yaml(descriptor.raw_yaml),
        media_type="application/yaml; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


def _parse_query_timestamp(value: str | None, name: str) -> datetime | None:
    if value is None:
        return None
    try:
        return parse_rfc3339_timestamp(value, name)
    except EnvelopeError as exc:
        raise ProblemException(422, "Invalid filter", exc.message, "invalid_query") from exc


@router.get("/devices/{device_id}/messages", response_model=MessageListResponse)
def list_messages(
    device_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    kind: str | None = None,
    channel: str | None = None,
    outcome: str | None = None,
    from_time: Annotated[str | None, Query(alias="from")] = None,
    to_time: Annotated[str | None, Query(alias="to")] = None,
    limit: Annotated[int | None, Query(ge=1)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MessageListResponse:
    device = _get_device_or_404(session, device_id)
    effective_limit, effective_offset = _pagination(settings, limit, offset)
    if kind is not None and kind not in MESSAGE_TYPES:
        raise ProblemException(
            422,
            "Invalid filter",
            f"kind must be one of: {', '.join(sorted(MESSAGE_TYPES))}.",
            "invalid_query",
        )
    if outcome is not None and outcome not in ("ok", "rejected"):
        raise ProblemException(
            422,
            "Invalid filter",
            "outcome must be one of: ok, rejected.",
            "invalid_query",
        )
    if channel is not None and not CHANNEL_NAME_RE.match(channel):
        raise ProblemException(422, "Invalid filter", "Invalid channel name.", "invalid_query")
    from_dt = _parse_query_timestamp(from_time, "from")
    to_dt = _parse_query_timestamp(to_time, "to")
    if from_dt and to_dt and from_dt > to_dt:
        raise ProblemException(
            422,
            "Invalid filter",
            "`from` must be less than or equal to `to`.",
            "invalid_query",
        )

    conditions: list[Any] = [Message.device_id == device.id]
    if kind is not None:
        conditions.append(Message.kind == kind)
    if channel is not None:
        conditions.append(Message.channel == channel)
    if outcome is not None:
        conditions.append(Message.outcome == outcome)
    if from_dt is not None:
        conditions.append(Message.received_at >= from_dt)
    if to_dt is not None:
        conditions.append(Message.received_at <= to_dt)

    total = int(session.scalar(select(func.count()).select_from(Message).where(*conditions)) or 0)
    rows = session.scalars(
        select(Message)
        .where(*conditions)
        .order_by(Message.received_at.desc(), Message.id.desc())
        .offset(effective_offset)
        .limit(effective_limit)
    ).all()
    items = [
        MessageItem(
            id=row.id,
            message_id=row.message_id,
            device_id=row.device_id,
            kind=row.kind,
            channel=row.channel,
            topic=row.topic,
            payload=row.payload,
            received_at=row.received_at,
            outcome=row.outcome,
            error=row.error,
        )
        for row in rows
    ]
    return MessageListResponse(
        items=items,
        total=total,
        limit=effective_limit,
        offset=effective_offset,
    )


@router.post(
    "/devices/{device_id}/rotate-token",
    response_model=TokenRotateResponse,
    tags=["devices"],
)
def post_rotate_token(
    device_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    response: Response,
):
    now = ensure_utc(clock())
    assert now is not None
    actor = operator_identity(request, settings)
    try:
        result = rotate_device_token(session, device_id, settings, now=now, actor=actor)
    except LookupError as exc:
        raise ProblemException(
            404,
            "Device not found",
            f"Device {device_id} was not found.",
            "device_not_found",
        ) from exc
    response.headers["Cache-Control"] = "no-store"
    return TokenRotateResponse(
        device_id=result.device_id,
        device_token=result.device_token,
        rotated_at=result.rotated_at,
    )
