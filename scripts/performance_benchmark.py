"""Local synthetic M3 benchmark (SQLite + in-memory queue; dev/evidence only).

Not a substitute for the deployed LAN/PostgreSQL/broker soak. Measures local
ingest latency/throughput, duplicate idempotency and rollup query timings so the
performance report can state real measured numbers and gaps honestly.
"""

from __future__ import annotations

import json
import statistics
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.messaging.worker import IngestWorker  # noqa: E402
from app.persistence import Base, create_db_engine, create_session_factory  # noqa: E402
from app.persistence.models import Message, MessageRollupHourly  # noqa: E402
from app.stats.service import message_totals_by_day, message_totals_by_month, message_totals_by_year  # noqa: E402
from tests.support import FakeClock, MemoryQueue, RecordingPublisher, enroll_envelope  # noqa: E402


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * q))))
    return ordered[index]


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            _env_file=None,
            database_url=f"sqlite:///{tmp}/bench.db",
            run_migrations_on_startup=False,
            require_device_token=False,
            ingest_rate_limit_per_second=100000,
            ingest_rate_limit_burst=100000,
        )
        engine = create_db_engine(settings)
        Base.metadata.create_all(engine)
        session_factory = create_session_factory(engine)
        queue = MemoryQueue(settings, FakeClock())
        publisher = RecordingPublisher()
        worker = IngestWorker(
            session_factory,
            settings,
            publisher,
            clock=lambda: datetime.now(UTC),
        )
        robotfile = {
            "robotfile": "1",
            "name": "bench-device",
            "hardware": "esp32",
            "firmware_version": "1.0.0",
            "heartbeat_interval_s": 30,
            "channels": [
                {
                    "name": "telemetry",
                    "direction": "uplink",
                    "qos": 1,
                    "fields": [
                        {
                            "key": "temperature",
                            "type": "number",
                            "required": True,
                            "min": -40,
                            "max": 85,
                        }
                    ],
                }
            ],
            "commands": [],
        }
        queue.enqueue_topic("dm/v1/enroll", enroll_envelope("bench-device-001", robotfile))
        queue.drain(worker)
        device_id = publisher.published[0][1]["device_id"]
        message_count = 1000
        latencies_ms: list[float] = []
        started = time.perf_counter()
        for index in range(message_count):
            envelope = {
                "spec_version": "1",
                "message_id": str(uuid.uuid4()),
                "type": "channel_data",
                "device_id": device_id,
                "channel": "telemetry",
                "sent_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                "payload": {"temperature": round(20 + (index % 100) / 10, 2)},
            }
            queue.enqueue_topic(f"dm/v1/{device_id}/up/channel/telemetry", envelope)
            t0 = time.perf_counter()
            queue.drain(worker)
            latencies_ms.append((time.perf_counter() - t0) * 1000)
        elapsed = time.perf_counter() - started
        # Duplicate message_id must not create a second row.
        dupe_id = str(uuid.uuid4())
        for _ in range(2):
            queue.enqueue_topic(
                f"dm/v1/{device_id}/up/channel/telemetry",
                {
                    "spec_version": "1",
                    "message_id": dupe_id,
                    "type": "channel_data",
                    "device_id": device_id,
                    "channel": "telemetry",
                    "sent_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "payload": {"temperature": 21.0},
                },
            )
            queue.drain(worker)
        with session_factory() as session:
            rows_for_dupe = (
                session.query(Message).filter(Message.message_id == uuid.UUID(dupe_id)).count()
            )
            accepted_total = session.query(Message).filter(Message.outcome == "ok").count()
            rejected_total = session.query(Message).filter(Message.outcome == "rejected").count()

            # Seed 1 year of hourly rollups (single device/kind/channel) and time aggregation.
            base = datetime(2025, 12, 17, tzinfo=UTC)
            now = datetime(2026, 12, 17, tzinfo=UTC)
            session.add_all(
                [
                    MessageRollupHourly(
                        bucket=base + timedelta(hours=hour),
                        device_id=uuid.UUID(device_id),
                        kind="channel_data",
                        channel="telemetry",
                        count=1,
                    )
                    for hour in range(0, 365 * 24)
                ]
            )
            session.commit()
            t0 = time.perf_counter()
            day_totals = message_totals_by_day(session, now - timedelta(days=30), now)
            day_ms = (time.perf_counter() - t0) * 1000
            t0 = time.perf_counter()
            month_totals = message_totals_by_month(session, now - timedelta(days=365), now)
            month_ms = (time.perf_counter() - t0) * 1000
            t0 = time.perf_counter()
            year_totals = message_totals_by_year(session, now - timedelta(days=365 * 2), now)
            year_ms = (time.perf_counter() - t0) * 1000

        engine.dispose()
        result = {
            "environment": "local_sqlite_in_memory_queue_synthetic",
            "message_count": message_count,
            "ingest_seconds": round(elapsed, 3),
            "throughput_msg_per_s": round(message_count / elapsed, 1),
            "latency_ms": {
                "p50": round(percentile(latencies_ms, 0.50), 3),
                "p95": round(percentile(latencies_ms, 0.95), 3),
                "p99": round(percentile(latencies_ms, 0.99), 3),
                "avg": round(statistics.mean(latencies_ms), 3),
            },
            "duplicate_rows_for_same_message_id": rows_for_dupe,
            "accepted_messages_in_db": accepted_total,
            "rejected_messages_in_db": rejected_total,
            "rollup_query_ms": {
                "seeded_rows": 365 * 24,
                "day_30d": round(day_ms, 3),
                "month_12m": round(month_ms, 3),
                "year_2y": round(year_ms, 3),
            },
            "rollup_totals": {
                "days": len(day_totals),
                "months": len(month_totals),
                "years": len(year_totals),
            },
        }
        print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
