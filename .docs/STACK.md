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
| ruff | `0.17.3` | `pyproject.toml` (dev) | Lint + format (`E F I UP B`, line-length 100) |
| pytest | `9.2.0` | `pyproject.toml` (dev) | Unit and integration tests |
| httpx | `0.28.1` | `pyproject.toml` (dev) | Test client / HTTP calls |

## Platform (MagicBox, provided by infra)

| Component | Version | Used for |
|-----------|---------|----------|
| RabbitMQ | `rabbitmq:4.3.7-management` | Ingest and command queues, DLQ |
| PostgreSQL | `postgres:18.6` | Registry, descriptors, state, messages, commands, rollups |
| Grafana | `grafana/grafana:13.2.5` | Dashboards reading PostgreSQL rollups |
| Loki | `grafana/loki:3.7.9` | Structured JSON logs |
| Alloy | `grafana/alloy:v1.21.2` | Log collection (replaces Promtail) |
| Kong | `kong:3.9.4` | Gateway route `https://magicbox.local/device-manager` |
| Jenkins | `jenkins/jenkins:2.580.2-lts-jdk21` | CI/CD: lint, test, build, push, deploy |
| Portainer CE | `portainer/portainer-ce:2.45.3` | Stack management (deployed by Jenkins) |
| Docker registry | `registry:3.1.2` | `magicbox.local:5000/<app>:<commit>` images |
| Docker Engine | `29.x` | Host runtime |

## MQTT broker (pending decision)

The entry point for devices is **not yet pinned** and is decided by Neeskens'
increment-0 spike (see ADR-0005):

| Option | State |
|--------|-------|
| RabbitMQ MQTT plugin (4.3.7) | Preferred; to be validated by the spike |
| Mosquitto in front of RabbitMQ | Fallback if the plugin does not fit |

## Not used in v1

| Component | Why |
|-----------|-----|
| Prometheus | Dashboards read PostgreSQL rollups; `/metrics` deferred (Could) |
| Dkron | Worker loops handle sweeps and rollups in-process |
| RustFS | No object storage requirement in v1 |
