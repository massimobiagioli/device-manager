from __future__ import annotations

from sqlalchemy import inspect

from app.config import Settings
from app.persistence import create_db_engine
from app.persistence.migrations import run_migrations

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
