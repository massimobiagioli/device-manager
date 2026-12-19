"""FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.assistant import router as assistant_router
from app.api.catalog import router as catalog_router
from app.api.commands import router as commands_router
from app.api.devices import router as devices_router
from app.api.errors import install_error_handlers
from app.api.mqtt_monitor import router as mqtt_monitor_router
from app.api.ops import router as ops_router
from app.api.playbook import router as playbook_router
from app.api.simulator import router as simulator_router
from app.catalog.service import reconcile_device_compatibility
from app.clock import Clock, utcnow
from app.config import Settings, get_settings
from app.frontend import mount_frontend
from app.health import QueueHealthCheck, health_payload
from app.logging import configure_logging, get_logger
from app.messaging.dlq import RabbitDLQStore
from app.messaging.rabbitmq import RabbitCommandPublisher, RabbitMQTransport
from app.persistence.migrations import run_migrations
from app.persistence.session import create_db_engine, create_session_factory
from app.security import install_security_middleware

logger = get_logger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    engine=None,
    session_factory=None,
    queue_health_check: QueueHealthCheck | None = None,
    command_publisher=None,
    dlq_store=None,
    clock: Clock = utcnow,
    run_startup_migrations: bool | None = None,
    assistant_model=None,
) -> FastAPI:
    settings = settings or get_settings()
    if session_factory is not None:
        engine = session_factory.kw.get("bind") if engine is None else engine
        resolved_engine = engine
    else:
        resolved_engine = engine or create_db_engine(settings)
        session_factory = create_session_factory(resolved_engine)

    queue_check = queue_health_check or (lambda: RabbitMQTransport.check_health(settings))
    resolved_command_publisher = command_publisher or RabbitCommandPublisher(settings)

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
        with session_factory() as session:
            try:
                reconcile_device_compatibility(session, actor="system:startup")
            except Exception as exc:
                session.rollback()
                logger.warning(
                    "startup compatibility reconciliation skipped",
                    extra={
                        "event": "startup_reconcile_failed",
                        "error": type(exc).__name__,
                    },
                )
        try:
            yield
        finally:
            close_publisher = getattr(resolved_command_publisher, "close", None)
            if callable(close_publisher):
                close_publisher()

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
    application.state.command_publisher = resolved_command_publisher
    application.state.dlq_store = dlq_store or RabbitDLQStore(settings)
    application.state.clock = clock
    application.state.assistant_model = assistant_model

    install_error_handlers(application)
    install_security_middleware(application, settings)
    application.include_router(catalog_router)
    application.include_router(devices_router)
    application.include_router(mqtt_monitor_router)
    application.include_router(commands_router)
    application.include_router(ops_router)
    application.include_router(simulator_router)
    application.include_router(assistant_router)
    application.include_router(playbook_router)

    @application.get("/health", tags=["health"])
    def health(request: Request) -> JSONResponse:
        status_code, payload = health_payload(
            session_factory=request.app.state.session_factory,
            settings=request.app.state.settings,
            queue_check=request.app.state.queue_health_check,
            clock=request.app.state.clock,
        )
        return JSONResponse(status_code=status_code, content=payload)

    @application.get("/health/live", tags=["health"])
    def health_live() -> JSONResponse:
        return JSONResponse(status_code=200, content={"status": "ok"})

    @application.get("/health/ready", tags=["health"])
    def health_ready(request: Request) -> JSONResponse:
        status_code, payload = health_payload(
            session_factory=request.app.state.session_factory,
            settings=request.app.state.settings,
            queue_check=request.app.state.queue_health_check,
            clock=request.app.state.clock,
        )
        return JSONResponse(status_code=status_code, content=payload)

    # Mount last so /api, /health, /docs and /openapi.json always win.
    mount_frontend(application, settings.frontend_dist_dir)
    return application


app = create_app()
