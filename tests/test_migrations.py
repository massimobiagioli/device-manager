from __future__ import annotations

import json

from alembic import command
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.catalog.service import robotfile_compatibility_error
from app.config import Settings
from app.descriptor.parser import parse_robotfile_yaml
from app.persistence import create_db_engine
from app.persistence.migrations import build_alembic_config, run_migrations
from app.persistence.models import Device, DeviceState, Firmware, Hardware, RobotFileVersion
from app.simulator.compiler import compile_firmware
from app.simulator.templates import build_template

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
    "mqtt_events",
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
        assert {"hardware_id", "code", "version", "description", "active"} <= {
            column["name"] for column in inspect(engine).get_columns("firmware")
        }
        firmware_uniques = {
            constraint["name"] for constraint in inspect(engine).get_unique_constraints("firmware")
        }
        assert "uq_firmware_code" in firmware_uniques
        firmware_indexes = {
            index["name"]: index["unique"] for index in inspect(engine).get_indexes("firmware")
        }
        assert firmware_indexes.get("ix_firmware_code") in (True, 1)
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
            assert set(hardware) == {"ESP8266", "RPI_PICO", "MOCK"}
            assert all(row.active for row in hardware.values())
            assert "ESP8266EX" in hardware["ESP8266"].description
            assert "RP2040" in hardware["RPI_PICO"].description
            assert "MOCK" in hardware["MOCK"].description

            firmware = {row.code: row for row in session.scalars(select(Firmware)).all()}
            assert set(firmware) == {"ESP826", "RPICO1", "MOCK01"}
            esp = firmware["ESP826"]
            pico = firmware["RPICO1"]
            mock_fw = firmware["MOCK01"]
            assert esp.hardware_id == hardware["ESP8266"].id
            assert pico.hardware_id == hardware["RPI_PICO"].id
            assert mock_fw.hardware_id == hardware["MOCK"].id
            assert esp.version == "1.0.0"
            assert pico.version == "1.0.0"
            assert mock_fw.version == "1.0.0"
            assert all(row.active for row in (esp, pico, mock_fw))
            assert "2016-06-23" in esp.description
            assert "2021-01-20" in pico.description
            assert "MOCK" in mock_fw.description
            assert len(esp.code) == 6 and esp.code.isalnum()
            assert len(pico.code) == 6 and pico.code.isalnum()
            assert len(mock_fw.code) == 6 and mock_fw.code.isalnum()
            versions = sorted(row.version for row in firmware.values())
            assert versions == ["1.0.0", "1.0.0", "1.0.0"]

            for hardware_code, version in (
                ("ESP8266", "1.0.0"),
                ("RPI_PICO", "1.0.0"),
                ("MOCK", "1.0.0"),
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

            mock_devices = session.scalars(select(Device).where(Device.hardware == "MOCK")).all()
            assert len(mock_devices) == 1
            assert len(session.scalars(select(Device)).all()) == 1
            device = mock_devices[0]
            assert device.hardware_uid == "mock-test-001"
            assert device.name == "Device test MOCK"
            assert device.hardware == "MOCK"
            assert device.firmware_version == "1.0.0"
            assert device.status == "active"
            assert device.compatibility_disabled is False
            assert device.active_descriptor_id is not None
            descriptor = session.get(RobotFileVersion, device.active_descriptor_id)
            assert descriptor is not None
            assert descriptor.device_id == device.id
            assert descriptor.version == 1
            assert descriptor.hardware == "MOCK"
            assert descriptor.firmware_version == "1.0.0"
            parsed_descriptor = parse_robotfile_yaml(descriptor.raw_yaml)
            assert parsed_descriptor.content_hash == descriptor.content_hash
            assert parsed_descriptor.canonical == descriptor.parsed
            assert parsed_descriptor.channel("telemetry") is not None
            assert parsed_descriptor.command_names() == ("set_relay", "read_sensor")
            assert robotfile_compatibility_error(session, parsed_descriptor) is None
            state = session.get(DeviceState, device.id)
            assert state is not None
            assert state.online is False
            assert state.last_seen_at is None

            template = build_template("MOCK", "1.0.0")
            assert template.language == "c"
            assert "ROBOTFILE_YAML" in template.code
            compiled = compile_firmware(
                hardware=template.hardware,
                firmware_version=template.firmware_version,
                language=template.language,
                code=template.code,
            )
            assert compiled.success is True
            assert compiled.diagnostics == []
    finally:
        engine.dispose()


def test_migration_0012_backfills_is_virtual_and_downgrades(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'virtual.db'}",
        run_migrations_on_startup=False,
    )
    config = build_alembic_config(settings)
    command.upgrade(config, "0011_mock_test_fixture")
    engine = create_db_engine(settings)
    virtual_device_id = "66666666-6666-4666-8666-666666666601"
    virtual_sim_id = "77777777-7777-4777-8777-777777777701"
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO devices (id, hardware_uid, name, hardware, firmware_version, "
                    "status, active_descriptor_id, enrolled_at, last_seen_at, "
                    "compatibility_disabled, created_at, updated_at) VALUES "
                    "(:id, :uid, :name, :hardware, :version, :status, NULL, "
                    "CURRENT_TIMESTAMP, NULL, :disabled, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {
                    "id": virtual_device_id.replace("-", ""),
                    "uid": "legacy-sim-01",
                    "name": "Legacy simulator",
                    "hardware": "MOCK",
                    "version": "1.0.0",
                    "status": "active",
                    "disabled": 0,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO simulator_devices (id, device_id, hardware, "
                    "firmware_version, language, code, circuit, compiled_checksum, "
                    "compiled_size_bytes, flashed_checksum, flashed_at, created_at, "
                    "updated_at) VALUES (:id, :device_id, :hardware, :version, 'c', "
                    "'int main(void){return 0;}', '{}', NULL, NULL, NULL, NULL, "
                    "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {
                    "id": virtual_sim_id.replace("-", ""),
                    "device_id": virtual_device_id.replace("-", ""),
                    "hardware": "MOCK",
                    "version": "1.0.0",
                },
            )

        command.upgrade(config, "head")
        with engine.connect() as connection:
            rows = dict(
                connection.execute(text("SELECT hardware_uid, is_virtual FROM devices")).all()
            )
            assert rows["legacy-sim-01"] in (True, 1)
            assert rows["mock-test-001"] in (False, 0)
        columns = {column["name"] for column in inspect(engine).get_columns("devices")}
        assert "is_virtual" in columns
        indexes = {index["name"] for index in inspect(engine).get_indexes("devices")}
        assert "ix_devices_is_virtual" in indexes

        command.downgrade(config, "0011_mock_test_fixture")
        columns = {column["name"] for column in inspect(engine).get_columns("devices")}
        assert "is_virtual" not in columns
        indexes = {index["name"] for index in inspect(engine).get_indexes("devices")}
        assert "ix_devices_is_virtual" not in indexes

        command.upgrade(config, "head")
        with engine.connect() as connection:
            rows = dict(
                connection.execute(text("SELECT hardware_uid, is_virtual FROM devices")).all()
            )
            assert rows["legacy-sim-01"] in (True, 1)
            assert rows["mock-test-001"] in (False, 0)
    finally:
        engine.dispose()


