"""FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.devices import router as devices_router
from app.api.errors import install_error_handlers
from app.clock import Clock, utcnow
from app.config import Settings, get_settings
from app.health import QueueHealthCheck, health_payload
from app.logging import configure_logging
from app.messaging.rabbitmq import RabbitMQTransport
from app.persistence.migrations import run_migrations
from app.persistence.session import create_db_engine, create_session_factory


def create_app(
    settings: Settings | None = None,
    *,
    engine=None,
    session_factory=None,
    queue_health_check: QueueHealthCheck | None = None,
    clock: Clock = utcnow,
    run_startup_migrations: bool | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    if session_factory is not None:
        engine = session_factory.kw.get("bind") if engine is None else engine
        resolved_engine = engine
    else:
        resolved_engine = engine or create_db_engine(settings)
        session_factory = create_session_factory(resolved_engine)

    queue_check = queue_health_check or (lambda: RabbitMQTransport.check_health(settings))

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        configure_logging(settings.log_level)
        should_migrate = (
            settings.run_migrations_on_startup
            if run_startup_migrations is None
            else run_startup_migrations
        )
        if should_migrate:
            run_migrations(settings)
        yield

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Device Manager IoT server",
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.engine = resolved_engine
    application.state.session_factory = session_factory
    application.state.queue_health_check = queue_check
    application.state.clock = clock

    install_error_handlers(application)
    application.include_router(devices_router)

    @application.get("/health", tags=["health"])
    def health(request: Request) -> JSONResponse:
        status_code, payload = health_payload(
            session_factory=request.app.state.session_factory,
            settings=request.app.state.settings,
            queue_check=request.app.state.queue_health_check,
            clock=request.app.state.clock,
        )
        return JSONResponse(status_code=status_code, content=payload)

    return application


app = create_app()
