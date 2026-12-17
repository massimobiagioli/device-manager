"""Alembic environment for Device Manager."""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool

from app.config import Settings
from app.persistence import models  # noqa: F401  (register metadata)
from app.persistence.base import Base

config = context.config

target_metadata = Base.metadata

database_url = config.attributes.get("database_url")
if not database_url:
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        database_url = configured.replace("%%", "%")
    else:
        database_url = Settings().database_dsn


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Use the raw URL directly: engine_from_config would pass the
    # ConfigParser-escaped value through and turn URL-encoded passwords into
    # literal percent sequences (e.g. %21 became %%21).
    connectable = create_engine(database_url, poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
