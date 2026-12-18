from __future__ import annotations

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.catalog.service import robotfile_compatibility_error
from app.config import Settings
from app.descriptor.parser import parse_robotfile_yaml
from app.persistence import create_db_engine
from app.persistence.migrations import run_migrations
from app.persistence.models import Firmware, Hardware

EXPECTED_TABLES = {
    "alembic_version",
    "commands",
    "device_credentials",
    "device_state",
    "devices",
    "firmware",
    "fleet_rollup_hourly",
    "fleet_samples_minute",
    "hardware",
    "message_rollup_hourly",
    "messages",
    "robotfiles",
    "simulator_devices",
    "simulator_playbooks",
    "worker_heartbeats",
}


def test_alembic_upgrade_is_idempotent_on_sqlite(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'migrate.db'}",
        run_migrations_on_startup=False,
    )
    run_migrations(settings)
    run_migrations(settings)
    engine = create_db_engine(settings)
    try:
        assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES
        columns = {column["name"] for column in inspect(engine).get_columns("messages")}
        assert {"device_id", "message_id", "dedupe_key", "kind", "outcome", "error"} <= columns
        unique_names = {
            constraint["name"] for constraint in inspect(engine).get_unique_constraints("messages")
        }
        assert "uq_messages_dedupe_key" in unique_names
        assert "uq_messages_device_message" in unique_names
        command_columns = {column["name"] for column in inspect(engine).get_columns("commands")}
        assert {
            "late_result",
            "late_result_at",
            "retry_of_id",
            "dispatch_attempts",
        } <= command_columns
        sample_columns = {
            column["name"] for column in inspect(engine).get_columns("fleet_samples_minute")
        }
        assert "rejected_count" in sample_columns
        message_indexes = {index["name"] for index in inspect(engine).get_indexes("messages")}
        assert "ix_messages_received_at" in message_indexes
        command_indexes = {index["name"] for index in inspect(engine).get_indexes("commands")}
        assert {"ix_commands_issued_at", "ix_commands_retry_of"} <= command_indexes
        state_columns = {column["name"] for column in inspect(engine).get_columns("device_state")}
        assert "contact_required_from" in state_columns
        assert {"code", "description", "active"} <= {
            column["name"] for column in inspect(engine).get_columns("hardware")
        }
        assert {"hardware_id", "version", "description", "active"} <= {
            column["name"] for column in inspect(engine).get_columns("firmware")
        }
        assert "compatibility_disabled" in {
            column["name"] for column in inspect(engine).get_columns("devices")
        }
        simulator_columns = {
            column["name"] for column in inspect(engine).get_columns("simulator_devices")
        }
        assert {
            "device_id",
            "hardware",
            "firmware_version",
            "language",
            "code",
            "circuit",
            "compiled_checksum",
            "flashed_checksum",
            "flashed_at",
        } <= simulator_columns
        playbook_columns = {
            column["name"] for column in inspect(engine).get_columns("simulator_playbooks")
        }
        assert {
            "project_key",
            "revision",
            "content_hash",
            "manifest",
            "html_text",
            "pdf_bytes",
            "pdf_checksum",
            "storage_path",
        } <= playbook_columns
    finally:
        engine.dispose()


def test_alembic_upgrade_accepts_percent_encoded_url(tmp_path) -> None:
    target_dir = tmp_path / "encoded dir"
    db_file = target_dir / "migrate.db"
    target_dir.mkdir()
    encoded_url = f"sqlite:///{str(db_file).replace(' ', '%20')}"
    settings = Settings(
        _env_file=None,
        database_url=encoded_url,
        run_migrations_on_startup=False,
    )
    run_migrations(settings)
    engine = create_db_engine(settings)
    try:
        assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES
    finally:
        engine.dispose()
    assert db_file.exists()


def test_alembic_seeds_reliable_catalog_fixtures(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'fixtures.db'}",
        run_migrations_on_startup=False,
    )
    run_migrations(settings)
    engine = create_db_engine(settings)
    try:
        with Session(engine) as session:
            hardware = {row.code: row for row in session.scalars(select(Hardware)).all()}
            assert set(hardware) == {"ESP8266", "RPI_PICO", "ESP32_C3"}
            assert all(row.active for row in hardware.values())
            assert "ESP8266EX" in hardware["ESP8266"].description
            assert "RP2040" in hardware["RPI_PICO"].description
            assert "RISC-V" in hardware["ESP32_C3"].description

            firmware = {
                (row.hardware_id, row.version): row
                for row in session.scalars(select(Firmware)).all()
            }
            esp_versions = {
                version: firmware[(hardware["ESP8266"].id, version)]
                for version in ("1.0.0", "1.1.0")
            }
            pico_versions = {
                version: firmware[(hardware["RPI_PICO"].id, version)]
                for version in ("1.0.0", "1.1.0")
            }
            esp32_c3_versions = {
                version: firmware[(hardware["ESP32_C3"].id, version)]
                for version in ("1.0.0", "1.1.0")
            }
            assert all(
                row.active
                for row in (
                    *esp_versions.values(),
                    *pico_versions.values(),
                    *esp32_c3_versions.values(),
                )
            )
            assert "2016-06-23" in esp_versions["1.0.0"].description
            assert "2023-03-20" in esp_versions["1.1.0"].description
            assert "2021-01-20" in pico_versions["1.0.0"].description
            assert "2026-09-04" in pico_versions["1.1.0"].description
            assert "2025-09-01" in esp32_c3_versions["1.0.0"].description
            assert "2026-11-16" in esp32_c3_versions["1.1.0"].description
            for hardware_code in ("ESP8266", "RPI_PICO", "ESP32_C3"):
                versions = sorted(
                    row.version
                    for row in firmware.values()
                    if row.hardware_id == hardware[hardware_code].id
                )
                assert versions == ["1.0.0", "1.1.0"]

            for hardware_code, version in (
                ("ESP8266", "1.0.0"),
                ("ESP8266", "1.1.0"),
                ("RPI_PICO", "1.0.0"),
                ("RPI_PICO", "1.1.0"),
                ("ESP32_C3", "1.0.0"),
                ("ESP32_C3", "1.1.0"),
            ):
                document = (
                    "robotfile: '1'\n"
                    "name: fixture-check\n"
                    f"hardware: {hardware_code}\n"
                    f"firmware_version: '{version}'\n"
                    "heartbeat_interval_s: 30\n"
                    "channels:\n"
                    "  - name: telemetry\n"
                    "    direction: uplink\n"
                    "    qos: 1\n"
                    "    fields:\n"
                    "      - key: temperature\n"
                    "        type: number\n"
                    "        required: true\n"
                    "commands: []\n"
                )
                robotfile = parse_robotfile_yaml(document)
                assert robotfile_compatibility_error(session, robotfile) is None
    finally:
        engine.dispose()
