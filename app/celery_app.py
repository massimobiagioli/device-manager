"""Celery application for asynchronous device-message processing.

The raw MQTT bridge queues (``dm.ingest`` and ``dm.commands``) stay the durable
ingress boundary. The small ``app.ingest_gateway`` relay forwards raw deliveries
as JSON Celery tasks onto ``dm.celery``; Celery workers execute the domain
handlers and Celery Beat schedules the periodic maintenance jobs.
"""

from __future__ import annotations

import ssl
from typing import Any
from urllib.parse import quote

from celery import Celery
from kombu import Queue

from app.config import Settings, get_settings

INGEST_TASK_NAME = "device_manager.ingest_message"
COMMAND_TASK_NAME = "device_manager.dispatch_command"
WORKER_HEARTBEAT_TASK_NAME = "device_manager.worker_heartbeat"
OFFLINE_SWEEP_TASK_NAME = "device_manager.offline_sweep"
COMMAND_TIMEOUT_SWEEP_TASK_NAME = "device_manager.command_timeout_sweep"
STATS_ROLLUPS_TASK_NAME = "device_manager.stats_rollups"
FLEET_SAMPLE_TASK_NAME = "device_manager.fleet_sample"
RETENTION_PRUNE_TASK_NAME = "device_manager.retention_prune"


def build_broker_url(settings: Settings, *, strict: bool = True) -> str:
    """Build the AMQP(S) broker URL without ever logging credentials."""
    if settings.queue_requires_tls and not settings.queue_tls_enabled:
        raise RuntimeError("RabbitMQ TLS is required for non-local brokers")
    username = settings.queue_username
    password = settings.queue_password.get_secret_value()
    if strict and (not username or not password):
        raise RuntimeError("RabbitMQ credentials are not configured")
    scheme = "amqps" if settings.queue_tls_enabled else "amqp"
    auth = ""
    if username or password:
        auth = f"{quote(username, safe='')}:{quote(password, safe='')}@"
    vhost = settings.queue_vhost or "/"
    path = "//" if vhost == "/" else "/" + quote(vhost, safe="")
    return f"{scheme}://{auth}{settings.queue_host}:{settings.queue_port}{path}"


def build_celery_config(settings: Settings, *, strict: bool = True) -> dict[str, Any]:
    """Return the Celery configuration derived from runtime settings."""
    queue = settings.celery_queue
    config: dict[str, Any] = {
        "broker_url": build_broker_url(settings, strict=strict),
        "broker_connection_retry": True,
        "broker_connection_retry_on_startup": True,
        "broker_connection_timeout": settings.queue_health_timeout_s,
        "broker_heartbeat": 30,
        "broker_transport_options": {"confirm_publish": True},
        "task_default_queue": queue,
        "task_default_exchange": queue,
        "task_default_exchange_type": "direct",
        "task_default_routing_key": queue,
        "task_queues": (Queue(queue, durable=True, auto_delete=False),),
        "task_serializer": "json",
        "result_serializer": "json",
        "accept_content": ["json"],
        "task_ignore_result": True,
        "task_acks_late": True,
        "task_reject_on_worker_lost": True,
        "worker_prefetch_multiplier": 1,
        "worker_concurrency": settings.celery_worker_concurrency,
        "worker_hijack_root_logger": False,
        "worker_enable_remote_control": False,
        "timezone": "UTC",
        "enable_utc": True,
        "imports": ("app.tasks",),
        "beat_schedule": beat_schedule(settings),
    }
    if settings.queue_tls_enabled:
        config["broker_use_ssl"] = {
            "ca_certs": settings.queue_tls_ca_path,
            "cert_reqs": ssl.CERT_REQUIRED,
            "server_hostname": settings.queue_host,
        }
    return config


def beat_schedule(settings: Settings) -> dict[str, dict[str, Any]]:
    """Periodic maintenance tasks formerly run by the custom worker loop."""
    queue = settings.celery_queue

    def entry(task: str, interval_s: float) -> dict[str, Any]:
        return {
            "task": task,
            "schedule": float(interval_s),
            "options": {"queue": queue},
        }

    return {
        "worker-heartbeat": entry(WORKER_HEARTBEAT_TASK_NAME, settings.worker_health_interval_s),
        "offline-sweep": entry(OFFLINE_SWEEP_TASK_NAME, settings.offline_sweep_interval_s),
        "command-timeout-sweep": entry(
            COMMAND_TIMEOUT_SWEEP_TASK_NAME,
            settings.command_timeout_sweep_interval_s,
        ),
        "stats-rollups": entry(STATS_ROLLUPS_TASK_NAME, settings.rollup_interval_s),
        "fleet-sample": entry(FLEET_SAMPLE_TASK_NAME, settings.fleet_sample_interval_s),
        "retention-prune": entry(RETENTION_PRUNE_TASK_NAME, settings.retention_interval_s),
    }


def create_celery_app(settings: Settings, *, strict: bool = True) -> Celery:
    app = Celery("device_manager")
    app.conf.update(build_celery_config(settings, strict=strict))
    return app


# Module-level app for ``celery -A app.celery_app``. Credentials are validated
# by worker/beat startup signals and by the gateway before consuming; tests can
# import this module without production secrets.
celery_app = create_celery_app(get_settings(), strict=False)