def test_migration_0013_backfills_mqtt_events_and_downgrades(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'mqtt.db'}",
        run_migrations_on_startup=False,
    )
    config = build_alembic_config(settings)
    command.upgrade(config, "0012_device_is_virtual")
    engine = create_db_engine(settings)
    device_hex = "88888888888848888888888888888801"
    message_hex = "99999999999949999999999999999901"
    command_hex = "aaaaaaaaaaaa4aaa8aaaaaaaaaaaaa01"
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO devices (id, hardware_uid, name, hardware, firmware_version, "
                    "status, active_descriptor_id, enrolled_at, last_seen_at, "
                    "compatibility_disabled, is_virtual, created_at, updated_at) VALUES "
                    "(:id, 'mqtt-legacy-001', 'Legacy MQTT', 'MOCK', '1.0.0', 'active', "
                    "NULL, '2026-12-18 10:00:00', NULL, 0, 0, "
                    "'2026-12-18 10:00:00', '2026-12-18 10:00:00')"
                ),
                {"id": device_hex},
            )
            connection.execute(
                text(
                    "INSERT INTO messages (id, device_id, message_id, dedupe_key, kind, "
                    "channel, topic, payload, received_at, outcome, error) VALUES "
                    "(1, :device_id, :message_id, :dedupe, 'channel_data', 'telemetry', "
                    "'dm/v1/' || :device_str || '/up/channel/telemetry', "
                    ":payload, '2026-12-18 10:01:00', 'ok', NULL)"
                ),
                {
                    "device_id": device_hex,
                    "message_id": message_hex,
                    "dedupe": f"{device_hex}:{message_hex}",
                    "device_str": "88888888-8888-4888-8888-888888888801",
                    "payload": json.dumps({"temperature": 21.5, "password": "legacy-secret"}),
                },
            )
            connection.execute(
                text(
                    "INSERT INTO commands (id, device_id, descriptor_id, name, params, status, "
                    "issued_by, issued_at, sent_at, acked_at, completed_at, expires_at, "
                    "result, error, attempts, dispatch_attempts, late_result, "
                    "late_result_at, retry_of_id) VALUES "
                    "(:id, :device_id, NULL, 'set_relay', :params, 'sent', 'operator', "
                    "'2026-12-18 10:02:00', '2026-12-18 10:02:01', NULL, NULL, "
                    "'2026-12-18 10:02:10', NULL, NULL, 1, 1, NULL, NULL, NULL)"
                ),
                {
                    "id": command_hex,
                    "device_id": device_hex,
                    "params": json.dumps({"on": True, "token": "command-secret"}),
                },
            )

        command.upgrade(config, "head")
        with engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        "SELECT direction, kind, outcome, payload, message_id, command_id, topic, "
                        "error FROM mqtt_events ORDER BY id ASC"
                    )
                )
                .mappings()
                .all()
            )
            assert len(rows) == 2
            inbound, outbound = rows
            assert inbound["direction"] == "in"
            assert inbound["kind"] == "channel_data"
            assert inbound["outcome"] == "ok"
            inbound_payload = json.loads(inbound["payload"])
            assert inbound_payload["temperature"] == 21.5
            assert inbound_payload["password"] == "********"
            assert "legacy-secret" not in inbound["payload"]
            assert inbound["message_id"] is not None
            assert outbound["direction"] == "out"
            assert outbound["kind"] == "command"
            assert outbound["outcome"] == "sent"
            assert outbound["command_id"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa01"
            assert outbound["topic"].endswith("/down/command")
            outbound_payload = json.loads(outbound["payload"])
            assert outbound_payload["name"] == "set_relay"
            assert outbound_payload["params"]["on"] is True
            assert outbound_payload["params"]["token"] == "********"
            assert "command-secret" not in outbound["payload"]
            indexes = {index["name"] for index in inspect(engine).get_indexes("mqtt_events")}
            assert {
                "ix_mqtt_events_device_id_id",
                "ix_mqtt_events_recorded_at",
                "uq_mqtt_events_inbound_message",
                "uq_mqtt_events_out_command",
            } <= indexes

        command.downgrade(config, "0012_device_is_virtual")
        assert "mqtt_events" not in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        assert "mqtt_events" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
