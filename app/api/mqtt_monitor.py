"""Per-device MQTT monitor history and real-time SSE stream."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.devices import SessionDep, _get_device_or_404
from app.mqtt_monitor import mqtt_event_to_dict
from app.persistence.models import Device, MqttEvent

router = APIRouter(prefix="/api/v1", tags=["mqtt-monitor"])


class MqttMonitorEventItem(BaseModel):
    id: str
    direction: str
    topic: str
    kind: str | None = None
    channel: str | None = None
    payload: Any = None
    outcome: str
    error: str | None = None
    message_id: str | None = None
    command_id: str | None = None
    recorded_at: str


class MqttMonitorHistoryResponse(BaseModel):
    items: list[MqttMonitorEventItem]
    has_more: bool


@router.get(
    "/devices/{device_id}/mqtt-monitor",
    response_model=MqttMonitorHistoryResponse,
)
def get_mqtt_monitor(
    device_id: uuid.UUID,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    before_id: Annotated[int | None, Query(ge=1)] = None,
) -> MqttMonitorHistoryResponse:
    device = _get_device_or_404(session, device_id)
    conditions = [MqttEvent.device_id == device.id]
    if before_id is not None:
        conditions.append(MqttEvent.id < before_id)
    rows = session.scalars(
        select(MqttEvent).where(*conditions).order_by(MqttEvent.id.desc()).limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    rows = list(reversed(rows[:limit]))
    return MqttMonitorHistoryResponse(
        items=[MqttMonitorEventItem(**mqtt_event_to_dict(row)) for row in rows],
        has_more=has_more,
    )


def _format_sse(item: dict[str, Any]) -> str:
    payload = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
    return f"id: {item['id']}\nevent: mqtt\ndata: {payload}\n\n"


def _latest_event_id(session: Session, device_id: uuid.UUID) -> int:
    value = session.scalar(select(func.max(MqttEvent.id)).where(MqttEvent.device_id == device_id))
    return int(value or 0)


def _replay_rows(session: Session, device_id: uuid.UUID, cursor: int) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(MqttEvent)
        .where(MqttEvent.device_id == device_id, MqttEvent.id > cursor)
        .order_by(MqttEvent.id.desc())
        .limit(500)
    ).all()
    return [mqtt_event_to_dict(row) for row in reversed(rows)]


@router.get("/devices/{device_id}/mqtt-monitor/stream")
async def stream_mqtt_monitor(
    device_id: uuid.UUID,
    request: Request,
    after_id: Annotated[int | None, Query(ge=0)] = None,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    session_factory = request.app.state.session_factory
    with session_factory() as session:
        _get_device_or_404(session, device_id)
        cursor: int | None = None
        if last_event_id is not None and last_event_id.strip().isdigit():
            cursor = int(last_event_id.strip())
        elif after_id is not None:
            cursor = after_id
        if cursor is None:
            last_id = _latest_event_id(session, device_id)
        else:
            last_id = cursor

    async def event_generator() -> AsyncIterator[str]:
        yield "retry: 3000\n\n"
        nonlocal last_id
        if cursor is not None:
            with session_factory() as session:
                replay = _replay_rows(session, device_id, cursor)
            for item in replay:
                last_id = max(last_id, int(item["id"]))
                yield _format_sse(item)
        last_heartbeat = time.monotonic()
        while True:
            if await request.is_disconnected():
                return
            with session_factory() as session:
                if session.get(Device, device_id) is None:
                    return
                rows = session.scalars(
                    select(MqttEvent)
                    .where(MqttEvent.device_id == device_id, MqttEvent.id > last_id)
                    .order_by(MqttEvent.id.asc())
                    .limit(500)
                ).all()
                items = [mqtt_event_to_dict(row) for row in rows]
            for item in items:
                last_id = max(last_id, int(item["id"]))
                yield _format_sse(item)
            now = time.monotonic()
            if now - last_heartbeat >= 15.0:
                yield ": ping\n\n"
                last_heartbeat = now
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
