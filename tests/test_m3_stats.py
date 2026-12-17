from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.persistence.models import (
    Command,
    Device,
    DeviceState,
    FleetRollupHourly,
    FleetSampleMinute,
    Message,
    MessageRollupHourly,
)
from app.stats.service import (
    message_totals_by_day,
    message_totals_by_month,
    message_totals_by_year,
    prune_retention,
    recompute_fleet_rollups,
    recompute_message_rollups,
    record_fleet_sample,
)


def _device(session, uid: str, *, status: str = "active", now: datetime) -> Device:
    device = Device(
        id=uuid.uuid4(),
        hardware_uid=uid,
        name=uid,
        hardware="esp32",
        firmware_version="1.0.0",
        status=status,
        enrolled_at=now,
        created_at=now,
        updated_at=now,
    )
    session.add(device)
    session.flush()
    state = DeviceState(
        device_id=device.id,
        online=False,
        last_seen_at=None,
        last_heartbeat_at=None,
        updated_at=now,
    )
    session.add(state)
    return device


def test_rollups_day_month_year_match_raw_counts_and_are_idempotent(
    settings, session_factory
) -> None:
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    with session_factory() as session:
        device = _device(session, "stats-device-001", now=now)
        seed_times = [
            datetime(2024, 3, 5, 10, 15, tzinfo=UTC),
            datetime(2024, 3, 5, 11, 45, tzinfo=UTC),
            datetime(2025, 1, 10, 9, 0, tzinfo=UTC),
            datetime(2026, 12, 17, 11, 10, tzinfo=UTC),
            datetime(2026, 12, 17, 11, 50, tzinfo=UTC),
        ]
        for index, received_at in enumerate(seed_times):
            session.add(
                Message(
                    device_id=device.id,
                    message_id=uuid.uuid4(),
                    dedupe_key=f"stats-{index}",
                    kind="channel_data" if index % 2 == 0 else "heartbeat",
                    channel="telemetry" if index % 2 == 0 else None,
                    received_at=received_at,
                    outcome="ok",
                    payload={},
                )
            )
        session.add(
            Message(
                device_id=device.id,
                message_id=uuid.uuid4(),
                dedupe_key="stats-rejected",
                kind="channel_data",
                channel="telemetry",
                received_at=seed_times[-1],
                outcome="rejected",
                error="{}",
            )
        )
        session.commit()

        start = datetime(2024, 1, 1, tzinfo=UTC)
        end = datetime(2026, 12, 17, 23, 0, tzinfo=UTC)
        rows = recompute_message_rollups(session, settings, start=start, end=end)
        assert rows == 5
        assert message_totals_by_year(session, start, end) == {"2024": 2, "2025": 1, "2026": 2}
        assert message_totals_by_month(session, start, end) == {
            "2024-03": 2,
            "2025-01": 1,
            "2026-12": 2,
        }
        day_totals = message_totals_by_day(session, start, end)
        assert day_totals["2024-03-05"] == 2
        assert day_totals["2025-01-10"] == 1
        assert day_totals["2026-12-17"] == 2
        # Recompute is idempotent: same totals, no duplicated rollup rows.
        assert recompute_message_rollups(session, settings, start=start, end=end) == 5
        assert len(session.query(MessageRollupHourly).all()) == 5
        assert sum(row.count for row in session.query(MessageRollupHourly).all()) == 5

        # Default lookback recomputes current and previous hour only.
        rows_default = recompute_message_rollups(session, settings, now=now)
        assert rows_default == 2
        # Earlier history outside lookback remains in rollup table.
        assert message_totals_by_year(session, start, end) == {"2024": 2, "2025": 1, "2026": 2}


