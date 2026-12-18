# Device Manager Technology Stack

Pinned versions are the real ones from the repo (`pyproject.toml`, `Dockerfile`,
`.python-version`) and the MagicBox infra (`.docs/STACK.md`) as of 2026-12-17.
Change them deliberately and re-run the pipeline.

## Application (this repo)

| Component | Version | Pinned in | Role / rationale |
|-----------|---------|-----------|------------------|
| Python | `>=3.15,<3.16` (base `python:3.15.2-slim-trixie`) | `pyproject.toml`, `.python-version`, `Dockerfile` | Runtime and CI image |
| uv | `0.13.6` | `Dockerfile` (`ghcr.io/astral-sh/uv`) | Lockfile-based dependency manager |
| FastAPI | `0.162.0` | `pyproject.toml` | REST API framework |
| uvicorn | `0.54.0` | `pyproject.toml` | ASGI server |
| SQLAlchemy | `2.1.10` | `pyproject.toml` | ORM and schema metadata (`app/persistence/models.py`) |
| Alembic | `1.20.1` | `pyproject.toml` | Database migrations (`alembic.ini`, `migrations/`) |
| psycopg (binary) | `3.3.10` | `pyproject.toml` | PostgreSQL driver (sync + async) |
| pika | `1.5.2` | `pyproject.toml` | AMQP 0-9-1 client for raw ingress/DLQ/retry and health (`app/messaging/rabbitmq.py`) |
| Celery | `5.7.0` | `pyproject.toml` | Distributed task queue for ingest/command tasks and Beat maintenance (`app/celery_app.py`, `app/tasks.py`) |
| Kombu / py-amqp | `5.7.0` / `5.4.2` | `uv.lock` (Celery transitive) | Celery AMQP(S) transport |
| paho-mqtt | `2.2.0` | `pyproject.toml` | MQTT client (`app/messaging/mqtt.py`, fake-device transport) |
| pydantic-settings | `2.16.4` | `pyproject.toml` | Typed settings from environment (`app/config.py`) |
| PyYAML | `6.0.5` | `pyproject.toml` | Safe RobotFile YAML parsing (`app/descriptor/parser.py`) and assistant config (`config/assistant.yaml`) |
| PydanticAI | `2.82.0` | `pyproject.toml` | Embedded circuit assistant agent, structured output + validation (`app/assistant/service.py`) |
| openai | `3.73.0` | `pyproject.toml` | DeepSeek OpenAI-compatible provider client used by PydanticAI |
| pypdf | `7.4.1` | `pyproject.toml` | Server-side text extraction from optional PDF attachments |
| python-multipart | `0.0.36` | `pyproject.toml` | Multipart form/file parsing for assistant prompt + attachment endpoint |
| boto3 / botocore | `1.45.3` / `1.45.3` | `pyproject.toml` | S3 client for Circuit Playbook snapshots in MagicBox RustFS object storage (`PLAYBOOK_STORAGE_BACKEND=s3`) |
| ruff | `0.17.3` | `pyproject.toml` (dev) | Lint + format (`E F I UP B`, line-length 100) |
| pytest | `9.2.0` | `pyproject.toml` (dev) | Unit and integration tests |
| httpx | `0.28.1` | `pyproject.toml` (dev) | Test client / HTTP calls |
| Node.js (frontend build only) | `26.15.0` (`node:26.15.0-trixie-slim`) | `Dockerfile` | Builds React + TypeScript + Vite assets; not in runtime image |
| React / React DOM | `19.3.1` | `frontend/package.json` | Operator console UI |
| React Router DOM | `7.18.8` | `frontend/package.json` | Client-side routes with Kong base path |
| Vite / plugin-react | `8.4.4` / `6.3.1` | `frontend/package.json` | Frontend dev/build and asset hashing |
| TypeScript | `6.0.3` | `frontend/package.json` | Strict type-check (`tsc --noEmit`) |
| Vitest / jsdom / Testing Library | `5.1.2` / `31.3.0` / `16.3.3` | `frontend/package.json` | Frontend component tests |
| ESLint / typescript-eslint | `10.17.0` / `8.76.0` | `frontend/package.json` | Frontend lint |

## Platform (MagicBox, provided by infra)

| Component | Version | Used for |
|-----------|---------|----------|
| RabbitMQ | `rabbitmq:4.3.7-management` | Raw ingress/command queues, Celery broker `dm.celery`, retry queues, DLQ |
| PostgreSQL | `postgres:18.6` | Registry, descriptors, state, messages, commands, rollups |
| Grafana | `grafana/grafana:13.2.5` | Dashboards reading PostgreSQL rollups |
| Loki | `grafana/loki:3.7.9` | Structured JSON logs |
| Alloy | `grafana/alloy:v1.21.2` | Log collection (replaces Promtail) |
| Kong | `kong:3.9.4` | Gateway route `https://magicbox.local/device-manager` |
| Jenkins | `jenkins/jenkins:2.580.2-lts-jdk21` | CI/CD: lint, test, build, push, deploy |
| Portainer CE | `portainer/portainer-ce:2.45.3` | Stack management (deployed by Jenkins) |
| Docker registry | `registry:3.1.2` | `magicbox.local:5000/<app>:<commit>` images |
| RustFS | `rustfs/rustfs:1.0.4` | S3-compatible object storage (`https://magicbox.local:9100`, path-style, `us-east-1`) for Playbook snapshots (`PLAYBOOK_S3_*`); bucket `device-manager-playbooks` / prefix `device-manager/playbooks` |
| Docker Engine | `29.x` | Host runtime |

## MQTT broker

Accepted (ADR-0005, validated by the M1-US-01 spike and live smoke):
**RabbitMQ MQTT plugin** (`rabbitmq_mqtt`) bundled with RabbitMQ 4.3.7,
TLS-only on `magicbox.local:8883` with the MagicBox CA (128 KiB authenticated
packet limit). MQTT topic `dm/v1/...` maps to `amq.topic` routing key
`dm.v1...`; durable queues `dm.ingest`, `dm.ingest.dlq`,
`dm.ingest.retry.1..3`; `dm.ingest` is bound only to `dm.v1.enroll` and
`dm.v1.*.up.#`; durable `dm.commands` carries API command ids; durable
`dm.celery` is the Celery worker/beat task queue fed by `app.ingest_gateway`
(infra declaration/ACL for `dm.celery` required with the Celery deploy).
AMQPS `magicbox:5671` is loopback-only for API/worker services;
AMQP/management are loopback-only too. Anonymous access is disabled; MQTT
users have `amq.topic` write/read plus topic permissions (least privilege,
shared test credentials pending Gate P per-device ACLs). Broker config and
credentials live in the MagicBox infrastructure (vault and git-ignored
`.env.local` / `.env.app.local`), never in this repo. Operational notes and
smoke test: `.docs/analysis/mqtt-spike.md` and `scripts/mqtt_smoke.py`.
Mosquitto + bridge remains the documented fallback.

## Not used in v1

| Component | Why |
|-----------|-----|
| Prometheus | Dashboards read PostgreSQL rollups; `/metrics` deferred (Could) |
| Dkron | Celery Beat schedules sweeps, rollups, fleet samples and retention pruning |
| RustFS | Used only for Circuit Playbook snapshots via the `s3` backend; no other v1 object storage requirement |
