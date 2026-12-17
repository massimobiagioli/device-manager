"""Database engine and session factory helpers."""

from __future__ import annotations

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings


def is_sqlite_url(url: str) -> bool:
    return url.startswith("sqlite")


def create_db_engine(settings: Settings) -> Engine:
    url = settings.database_dsn
    connect_args: dict[str, object] = {}
    if is_sqlite_url(url):
        # SQLite connections are shared between TestClient/worker threads.
        connect_args["check_same_thread"] = False
    engine = create_engine(url, connect_args=connect_args)
    if is_sqlite_url(url):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
