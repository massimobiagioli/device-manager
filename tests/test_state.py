from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.persistence.models import Device, DeviceState
from app.state.service import (
    compute_online,
    offline_sweep,
    online_threshold_s,
    touch_contact,
    update_worker_heartbeat,
)

NOW = datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)


def _seed_device(
    session, *, status="active", last_seen: datetime | None = None, interval: int = 30
):
    device_id = uuid.uuid4()
    device = Device(
        id=device_id,
        hardware_uid=f"uid-{device_id.hex[:12]}",
        name="Test device",
        hardware="esp32",
        firmware_version="1.0.0",
        status=status,
        active_descriptor_id=None,
        enrolled_at=NOW,
        last_seen_at=last_seen,
        created_at=NOW,
        updated_at=NOW,
    )
    # A descriptor row without FK to a real robotfile is enough for the state helpers only
    # when active_descriptor_id is null; interval defaults to 30.
    state = DeviceState(
        device_id=device_id,
        online=False,
        last_seen_at=last_seen,
        last_heartbeat_at=None,
        updated_at=NOW,
    )
    session.add(device)
    session.add(state)
    session.commit()
    return device_id


def test_threshold_is_max_of_twice_interval_and_floor(settings) -> None:
    assert online_threshold_s(30, settings) == 60
    assert online_threshold_s(5, settings) == 60
    assert online_threshold_s(100, settings) == 200
    assert online_threshold_s(600, settings) == 1200


def test_compute_online_boundary_exact_is_online_and_one_second_after_is_offline(settings) -> None:
    last_seen = NOW
    assert (
        compute_online(
            device_status="active",
            last_seen_at=last_seen,
            heartbeat_interval_s=30,
            settings=settings,
            now=NOW + timedelta(seconds=60),
        )
        is True
    )
    assert (
        compute_online(
            device_status="active",
            last_seen_at=last_seen,
            heartbeat_interval_s=30,
            settings=settings,
            now=NOW + timedelta(seconds=60, milliseconds=1),
        )
        is False
    )
    assert (
        compute_online(
            device_status="active",
            last_seen_at=last_seen,
            heartbeat_interval_s=100,
            settings=settings,
            now=NOW + timedelta(seconds=199),
        )
        is True
    )
    assert (
        compute_online(
            device_status="disabled",
            last_seen_at=NOW,
            heartbeat_interval_s=30,
            settings=settings,
            now=NOW,
        )
        is False
    )
    assert (
        compute_online(
            device_status="active",
            last_seen_at=None,
            heartbeat_interval_s=30,
            settings=settings,
            now=NOW,
        )
        is False
    )


def test_offline_sweep_marks_expired_devices_offline_and_logs_transition(
    settings, session_factory, caplog
) -> None:
    with session_factory() as session:
        device_id = _seed_device(session, last_seen=NOW)
        state = session.get(DeviceState, device_id)
        state.online = True
        session.commit()

    with session_factory() as session:
        # Still online at exact threshold.
        assert offline_sweep(session, settings, now=NOW + timedelta(seconds=60)) == []
        assert session.get(DeviceState, device_id).online is True

    caplog.set_level("INFO", logger="app.state.service")
    with session_factory() as session:
        transitions = offline_sweep(session, settings, now=NOW + timedelta(seconds=61))
    assert transitions == [device_id]
    with session_factory() as session:
        assert session.get(DeviceState, device_id).online is False
    assert any(getattr(record, "event", None) == "device_offline" for record in caplog.records)


def test_offline_sweep_never_marks_disabled_online(settings, session_factory) -> None:
    with session_factory() as session:
        device_id = _seed_device(session, status="disabled", last_seen=NOW)
        state = session.get(DeviceState, device_id)
        state.online = True
        session.commit()
    with session_factory() as session:
        offline_sweep(session, settings, now=NOW)
    with session_factory() as session:
        assert session.get(DeviceState, device_id).online is False


def test_touch_contact_logs_online_transition_on_contact(settings, session_factory, caplog) -> None:
    with session_factory() as session:
        device_id = _seed_device(session)
        device = session.get(Device, device_id)
        state = session.get(DeviceState, device_id)
        caplog.set_level("INFO", logger="app.state.service")
        touch_contact(session, device, state, settings=settings, now=NOW, heartbeat=True)
        session.commit()
    assert state.online is True
    assert state.last_heartbeat_at == NOW
    assert any(getattr(record, "event", None) == "device_online" for record in caplog.records)


def test_worker_heartbeat_is_upserted(settings, session_factory) -> None:
    from app.persistence.models import WorkerHeartbeat

    with session_factory() as session:
        update_worker_heartbeat(session, settings, now=NOW)
        update_worker_heartbeat(session, settings, now=NOW + timedelta(seconds=5))
    with session_factory() as session:
        rows = session.scalars(select(WorkerHeartbeat)).all()
        assert len(rows) == 1
        assert rows[0].last_seen_at == NOW + timedelta(seconds=5)
        assert rows[0].worker_id == settings.worker_id
