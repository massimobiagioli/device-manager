# Celery ingest architecture

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner request for Celery-based incoming
message handling and a dedicated Portainer service.

## Why a gateway relay

RabbitMQ's MQTT plugin publishes device uplinks directly into the durable raw
queue `dm.ingest` as plain device JSON (not Celery task protocol), and the API
publishes raw `{"command_id": ...}` documents into `dm.commands`. Celery
cannot consume those non-Celery payloads directly. The topology therefore is:

```text
Device --MQTT/TLS--> RabbitMQ (dm.ingest raw, dm.commands raw)
                              |
                              v
                     app.ingest_gateway  (stateless relay)
                              |  JSON Celery task, confirm_publish
                              v
                     RabbitMQ dm.celery
                       /             \
              Celery worker      Celery Beat
              ingest/command     heartbeat, sweeps,
              tasks              rollups, retention
                       \             /
                        v           v
                   PostgreSQL + MQTT downlink/replies
```

The relay acknowledges a raw delivery only after the Celery task publish is
confirmed; if publishing fails it nacks/requeues and reconnects with backoff.
At-least-once delivery is unchanged and existing message_id dedupe handles
duplicate task execution.

## Components

- `app/celery_app.py` — Celery 5.7.0 app configured from `Settings`:
  AMQPS broker using `QUEUE_*`/`QUEUE_TLS_CA_PATH` with `CERT_REQUIRED` and
  hostname check, JSON serializer only, `dm.celery` durable direct queue and
  exchange, publisher confirms, `task_acks_late`, `task_reject_on_worker_lost`,
  `task_ignore_result`, UTC, prefetch multiplier 1, remote control off.
  Beat schedule entries from settings:
  - `device_manager.worker_heartbeat` — `WORKER_HEALTH_INTERVAL_S` (5 s)
  - `device_manager.offline_sweep` — `OFFLINE_SWEEP_INTERVAL_S` (10 s)
  - `device_manager.command_timeout_sweep` — `COMMAND_TIMEOUT_SWEEP_INTERVAL_S` (5 s)
  - `device_manager.stats_rollups` — `ROLLUP_INTERVAL_S` (300 s)
  - `device_manager.fleet_sample` — `FLEET_SAMPLE_INTERVAL_S` (60 s)
  - `device_manager.retention_prune` — `RETENTION_INTERVAL_S` (3600 s)
- `app/tasks.py` — Celery tasks wrapping existing domain classes:
  - `ingest_message` decodes the base64 raw body/routing key/headers and calls
    `IngestWorker.process_delivery`; all validation, idempotency, token checks,
    rate limiting, compatibility, ACL-independent handler semantics stay
    unchanged.
  - `dispatch_command` calls `CommandDispatcher.process_delivery`.
  - Periodic wrappers call `update_worker_heartbeat`, `offline_sweep`,
    `command_timeout_sweep`, rollups, `record_fleet_sample` and
    `prune_retention`.
  - Process runtime is cached per Celery worker child and closed on
    `worker_shutdown`; `worker_process_init` resets inherited state, configures
    JSON logging and fails fast on missing broker credentials/TLS.
  - Each child gets a process-unique MQTT client id
    (`<base>-pid<pid>-<random>`) so multiple workers cannot kick each other off
    the broker; default Celery concurrency is 1 (`CELERY_WORKER_CONCURRENCY`)
    to preserve single-worker in-process rate-limit bucket semantics. Raise it
    only after moving rate-limit buckets to a shared store.
- `app/ingest_gateway.py` — `python -m app.ingest_gateway` reconnect loop:
  consumes `dm.ingest` and `dm.commands` with manual ack, declares the
  `dm.celery` durable queue on connect (idempotent), forwards each raw delivery
  as a JSON Celery task, acks only after successful publish, nacks/requeues on
  failure with exponential reconnect backoff, logs `gateway_*` structured events.
- `app/worker.py` — retained as the legacy single-process fallback for local
  harness/compatibility until the Portainer stack switches services; do not run
  it alongside the Celery gateway on the same raw queues (competing consumers
  would split deliveries).

## Retry, DLQ and failure semantics

- Permanent envelope/RobotFile errors are handled exactly as before and ack
  without retry.
- Transient ingest failures from `IngestWorker` are mapped by
  `IngestTaskOps.publish_retry` to the existing durable RabbitMQ retry queues
  `dm.ingest.retry.1..3` (TTL 1 s/5 s/25 s dead-lettering back to `dm.ingest`).
  The Celery task completes and is acked only after the retry publish succeeds.
  This keeps delays broker-side and avoids Celery ETA tasks blocking a worker.
  Retried raw deliveries pass through the gateway again with
  `x-dm-retry-count` intact; after `WORKER_MAX_ATTEMPTS` the message goes to
  raw `dm.ingest.dlq` and the task completes.
- If a task handler or broker publish raises, `acks_on_failure_or_timeout=False`
  plus `task_acks_late=True` keeps the Celery delivery for requeue instead of
  silently losing it.
- Command dispatch failures keep the existing DB-bounded
  `COMMAND_DISPATCH_MAX_ATTEMPTS`/backoff logic; the Celery command task nack
  reschedules the command task once per bounded attempt, then the dispatcher
  marks the command failed.

## Tests

- `tests/test_celery.py` (11 tests): AMQPS URL encoding/TLS/local mode and
  missing-credential/TLS fail-closed; Celery config queue/acks/beat schedule;
  gateway forwards ingest and command deliveries, acks only after publish,
  nacks/requeues on failure; gateway reconnect loop forwarding and stop;
  ingest task enrollment success, permanent error ack without retry, transient
  retry headers/DLQ mapping; command task wrapper and retry mapping; Celery
  task entrypoint with configured runtime; periodic wrappers heartbeat/offline/
  timeout/rollup/fleet sample/retention; process-unique MQTT client id.
- Full suites: **192 Python tests** and **63 frontend tests / 10 files** passing;
  ruff check/format clean.
- Note: broker ACL/Portainer service activation is infra owned by Neeskens;
  live verification of the Celery services is recorded after that deploy.

## Required Portainer services (handoff to Neeskens)

All from the same app image and environment/CA volume as the API:

1. **Celery worker** (replaces legacy `python -m app.worker`):
   `celery -A app.celery_app worker --loglevel=INFO --queues=dm.celery --without-gossip --without-mingle --concurrency=${CELERY_WORKER_CONCURRENCY:-1}`
2. **Celery Beat** (dedicated scheduler, single instance):
   `celery -A app.celery_app beat --loglevel=INFO --schedule=/tmp/celerybeat-schedule`
3. **Ingest gateway** (stateless relay):
   `python -m app.ingest_gateway`

Environment additions: `CELERY_QUEUE=dm.celery`,
`CELERY_WORKER_CONCURRENCY=1` (defaults exist in app if omitted).
RabbitMQ `dm-worker` user needs configure/write/read on `^dm\.celery$`
(queue + direct exchange) in addition to existing raw/retry/DLQ queue grants.
Do not leave the legacy worker running next to the gateway. Non-API services
need the image's HTTP healthcheck disabled/overridden because they do not
serve port 8000. `deploy/stack.yml` is intentionally not edited by Rep (infra
ownership).
