# device-manager

URL: `https://magicbox.local/device-manager`

## AI harness and docs

- [AGENTS.md](AGENTS.md) — operating manual for the team and AI agents.
- [.docs/CONSTITUTION.md](.docs/CONSTITUTION.md) — purpose, scope, non-negotiable requirements.
- [.docs/PRINCIPLES.md](.docs/PRINCIPLES.md) — engineering principles.
- [.docs/STACK.md](.docs/STACK.md) — pinned stack and versions.
- [.docs/analysis/functional-technical-analysis.md](.docs/analysis/functional-technical-analysis.md) — functional and technical analysis.
- [implementation-plan.md](implementation-plan.md) — 3-milestone implementation plan (user stories and deliverables).
- [.docs/analysis/mqtt-spike.md](.docs/analysis/mqtt-spike.md) — MQTT broker spike, test broker details and smoke test.
- [.docs/m1-technical-notes.md](.docs/m1-technical-notes.md) — M1 implementation notes: modules, schema, messaging, API and fake-device.
- [.docs/m1-test-evidence.md](.docs/m1-test-evidence.md) — M1 test evidence and story traceability (117 tests, live integration).
- [.docs/analysis/m1-qa-test-plan.md](.docs/analysis/m1-qa-test-plan.md) — M1 QA test plan (35 cases).
- [.docs/analysis/m1-security-review.md](.docs/analysis/m1-security-review.md) — M1 security review (Gate T findings, Gate P residual risks).
- [.docs/adr/registry.md](.docs/adr/registry.md) — Architecture Decision Records.

## M1 implementation (backend + fake-device)

Milestone 1 (M1-US-02..M1-US-09) provides the modular monolith API, the durable
ingest worker, the RobotFile v1 validator, lazy enrollment, re-registration with
immutable descriptor versions, heartbeat/online state, device read API and the
fake-device scenarios. Channels, commands, frontend and dashboards are M2/M3 and
are intentionally not implemented yet.

### Layout

```text
app/
  api/          FastAPI routes, Pydantic response schemas, RFC 7807 errors
  descriptor/   RobotFile v1 safe YAML parser, validator, canonical SHA-256 hash
  registry/     enrollment, token hashing, re-registration, descriptor versions
  state/        heartbeat contact tracking, online threshold, offline sweep
  messaging/    MQTT envelope/replies, paho publisher, RabbitMQ consumer, worker
  persistence/  SQLAlchemy models, sessions, Alembic migration runner
  fake_device/  fake-device client, broker guard, scenarios and CLI
  channels/     M2 skeleton
  commands/     M2 skeleton
  stats/        M3 skeleton
  main.py       API app factory (`uvicorn app.main:app`)
  worker.py     worker entry point (`python -m app.worker`)
migrations/     Alembic schema migrations
examples/       reference RobotFile v1
scripts/        MQTT smoke test (broker spike)
```

### Local development

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run pytest
uv run uvicorn app.main:app --reload      # http://127.0.0.1:8000/health, docs at /docs
uv run python -m app.worker               # ingest consumer + offline sweep + liveness
```

Configuration is environment-based; copy `.env.example` to a git-ignored `.env`
and fill real values from the vault. Never commit `.env`, credentials or device
tokens. `DATABASE_URL` uses PostgreSQL in MagicBox
(`postgresql+psycopg://...`); SQLite (`sqlite:///...`) is supported for local
tests. Alembic migrations run at API startup by default
(`RUN_MIGRATIONS_ON_STARTUP=true`) or explicitly with `uv run alembic upgrade head`.
The repository image contains both entry points: the API is the default
`CMD`, and the worker runs with `python -m app.worker` from the same image.

### Health

`GET /health` checks database and queue connectivity and reports worker
liveness. It returns `200` with `status: "ok"` only when database and queue are
reachable, and `503` with `status: "unavailable"` otherwise. Details are
sanitized (no exception strings, credentials or stack traces):

