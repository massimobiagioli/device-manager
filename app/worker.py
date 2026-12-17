"""Worker process entry point: consume dm.ingest and run periodic sweeps."""

from __future__ import annotations

import signal
import threading
import time
from types import FrameType

from app.clock import utcnow
from app.commands.dispatcher import CommandDispatcher
from app.commands.service import command_timeout_sweep
from app.config import Settings, get_settings
from app.logging import configure_logging, get_logger, sanitize_text
from app.messaging.mqtt import MqttPublisher, PahoMqttPublisher
from app.messaging.rabbitmq import RabbitMQTransport
from app.messaging.worker import IngestWorker
from app.persistence.session import create_db_engine, create_session_factory
from app.state.service import offline_sweep, update_worker_heartbeat
from app.stats.service import (
    prune_retention,
    recompute_fleet_rollups,
    recompute_message_rollups,
    record_fleet_sample,
)

logger = get_logger(__name__)


def run_worker(
    settings: Settings,
    *,
    publisher: MqttPublisher | None = None,
    stop_event: threading.Event | None = None,
    transport: RabbitMQTransport | None = None,
) -> None:
    """Run the ingest consumer and periodic sweeps until stopped."""
    configure_logging(settings.log_level)
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    mqtt_publisher = publisher or PahoMqttPublisher(settings)
    queue_transport = transport or RabbitMQTransport(settings)
    worker = IngestWorker(session_factory, settings, mqtt_publisher, clock=utcnow)
    command_dispatcher = CommandDispatcher(session_factory, settings, mqtt_publisher, clock=utcnow)
    stop = stop_event or threading.Event()

    if stop_event is None:

        def _handle_signal(signum: int, frame: FrameType | None) -> None:
            logger.info(
                "worker stop signal received", extra={"event": "worker_stop", "signal": signum}
            )
            stop.set()

        signal.signal(signal.SIGTERM, _handle_signal)
        signal.signal(signal.SIGINT, _handle_signal)

    def _on_message(delivery, ops) -> None:
        try:
            worker.process_delivery(delivery, ops)
        except Exception as exc:
            logger.error(
                "unhandled error in consumer callback",
                extra={
                    "event": "consumer_callback_error",
                    "routing_key": delivery.routing_key,
                    "error": sanitize_text(f"{type(exc).__name__}: {exc}")[:300],
                },
            )

    def _on_command(delivery, ops) -> None:
        try:
            command_dispatcher.process_delivery(delivery, ops)
        except Exception as exc:
            logger.error(
                "unhandled error in command consumer callback",
                extra={
                    "event": "command_callback_error",
                    "error": sanitize_text(f"{type(exc).__name__}: {exc}")[:300],
                },
            )

    reconnect_delay = 1.0
    last_heartbeat = 0.0
    last_sweep = 0.0
    last_command_sweep = 0.0
    last_rollup = 0.0
    last_fleet_sample = 0.0
    last_retention = 0.0
    logger.info("worker starting", extra={"event": "worker_start", "worker_id": settings.worker_id})
    try:
        while not stop.is_set():
            try:
                queue_transport.connect()
                queue_transport.declare_topology()
                queue_transport.start_consuming(_on_message, _on_command)
                reconnect_delay = 1.0
                logger.info("worker connected to queue", extra={"event": "worker_connected"})
                while not stop.is_set():
                    queue_transport.process_events(timeout=1.0)
                    now_mono = time.monotonic()
                    if now_mono - last_heartbeat >= settings.worker_health_interval_s:
                        with session_factory() as session:
                            try:
                                update_worker_heartbeat(session, settings)
                            except Exception:
                                session.rollback()
                                raise
                        last_heartbeat = now_mono
                    if now_mono - last_sweep >= settings.offline_sweep_interval_s:
                        with session_factory() as session:
                            try:
                                offline_sweep(session, settings)
                            except Exception:
                                session.rollback()
                                raise
                        last_sweep = now_mono
                    if now_mono - last_command_sweep >= settings.command_timeout_sweep_interval_s:
                        with session_factory() as session:
                            try:
                                command_timeout_sweep(session, settings, now=utcnow())
                            except Exception:
                                session.rollback()
                                raise
                        last_command_sweep = now_mono
                    if now_mono - last_rollup >= settings.rollup_interval_s:
                        with session_factory() as session:
                            try:
                                now = utcnow()
                                recompute_message_rollups(session, settings, now=now)
                                recompute_fleet_rollups(session, settings, now=now)
                            except Exception:
                                session.rollback()
                                raise
                        last_rollup = now_mono
                    if now_mono - last_fleet_sample >= settings.fleet_sample_interval_s:
                        dlq_depth = 0
                        try:
                            dlq_depth = RabbitMQTransport.queue_depth(settings, settings.ingest_dlq)
                        except Exception:
                            dlq_depth = 0
                        with session_factory() as session:
                            try:
                                record_fleet_sample(
                                    session,
                                    settings,
                                    now=utcnow(),
                                    dlq_depth=dlq_depth,
                                )
                            except Exception:
                                session.rollback()
                                raise
                        last_fleet_sample = now_mono
                    if now_mono - last_retention >= settings.retention_interval_s:
                        with session_factory() as session:
                            try:
                                prune_retention(session, settings, now=utcnow())
                            except Exception:
                                session.rollback()
                                raise
                        last_retention = now_mono
            except Exception as exc:
                if stop.is_set():
                    break
                logger.warning(
                    "worker queue connection failed; retrying",
                    extra={
                        "event": "worker_queue_error",
                        "error": sanitize_text(f"{type(exc).__name__}: {exc}")[:300],
                        "retry_in_s": reconnect_delay,
                    },
                )
                queue_transport.close()
                stop.wait(reconnect_delay)
                reconnect_delay = min(reconnect_delay * 2, 30.0)
    finally:
        queue_transport.close()
        mqtt_publisher.close()
        logger.info("worker stopped", extra={"event": "worker_stop"})


def main() -> None:
    run_worker(get_settings())


if __name__ == "__main__":
    main()
