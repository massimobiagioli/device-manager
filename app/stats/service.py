"""Hourly message rollups, fleet samples, fleet rollups and retention pruning."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.clock import ensure_utc, utcnow
from app.config import Settings
from app.logging import get_logger
from app.persistence.models import (
    Command,
    Device,
    DeviceState,
    FleetRollupHourly,
    FleetSampleMinute,
    Message,
    MessageRollupHourly,
)
from app.state.service import compute_online, heartbeat_interval_for

logger = get_logger(__name__)


def floor_hour(value: datetime) -> datetime:
    current = ensure_utc(value)
    assert current is not None
    return current.replace(minute=0, second=0, microsecond=0)


def floor_minute(value: datetime) -> datetime:
    current = ensure_utc(value)
    assert current is not None
    return current.replace(second=0, microsecond=0)


def _hour_range(start: datetime, end: datetime) -> list[datetime]:
    buckets: list[datetime] = []
    cursor = floor_hour(start)
    last = floor_hour(end)
    while cursor <= last:
        buckets.append(cursor)
        cursor += timedelta(hours=1)
    return buckets


def recompute_message_rollups(
    session: Session,
    settings: Settings,
    *,
    now: datetime | None = None,
    lookback_hours: int | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> int:
    """Recompute hourly valid-message counts for an idempotent window.

    Default window covers the current hour plus the previous
    ``rollup_lookback_hours - 1`` hours (2 full-hour windows by default).
    """
    if start is not None or end is not None:
        current = ensure_utc(now or utcnow())
        assert current is not None
        start_hour = floor_hour(start or current)
        end_hour = floor_hour(end or current)
    else:
        current = ensure_utc(now or utcnow())
        assert current is not None
        hours = lookback_hours if lookback_hours is not None else settings.rollup_lookback_hours
        hours = max(1, int(hours))
        end_hour = floor_hour(current)
        start_hour = end_hour - timedelta(hours=hours - 1)

    buckets = _hour_range(start_hour, end_hour)
    range_end = end_hour + timedelta(hours=1)
    session.execute(
        delete(MessageRollupHourly).where(
            MessageRollupHourly.bucket >= start_hour,
            MessageRollupHourly.bucket < range_end,
        )
    )
    rows = session.scalars(
        select(Message).where(
            Message.outcome == "ok",
            Message.received_at >= start_hour,
            Message.received_at < range_end,
        )
    ).all()
    counts: dict[tuple[datetime, object, str, str], int] = defaultdict(int)
    for row in rows:
        bucket = floor_hour(row.received_at)
        device_id = row.device_id or row.message_id
        counts[(bucket, device_id, row.kind, row.channel or "")] += 1
    for (bucket, device_id, kind, channel), count in sorted(counts.items(), key=str):
        session.add(
            MessageRollupHourly(
                bucket=bucket,
                device_id=device_id,
                kind=kind,
                channel=channel,
                count=count,
            )
        )
    session.commit()
    if rows or buckets:
        logger.info(
            "message rollups recomputed",
            extra={
                "event": "message_rollups_recomputed",
                "start": start_hour.isoformat(),
                "end": range_end.isoformat(),
                "rows": len(counts),
            },
        )
    return len(counts)


def message_totals_by_day(session: Session, start: datetime, end: datetime) -> dict[str, int]:
    """Aggregate hourly rollups by UTC day (used by tests and dashboards)."""
    rows = session.scalars(
        select(MessageRollupHourly).where(
            MessageRollupHourly.bucket >= floor_hour(start),
            MessageRollupHourly.bucket < floor_hour(end) + timedelta(hours=1),
        )
    ).all()
    totals: dict[str, int] = defaultdict(int)
    for row in rows:
        key = floor_hour(row.bucket).date().isoformat()
        totals[key] += int(row.count)
    return dict(sorted(totals.items()))


def message_totals_by_month(session: Session, start: datetime, end: datetime) -> dict[str, int]:
    rows = session.scalars(
        select(MessageRollupHourly).where(
            MessageRollupHourly.bucket >= floor_hour(start),
            MessageRollupHourly.bucket < floor_hour(end) + timedelta(hours=1),
        )
    ).all()
    totals: dict[str, int] = defaultdict(int)
    for row in rows:
        key = floor_hour(row.bucket).strftime("%Y-%m")
        totals[key] += int(row.count)
    return dict(sorted(totals.items()))


def message_totals_by_year(session: Session, start: datetime, end: datetime) -> dict[str, int]:
    rows = session.scalars(
        select(MessageRollupHourly).where(
            MessageRollupHourly.bucket >= floor_hour(start),
            MessageRollupHourly.bucket < floor_hour(end) + timedelta(hours=1),
        )
    ).all()
    totals: dict[str, int] = defaultdict(int)
    for row in rows:
        key = floor_hour(row.bucket).strftime("%Y")
        totals[key] += int(row.count)
    return dict(sorted(totals.items()))


def record_fleet_sample(
    session: Session,
    settings: Settings,
    *,
    now: datetime | None = None,
    dlq_depth: int = 0,
) -> FleetSampleMinute:
    """Write one minute sample of fleet state and rejected-message count."""
    current = ensure_utc(now or utcnow())
    assert current is not None
    sampled_at = floor_minute(current)
    devices = session.scalars(select(Device)).all()
    states = {state.device_id: state for state in session.scalars(select(DeviceState)).all()}
    registered = len(devices)
    disabled = 0
    online = 0
    for device in devices:
        if device.status == "disabled":
            disabled += 1
            continue
        state = states.get(device.id)
        interval = heartbeat_interval_for(session, device)
        is_online = compute_online(
            device_status=device.status,
            last_seen_at=(state.last_seen_at if state else None) or device.last_seen_at,
            heartbeat_interval_s=interval,
            settings=settings,
            now=current,
            contact_required_from=state.contact_required_from if state else None,
        )
        if is_online:
            online += 1
    offline = max(0, registered - disabled - online)
    minute_end = sampled_at + timedelta(minutes=1)
    rejected_count = int(
        session.scalar(
            select(func.count())
            .select_from(Message)
            .where(
                Message.outcome == "rejected",
                Message.received_at >= sampled_at,
                Message.received_at < minute_end,
            )
        )
        or 0
    )
    sample = session.get(FleetSampleMinute, sampled_at)
    if sample is None:
        sample = FleetSampleMinute(
            sampled_at=sampled_at,
            registered=registered,
            online=online,
            offline=offline,
            disabled=disabled,
            dlq_depth=max(0, int(dlq_depth)),
            rejected_count=rejected_count,
        )
        session.add(sample)
    else:
        sample.registered = registered
        sample.online = online
        sample.offline = offline
        sample.disabled = disabled
        sample.dlq_depth = max(0, int(dlq_depth))
        sample.rejected_count = rejected_count
    session.commit()
    return sample


def recompute_fleet_rollups(
    session: Session,
    settings: Settings,
    *,
    now: datetime | None = None,
    lookback_hours: int | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> int:
    if start is not None or end is not None:
        current = ensure_utc(now or utcnow())
        assert current is not None
        start_hour = floor_hour(start or current)
        end_hour = floor_hour(end or current)
    else:
        current = ensure_utc(now or utcnow())
        assert current is not None
        hours = max(1, int(lookback_hours or settings.rollup_lookback_hours))
        end_hour = floor_hour(current)
        start_hour = end_hour - timedelta(hours=hours - 1)
    range_end = end_hour + timedelta(hours=1)
    session.execute(
        delete(FleetRollupHourly).where(
            FleetRollupHourly.bucket >= start_hour,
            FleetRollupHourly.bucket < range_end,
        )
    )
    samples = session.scalars(
        select(FleetSampleMinute).where(
            FleetSampleMinute.sampled_at >= start_hour,
            FleetSampleMinute.sampled_at < range_end,
        )
    ).all()
    grouped: dict[datetime, list[FleetSampleMinute]] = defaultdict(list)
    for sample in samples:
        grouped[floor_hour(sample.sampled_at)].append(sample)
    for bucket, items in sorted(grouped.items(), key=lambda item: item[0]):
        session.add(
            FleetRollupHourly(
                bucket=bucket,
                avg_online=round(sum(s.online for s in items) / len(items), 4),
                max_online=max(s.online for s in items),
                avg_registered=round(sum(s.registered for s in items) / len(items), 4),
            )
        )
    session.commit()
    return len(grouped)


def prune_retention(
    session: Session,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Delete rows beyond configured retention windows and return row counts."""
    current = ensure_utc(now or utcnow())
    assert current is not None
    raw_cutoff = current - timedelta(days=settings.raw_message_retention_days)
    rollup_cutoff = current - timedelta(days=settings.rollup_retention_days)
    sample_cutoff = current - timedelta(days=settings.fleet_sample_retention_days)
    command_cutoff = current - timedelta(days=settings.command_retention_days)
    result = session.execute(delete(Message).where(Message.received_at < raw_cutoff))
    messages = int(result.rowcount or 0)
    result = session.execute(
        delete(MessageRollupHourly).where(MessageRollupHourly.bucket < rollup_cutoff)
    )
    message_rollups = int(result.rowcount or 0)
    result = session.execute(
        delete(FleetSampleMinute).where(FleetSampleMinute.sampled_at < sample_cutoff)
    )
    samples = int(result.rowcount or 0)
    result = session.execute(
        delete(FleetRollupHourly).where(FleetRollupHourly.bucket < rollup_cutoff)
    )
    fleet_rollups = int(result.rowcount or 0)
    result = session.execute(delete(Command).where(Command.issued_at < command_cutoff))
    commands = int(result.rowcount or 0)
    session.commit()
    counts = {
        "messages": messages,
        "message_rollup_hourly": message_rollups,
        "fleet_samples_minute": samples,
        "fleet_rollup_hourly": fleet_rollups,
        "commands": commands,
    }
    logger.info("retention prune completed", extra={"event": "retention_pruned", **counts})
    return counts