```json
{
  "status": "ok",
  "checks": {
    "database": {"status": "ok", "detail": "ok"},
    "queue": {"status": "ok", "detail": "ok"}
  },
  "worker": {"alive": true, "status": "ok", "worker_id": "worker-1", "last_seen_at": "..."}
}
```

### Read API

Routes are served from `/` behind Kong (`https://magicbox.local/device-manager`).
M1 exposes read endpoints only; errors use RFC 7807 `application/problem+json`
with `type`, `title`, `status`, `detail`, `code`.

- `GET /api/v1/devices` — filters `status`, `online`, `hardware`,
  `firmware_version`; pagination `limit` (default 20, max 100), `offset`.
- `GET /api/v1/devices/{id}` — metadata, computed online state, active
  descriptor, last command (null in M1).
- `GET /api/v1/devices/{id}/descriptors` — immutable descriptor history metadata.
- `GET /api/v1/devices/{id}/messages` — recent messages; filters `kind`,
  `channel`, `outcome`, `from`, `to`; pagination.
- `GET /health`, `/docs`, `/openapi.json`.

List responses use `{ "items": [...], "total": N, "limit": L, "offset": O }`.

### Queue and MQTT topology

- MQTT listener: `magicbox.local:8883` over TLS with the MagicBox CA (ADR-0005).
- Broker topology (queues, retry queues `dm.ingest.retry.1..3`, DLQ and the
  two narrow bindings) is declared by infrastructure; the worker's
  `QUEUE_DECLARE_TOPOLOGY` defaults to `false` so a least-privilege queue user
  only consumes and publishes. Set it `true` only on a local/dev broker.
- `dm.ingest` is a durable RabbitMQ queue bound to `amq.topic` with **uplink-only**
  bindings: `dm.v1.enroll` and `dm.v1.*.up.#`. Server replies and downlink topics
  (`dm.v1.enroll.<uid>.reply`, `dm.v1.<id>.down.*`) must never enter `dm.ingest`.
  If an older `dm.v1.#` binding exists, remove it in the broker/infra configuration.
- Worker consumes with manual ack after commit, bounded prefetch (default 20)
  and persistent messages. Retry queues `dm.ingest.retry.1..3` delay 1 s, 5 s and
  25 s before dead-lettering back to `dm.ingest`; after 3 attempts the message is
  published to `dm.ingest.dlq` and the original is acknowledged. Permanent
  validation failures are acknowledged as rejected and never looped.
- Idempotency: unique dedupe key per message plus unique
  `(device_id, message_id)` in `messages`; a duplicate delivery is acknowledged
  without side effects.
- M1 uplink types handled: `enroll` on `dm/v1/enroll`, `register` on
  `dm/v1/{device_id}/up/register`, `heartbeat` on `dm/v1/{device_id}/up/heartbeat`.
  Replies are published on `dm/v1/enroll/{hardware_uid}/reply` and
  `dm/v1/{device_id}/down/register-ack`.
- Broker packet size note: MQTT `max_packet_size_authenticated` includes protocol
  overhead, so a full 64 KiB RobotFile needs the broker limit above the app's
  64 KiB envelope limit; otherwise lower `MAX_DESCRIPTOR_PAYLOAD_BYTES` and
  `MAX_ROBOTFILE_BYTES` accordingly.

Operational details and the MQTT smoke command are in
[.docs/analysis/mqtt-spike.md](.docs/analysis/mqtt-spike.md).

### Fake-device

The fake-device uses `FAKE_DEVICE_MQTT_USERNAME`/`FAKE_DEVICE_MQTT_PASSWORD`
for uplink/heartbeat (fallback `MQTT_ENROLL_*`) and, when
`MQTT_ENROLL_USERNAME`/`MQTT_ENROLL_PASSWORD` are also set to a different
identity, uses those only for the enrollment request (`dm-enroll`). It speaks
the same MQTT contract and uses the same RobotFile v1
validator. It stores its local test state in
`~/.local/share/fake-device/state.json` by default (override with
`FAKE_DEV_STATE_FILE` or `--state-file`; mode `0600`, git-ignored) and never
prints the device token.

