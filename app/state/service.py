"""Device contact tracking, online/offline calculation and sweeps."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import ensure_utc, utcnow
from app.config import Settings
from app.logging import get_logger
from app.persistence.models import (
    Device,
    DeviceState,
    RobotFileVersion,
    WorkerHeartbeat,
)

logger = get_logger(__name__)
DEFAULT_HEARTBEAT_INTERVAL_S = 30


def heartbeat_interval_for(
    session: Session,
    device: Device,
    *,
    default: int = DEFAULT_HEARTBEAT_INTERVAL_S,
) -> int:
    if device.active_descriptor_id is None:
        return default
    descriptor = session.get(RobotFileVersion, device.active_descriptor_id)
    if descriptor is None:
        return default
    value = (descriptor.parsed or {}).get("heartbeat_interval_s", default)
    return int(value)


def online_threshold_s(heartbeat_interval_s: int, settings: Settings) -> int:
    return max(
        int(settings.online_threshold_multiplier * heartbeat_interval_s),
        int(settings.online_threshold_floor_s),
    )


def compute_online(
    *,
    device_status: str,
    last_seen_at: datetime | None,
    heartbeat_interval_s: int,
    settings: Settings,
    now: datetime,
    contact_required_from: datetime | None = None,
) -> bool:
    if device_status != "active" or last_seen_at is None:
        return False
    last_seen = ensure_utc(last_seen_at)
    current = ensure_utc(now)
    assert last_seen is not None and current is not None
    gate = ensure_utc(contact_required_from)
    if gate is not None and last_seen <= gate:
        return False
    threshold = online_threshold_s(heartbeat_interval_s, settings)
    return (current - last_seen).total_seconds() <= threshold


def touch_contact(
    session: Session,
    device: Device,
    state: DeviceState | None,
    *,
    settings: Settings,
    now: datetime,
    heartbeat: bool = False,
) -> DeviceState:
    """Update server-authoritative contact timestamps and transition logs."""
    if state is None:
        state = session.get(DeviceState, device.id)
    if state is None:
        state = DeviceState(
            device_id=device.id,
            online=False,
            last_seen_at=None,
            last_heartbeat_at=None,
            updated_at=now,
        )
        session.add(state)
        session.flush()

    interval = heartbeat_interval_for(session, device)
    was_online = compute_online(
        device_status=device.status,
        last_seen_at=state.last_seen_at or device.last_seen_at,
        heartbeat_interval_s=interval,
        settings=settings,
        now=now,
        contact_required_from=state.contact_required_from,
    )
    state.last_seen_at = now
    device.last_seen_at = now
    device.updated_at = now
    state.updated_at = now
    state.contact_required_from = None
    if heartbeat:
        state.last_heartbeat_at = now
    is_active = device.status == "active"
    state.online = is_active
    if is_active and not was_online:
        logger.info(
            "device came online",
            extra={
                "event": "device_online",
                "device_id": str(device.id),
                "hardware_uid": device.hardware_uid,
                "last_seen_at": now.isoformat(),
            },
        )
    return state


def offline_sweep(
    session: Session,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> list[uuid.UUID]:
    """Mark active devices whose last contact is older than threshold offline."""
    current = ensure_utc(now or utcnow())
    assert current is not None
    transitions: list[uuid.UUID] = []

    devices = session.scalars(select(Device)).all()
    for device in devices:
        state = session.get(DeviceState, device.id)
        if state is None:
            continue
        interval = heartbeat_interval_for(session, device)
        is_online = compute_online(
            device_status=device.status,
            last_seen_at=state.last_seen_at or device.last_seen_at,
            heartbeat_interval_s=interval,
            settings=settings,
            now=current,
            contact_required_from=state.contact_required_from,
        )
        if state.online and not is_online:
            state.online = False
            state.updated_at = current
            transitions.append(device.id)
            logger.info(
                "device went offline",
                extra={
                    "event": "device_offline",
                    "device_id": str(device.id),
                    "hardware_uid": device.hardware_uid,
                    "last_seen_at": (state.last_seen_at or device.last_seen_at).isoformat()
                    if (state.last_seen_at or device.last_seen_at)
                    else None,
                    "threshold_s": online_threshold_s(interval, settings),
                },
            )
        elif state.online != is_online and device.status == "active":
            # Keep the stored flag in sync even if it was stale from a previous run.
            state.online = is_online
            state.updated_at = current

    session.commit()
    return transitions


def update_worker_heartbeat(
    session: Session,
    settings: Settings,
    *,
    now: datetime | None = None,
    status: str = "running",
) -> None:
    current = ensure_utc(now or utcnow())
    assert current is not None
    row = session.get(WorkerHeartbeat, settings.worker_id)
    if row is None:
        row = WorkerHeartbeat(
            worker_id=settings.worker_id,
            last_seen_at=current,
            status=status,
            updated_at=current,
        )
        session.add(row)
    else:
        row.last_seen_at = current
        row.status = status
        row.updated_at = current
    session.commit()
