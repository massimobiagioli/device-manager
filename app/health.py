"""Health check helpers."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.clock import Clock, ensure_utc, iso_utc, utcnow
from app.config import Settings
from app.persistence.models import WorkerHeartbeat

QueueHealthCheck = Callable[[], tuple[bool, str]]


def check_database(session_factory: sessionmaker[Session]) -> tuple[bool, str]:
    try:
        with session_factory() as session:
            session.execute(text("SELECT 1"))
        return True, "ok"
    except Exception:
        return False, "error"


def worker_liveness(
    session_factory: sessionmaker[Session],
    settings: Settings,
    clock: Clock = utcnow,
) -> dict[str, object]:
    now = ensure_utc(clock())
    assert now is not None
    try:
        with session_factory() as session:
            row = session.scalar(
                select(WorkerHeartbeat).order_by(WorkerHeartbeat.last_seen_at.desc()).limit(1)
            )
    except Exception:
        return {"alive": False, "status": "unknown", "last_seen_at": None}

    if row is None:
        return {"alive": False, "status": "unknown", "last_seen_at": None}
    last_seen = ensure_utc(row.last_seen_at)
    assert last_seen is not None
    age = (now - last_seen).total_seconds()
    alive = age <= settings.worker_stale_after_s
    return {
        "alive": alive,
        "status": "ok" if alive else "stale",
        "worker_id": row.worker_id,
        "last_seen_at": iso_utc(last_seen),
    }


def health_payload(
    *,
    session_factory: sessionmaker[Session],
    settings: Settings,
    queue_check: QueueHealthCheck,
    clock: Clock = utcnow,
) -> tuple[int, dict[str, object]]:
    db_ok, db_detail = check_database(session_factory)
    try:
        queue_ok, queue_detail = queue_check()
    except Exception:
        queue_ok, queue_detail = False, "unavailable"
    worker = worker_liveness(session_factory, settings, clock)
    healthy = db_ok and queue_ok
    payload = {
        "status": "ok" if healthy else "unavailable",
        "checks": {
            "database": {"status": "ok" if db_ok else "error", "detail": db_detail},
            "queue": {"status": "ok" if queue_ok else "error", "detail": queue_detail},
        },
        "worker": worker,
        "auth": {"enabled": settings.api_auth_enabled},
    }
    return (200 if healthy else 503), payload
