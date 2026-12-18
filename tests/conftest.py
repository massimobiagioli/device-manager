from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.descriptor import parse_robotfile_yaml
from app.main import create_app
from app.persistence import Base, create_db_engine, create_session_factory
from app.persistence.models import Firmware, Hardware
from tests.support import (
    FakeClock,
    MemoryCommandPublisher,
    MemoryCommandQueue,
    RecordingPublisher,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "robotfiles"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        run_migrations_on_startup=False,
        retry_backoff_seconds="1,5,25",
        worker_max_attempts=3,
        worker_stale_after_s=30.0,
        queue_health_timeout_s=0.1,
        frontend_dist_dir=str(tmp_path / "no-frontend-dist"),
        require_device_token=False,
        ingest_rate_limit_per_second=1000.0,
        ingest_rate_limit_burst=1000,
        enroll_rate_limit_per_second=1000.0,
        enroll_rate_limit_burst=1000,
        enroll_global_rate_limit_per_second=1000.0,
        enroll_global_rate_limit_burst=1000,
        command_dispatch_backoff_s=0.0,
    )


@pytest.fixture
def engine(settings):
    engine = create_db_engine(settings)
    Base.metadata.create_all(engine)
    # Baseline catalog for existing enrollment/command tests. New catalog tests
    # create their own dedicated codes and versions.
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        hardware = {
            "esp32": Hardware(code="esp32", description="ESP32 test hardware", active=True),
            "rpi_pico": Hardware(
                code="rpi_pico", description="Raspberry Pi Pico test hardware", active=True
            ),
        }
        session.add_all(hardware.values())
        session.flush()
        versions = {
            "esp32": ["0.9.0", "1.0.0", "1.1.0", "1.2.0", "1.10.0"],
            "rpi_pico": ["1.0.0", "1.2.0"],
        }
        for code, firmware_versions in versions.items():
            for index, version in enumerate(firmware_versions, start=1):
                session.add(
                    Firmware(
                        hardware_id=hardware[code].id,
                        code=f"{code[:3]}{index:03d}".upper(),
                        version=version,
                        description=f"{code} {version} test firmware",
                        active=True,
                    )
                )
        session.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(engine):
    return create_session_factory(engine)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def robotfile():
    return parse_robotfile_yaml((FIXTURES / "valid_example.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def publisher() -> RecordingPublisher:
    return RecordingPublisher()


@pytest.fixture
def command_queue(settings, clock) -> MemoryCommandQueue:
    return MemoryCommandQueue(settings, clock)


@pytest.fixture
def command_publisher(command_queue) -> MemoryCommandPublisher:
    return MemoryCommandPublisher(command_queue)


@pytest.fixture
def client(settings, engine, session_factory, clock, publisher, command_publisher) -> TestClient:
    app = create_app(
        settings,
        engine=engine,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        command_publisher=command_publisher,
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app, headers={"X-Device-Manager-CSRF": "1"}) as test_client:
        yield test_client
