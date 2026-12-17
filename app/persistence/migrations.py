"""Programmatic Alembic migration runner used at controlled startup."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config

from app.config import Settings
from app.logging import get_logger

logger = get_logger(__name__)


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def build_alembic_config(settings: Settings) -> Config:
    root = project_root()
    ini_path = root / "alembic.ini"
    config = Config(str(ini_path))
    config.set_main_option("script_location", str(root / "migrations"))
    # Escape percent signs for ConfigParser interpolation.
    config.set_main_option("sqlalchemy.url", settings.database_dsn.replace("%", "%%"))
    config.attributes["database_url"] = settings.database_dsn
    return config


def run_migrations(settings: Settings) -> None:
    """Apply all pending Alembic migrations (idempotent)."""
    config = build_alembic_config(settings)
    logger.info("running database migrations", extra={"event": "migrations_start"})
    command.upgrade(config, "head")
    logger.info("database migrations complete", extra={"event": "migrations_done"})
