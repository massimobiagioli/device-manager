"""Application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class Settings(BaseSettings):
    """Runtime configuration. Real secret values come only from the environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "device-manager"
    app_version: str = "0.1.0"
    environment: str = "development"
    log_level: str = "INFO"

    database_url: SecretStr = SecretStr("sqlite:///./device-manager.db")
    run_migrations_on_startup: bool = True

    # API limits and trusted gateway identity
    api_page_default: int = Field(default=20, ge=1)
    api_page_max: int = Field(default=100, ge=1)
    max_normal_payload_bytes: int = 16 * 1024
    max_descriptor_payload_bytes: int = 64 * 1024
    max_robotfile_bytes: int = 64 * 1024
    max_request_body_bytes: int = 64 * 1024

    # Single-user console: no operator login or HTTP Basic challenge. CSRF
    # protection is always enforced on unsafe methods via same-origin
    # Origin/Sec-Fetch-Site checks plus this custom header.
    csrf_header_name: str = "X-Device-Manager-CSRF"
    csrf_header_value: str = "1"

    # Per-device ingest rate limit (token bucket).
    ingest_rate_limit_per_second: float = 10.0
    ingest_rate_limit_burst: int = 20
    rate_limit_max_buckets: int = 10_000
    # Enrollment is rate-limited per hardware_uid and globally before DB writes.
    enroll_rate_limit_per_second: float = 2.0
    enroll_rate_limit_burst: int = 20
    enroll_global_rate_limit_per_second: float = 10.0
    enroll_global_rate_limit_burst: int = 50

    # Device token verification on every non-enroll uplink.
    require_device_token: bool = True

    # Optional identity header set/overwritten by a trusted gateway (for
    # example Kong SSO). Empty by default so client headers are never trusted
    # and issued_by falls back to the fixed "operator" label.
    authenticated_operator_header: str = ""

    # Embedded AI circuit assistant (PydanticAI + DeepSeek).
    # Model/provider are read from the dedicated YAML config file; the key
    # comes only from DEEPSEEK_API_KEY in the git-ignored .env / runtime env.
    assistant_config_path: str = "config/assistant.yaml"
    deepseek_api_key: SecretStr = SecretStr("")
    assistant_max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)
    assistant_max_extracted_chars: int = Field(default=20_000, ge=500, le=200_000)
    assistant_max_attachments: int = Field(default=3, ge=1, le=5)

    # Circuit Playbook snapshots (HTML + PDF + manifest). MagicBox storage is
    # RustFS (S3-compatible, ADR-0018): production sets
    # PLAYBOOK_STORAGE_BACKEND=s3 with credentials injected by the stack.
    # The local backend is for development/tests only. The database also keeps
    # a durable mirror of each generated snapshot.
    playbook_storage_backend: Literal["local", "s3"] = "local"
    playbook_storage_dir: str = "storage/playbooks"
    playbook_s3_endpoint: str = "https://magicbox.local:9100"
    playbook_s3_region: str = "us-east-1"
    playbook_s3_bucket: str = "device-manager-playbooks"
    playbook_s3_prefix: str = "device-manager/playbooks"
    playbook_s3_access_key: str = ""
    playbook_s3_secret_key: SecretStr = SecretStr("")
    playbook_s3_ca_path: str = "/run/magicbox-ca.crt"
    playbook_s3_path_style: bool = True
    playbook_s3_auto_create_bucket: bool = True
    playbook_retention_revisions: int = Field(default=5, ge=1, le=50)
    playbook_max_body_bytes: int = Field(default=450_000, ge=100_000, le=2_000_000)

    # Built React frontend (copied into the runtime image by the Dockerfile)
    frontend_dist_dir: str = "frontend/dist"

    # Statistics rollups, fleet samples and retention defaults.
    rollup_interval_s: float = 300.0
    rollup_lookback_hours: int = 2
    fleet_sample_interval_s: float = 60.0
    retention_interval_s: float = 3600.0
    raw_message_retention_days: int = 30
    rollup_retention_days: int = 730
    fleet_sample_retention_days: int = 14
    command_retention_days: int = 180

    # Command dispatch bounded retries (no infinite hot requeue).
    command_dispatch_max_attempts: int = 3
    command_dispatch_backoff_s: float = 0.5
    dlq_requeue_max_messages: int = 100

    # Device state
    online_threshold_multiplier: float = 2.0
    online_threshold_floor_s: int = 60
    offline_sweep_interval_s: float = 10.0
    command_timeout_sweep_interval_s: float = 5.0

    # Broker / queue (AMQP side used by the worker)
    queue_host: str = "magicbox.local"
    queue_port: int = 5671
    queue_vhost: str = "/"
    queue_username: str = ""
    queue_password: SecretStr = SecretStr("")
    queue_tls_enabled: bool = True
    queue_tls_ca_path: str = "/opt/magicbox/portainer/certs/ca.crt"
    queue_health_timeout_s: float = 2.0

    ingest_queue: str = "dm.ingest"
    commands_queue: str = "dm.commands"
    ingest_dlq: str = "dm.ingest.dlq"
    celery_queue: str = "dm.celery"
    # Keep one child process by default so the in-process rate-limit buckets
    # keep their single-worker semantics; raise only with a shared limiter.
    celery_worker_concurrency: int = 1
    ingest_exchange: str = "amq.topic"
    # Narrow bindings: uplink only. Server replies/downlink must never enter dm.ingest.
    ingest_binding_keys: str = "dm.v1.enroll,dm.v1.*.up.#"
    queue_declare_topology: bool = False
    worker_prefetch: int = 20
    worker_max_attempts: int = 3
    retry_backoff_seconds: str = "1,5,25"
    retry_queue_prefix: str = "dm.ingest.retry"

    # MQTT side used by the server to publish replies/downlink messages
    mqtt_host: str = "magicbox.local"
    mqtt_port: int = 8883
    mqtt_username: str = ""
    mqtt_password: SecretStr = SecretStr("")
    mqtt_tls_enabled: bool = True
    mqtt_tls_ca_path: str = "/opt/magicbox/portainer/certs/ca.crt"
    mqtt_client_id: str = "device-manager-server"
    mqtt_publish_timeout_s: float = 5.0

    # Worker liveness
    worker_id: str = "worker-1"
    worker_health_interval_s: float = 5.0
    worker_stale_after_s: float = 30.0

    # Token / credential hashing
    token_bytes: int = 32

    @property
    def database_dsn(self) -> str:
        return self.database_url.get_secret_value()

    @property
    def retry_backoffs(self) -> tuple[int, ...]:
        values = []
        for part in self.retry_backoff_seconds.split(","):
            part = part.strip()
            if part:
                values.append(max(0, int(part)))
        return tuple(values) or (1, 5, 25)

    @property
    def ingest_binding_key_list(self) -> tuple[str, ...]:
        keys = tuple(part.strip() for part in self.ingest_binding_keys.split(",") if part.strip())
        return keys or ("dm.v1.enroll", "dm.v1.*.up.#")

    def online_threshold_s(self, heartbeat_interval_s: int) -> int:
        return max(
            int(self.online_threshold_multiplier * heartbeat_interval_s),
            int(self.online_threshold_floor_s),
        )

    @property
    def queue_requires_tls(self) -> bool:
        return self.queue_host.lower() not in LOCAL_HOSTS

    @property
    def mqtt_requires_tls(self) -> bool:
        return self.mqtt_host.lower() not in LOCAL_HOSTS


@lru_cache
def get_settings() -> Settings:
    return Settings()