Credentials and broker settings come from the environment (for example the
git-ignored `.env.local` described in the spike notes):
`MQTT_ENROLL_USERNAME`/`MQTT_ENROLL_PASSWORD`, `MQTT_HOST`/`MQTT_PORT` (default
`magicbox.local:8883`), `MQTT_CA_CERT`, `RABBITMQ_VHOST`. TLS is enabled by
default and hostname/CA verification is enforced; `--no-tls` is accepted only
for localhost. The guard refuses to connect unless `--allow-test-broker` is
passed **and** the target/credential is non-production (localhost, a test
marker in host/vhost/username, or the documented test users `dm-enroll` /
`dm-test-device`; production-looking names are rejected).

```bash
# Enroll (first run) and send two heartbeats
uv run python -m app.fake_device normal \
  --robotfile examples/robotfile.example.yaml \
  --state-file "$HOME/.local/share/fake-device/state.json" \
  --allow-test-broker --heartbeat-count 2

# Enroll/heartbeat, stop heartbeats for the offline window, then resume
uv run python -m app.fake_device offline \
  --robotfile examples/robotfile.example.yaml \
  --allow-test-broker --offline-seconds 70

# Send a broken descriptor; server replies rejected and creates no device
uv run python -m app.fake_device invalid-robotfile \
  --robotfile examples/robotfile.example.yaml --broken-file --allow-test-broker

# Re-register with a new RobotFile (immutable descriptor version)
uv run python -m app.fake_device re-register \
  --robotfile path/to/new-robotfile.yaml \
  --state-file "$HOME/.local/share/fake-device/state.json" --allow-test-broker
```

Scenarios available in M1: `normal`, `offline`, `invalid-robotfile`, plus
`re-register`. `lossy`, `duplicate`, command scenarios and `soak` are M2.

### Security notes and M1 scope

- RobotFile parsing uses a safe YAML 1.2 loader (true/false only, no YAML 1.1
  `on`/`yes` booleans or leading-zero ints), rejects custom tags, anchors,
  aliases, duplicate/unknown keys, non-string keys and control characters, and
  caps bytes, nodes and nesting depth before/while parsing.
- Device tokens are CSPRNG-generated (`secrets.token_urlsafe(32)`), returned
  only in the accepted enrollment ack, stored only as SHA-256 hashes, compared
  in constant time, and never logged or returned by the read API.
- `already_enrolled` replies contain no `device_id` and no token and do not
  mutate the existing device/descriptor.
- Logs are structured JSON and redact sensitive keys and DSN credentials; noisy
  broker/HTTP/SQL loggers are quieted. Missing MQTT/AMQP credentials fail closed
  (no `guest/guest` fallback). TLS verifies the MagicBox CA and hostname.
- M1 is **test-broker only** until the security review Gate P items (per-device
  broker auth, device token verification and re-enrollment recovery) are closed
  in M3. Do not enroll real devices or use production credentials in M1 tests.
- `scripts/mqtt_smoke.py` is the broker smoke test; run it from the test
  environment described in the spike notes.

## CI/CD on MagicBox

The Jenkins job is created by `make deploy`; its name is the app name. A push
is picked up within 5 minutes.

| Branch | Stages |
|--------|--------|
| any | Prepare (`ci` image), Lint (ruff), Test (pytest) |
| `main` | + Build (`magicbox.local:5000/<app>:<commit>`), Push (MagicBox registry, credential `registry`), Deploy (Portainer stack `<app>`, image pulled from the registry), Verify (healthy) |

`deploy/stack.yml` publishes `127.0.0.1:${APP_PORT}` (port from the MagicBox
apps registry) to container port 8000; Kong serves it at
`https://magicbox.local/<app>`, with the `/<app>` prefix stripped. Nothing in
`Jenkinsfile` or `deploy/` is app-specific; if the app listens on another
port, change 8000 in `Dockerfile` and `deploy/stack.yml`.

Runtime deployment needs the database/broker/MQTT environment (from the vault)
and a worker process from the same image (`python -m app.worker`); these
infrastructure values and topology belong to Neeskens/Cruyff.