def test_fleet_samples_saved_rollups_and_retention_pruning(settings, session_factory) -> None:
    now = datetime(2026, 12, 17, 12, 0, 30, tzinfo=UTC)
    with session_factory() as session:
        online_device = _device(session, "fleet-online-001", now=now)
        disabled_device = _device(session, "fleet-disabled-001", status="disabled", now=now)
        _device(session, "fleet-offline-001", now=now)
        online_state = session.get(DeviceState, online_device.id)
        assert online_state is not None
        online_state.online = True
        online_state.last_seen_at = now
        online_device.last_seen_at = now
        session.add(
            Message(
                device_id=online_device.id,
                message_id=uuid.uuid4(),
                dedupe_key="rejected-now",
                kind="channel_data",
                channel="telemetry",
                received_at=now,
                outcome="rejected",
                error="{}",
            )
        )
        session.commit()

        sample = record_fleet_sample(session, settings, now=now, dlq_depth=4)
        assert sample.registered == 3
        assert sample.online == 1
        assert sample.disabled == 1
        assert sample.offline == 1
        assert sample.dlq_depth == 4
        assert sample.rejected_count == 1
        # Same minute upsert updates rather than creates a duplicate.
        again = record_fleet_sample(session, settings, now=now, dlq_depth=2)
        assert again.sampled_at == sample.sampled_at
        assert session.query(FleetSampleMinute).count() == 1
        assert again.dlq_depth == 2

        # Add earlier samples in the same hour for fleet rollup aggregation.
        for minute in (10, 20):
            session.add(
                FleetSampleMinute(
                    sampled_at=now.replace(minute=minute, second=0, microsecond=0),
                    registered=3,
                    online=minute // 10,
                    offline=2 - minute // 10,
                    disabled=1,
                    dlq_depth=0,
                    rejected_count=0,
                )
            )
        session.commit()
        assert recompute_fleet_rollups(session, settings, now=now) == 1
        rollup = session.get(FleetRollupHourly, now.replace(minute=0, second=0, microsecond=0))
        assert rollup is not None
        assert rollup.max_online == 2
        assert rollup.avg_registered == 3.0

        # Retention pruning: insert old rows beyond defaults and fresh rows.
        old_message = Message(
            device_id=online_device.id,
            message_id=uuid.uuid4(),
            dedupe_key="old-raw",
            kind="heartbeat",
            received_at=now - timedelta(days=31),
            outcome="ok",
            payload={},
        )
        fresh_message = Message(
            device_id=online_device.id,
            message_id=uuid.uuid4(),
            dedupe_key="fresh-raw",
            kind="heartbeat",
            received_at=now - timedelta(days=1),
            outcome="ok",
            payload={},
        )
        session.add_all([old_message, fresh_message])
        session.add(
            MessageRollupHourly(
                bucket=now - timedelta(days=800),
                device_id=online_device.id,
                kind="heartbeat",
                channel="",
                count=1,
            )
        )
        session.add(
            MessageRollupHourly(
                bucket=now - timedelta(days=10),
                device_id=online_device.id,
                kind="heartbeat",
                channel="",
                count=1,
            )
        )
        session.add(
            FleetSampleMinute(
                sampled_at=now - timedelta(days=15),
                registered=1,
                online=0,
                offline=1,
                disabled=0,
                dlq_depth=0,
                rejected_count=0,
            )
        )
        session.add(
            FleetRollupHourly(
                bucket=now - timedelta(days=800),
                avg_online=0.0,
                max_online=0,
                avg_registered=1.0,
            )
        )
        session.add(
            Command(
                id=uuid.uuid4(),
                device_id=online_device.id,
                name="set_relay",
                params={},
                status="failed",
                issued_at=now - timedelta(days=181),
                expires_at=now - timedelta(days=181) + timedelta(seconds=10),
                attempts=0,
            )
        )
        session.add(
            Command(
                id=uuid.uuid4(),
                device_id=online_device.id,
                name="set_relay",
                params={},
                status="failed",
                issued_at=now - timedelta(days=10),
                expires_at=now - timedelta(days=10) + timedelta(seconds=10),
                attempts=0,
            )
        )
        session.commit()

        counts = prune_retention(session, settings, now=now)
        assert counts == {
            "messages": 1,
            "message_rollup_hourly": 1,
            "fleet_samples_minute": 1,
            "fleet_rollup_hourly": 1,
            "commands": 1,
        }
        assert session.get(Message, old_message.id) is None
        assert session.get(Message, fresh_message.id) is not None
        assert session.query(Command).count() == 1
        # Descriptors/devices are never pruned by retention.
        assert session.get(Device, disabled_device.id) is not None
