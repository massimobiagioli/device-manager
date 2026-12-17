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
- [.docs/m1-test-evidence.md](.docs/m1-test-evidence.md) — M1 test evidence and story traceability.
- [.docs/m2-technical-notes.md](.docs/m2-technical-notes.md) — M2 channels, commands, timeout/guards, fake-device and frontend notes.
- [.docs/m2-test-evidence.md](.docs/m2-test-evidence.md) — M2 traceability and verification commands.
- [.docs/analysis/m1-qa-test-plan.md](.docs/analysis/m1-qa-test-plan.md) — M1 QA test plan (35 cases).
- [.docs/analysis/m1-security-review.md](.docs/analysis/m1-security-review.md) — M1 security review (Gate T findings, Gate P residual risks).
- [.docs/adr/registry.md](.docs/adr/registry.md) — Architecture Decision Records.

## What is implemented

Milestone 1 provides the modular monolith API, durable ingest worker, RobotFile
v1 validator, lazy enrollment, immutable descriptor versions, heartbeat/online
state, read API and fake-device lifecycle. Milestone 2 adds:

- validated channel data ingestion on `dm/v1/{device_id}/up/channel/{channel}`;
- command API (`POST/GET`) with descriptor validation, offline/disabled guard
  and explicit timeout handling;
- `dm.commands` queue dispatch to MQTT `down/command`, ack/result state machine,
  late-result storage and command timeout sweep;
- device disable/enable via `PATCH /api/v1/devices/{id}`;
- fake-device M2 scenarios (`normal` channels + commands, `lossy`, `duplicate`,
  `command-fail`, `command-timeout`, manual `send`) and command deduplication;
- a responsive React + TypeScript + Vite console in `frontend/`, built into the
  service image and served by FastAPI with SPA fallback behind Kong.

M3 (rollups, Grafana dashboards, security hardening, operations) is not
implemented; `app/stats/` remains a skeleton.

### Layout

```text
app/
  api/          FastAPI routes, Pydantic schemas, RFC 7807 errors
  descriptor/   RobotFile v1 safe YAML parser, validator, canonical SHA-256 hash
  registry/     enrollment, token hashing, re-registration, descriptor versions
  state/        heartbeat contact tracking, online threshold, offline sweep
  channels/     channel validation and ingestion service
  commands/     command issuance/lifecycle, dispatch and timeout sweep
  messaging/    MQTT envelope/replies, paho publisher, RabbitMQ consumer, worker
  persistence/  SQLAlchemy models, sessions, Alembic migration runner
  fake_device/  fake-device client, broker guard, scenarios and CLI
  frontend.py   static SPA serving and deep-link fallback
  stats/        M3 skeleton
  main.py       API app factory (`uvicorn app.main:app`)
  worker.py     worker entry point (`python -m app.worker`)
frontend/       React + TypeScript + Vite operator console
migrations/     Alembic schema migrations (0001 initial, 0002 M2)
examples/       reference RobotFile v1
scripts/        MQTT smoke test
```

### Local development

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run pytest
uv run uvicorn app.main:app --reload      # http://127.0.0.1:8000/health, docs at /docs
uv run python -m app.worker               # ingest + command consumer + sweeps + liveness
```

Configuration is environment-based; copy `.env.example` to a git-ignored `.env`
and fill real values from the vault. Never commit `.env`, credentials or device
tokens. `DATABASE_URL` uses PostgreSQL in MagicBox
(`postgresql+psycopg://...`); SQLite (`sqlite:///...`) is supported for local
tests. Alembic migrations run at API startup by default
(`RUN_MIGRATIONS_ON_STARTUP=true`) or explicitly with `uv run alembic upgrade head`.
The repository image contains both entry points: the API is the default
`CMD`, and the worker runs with `python -m app.worker` from the same image;
`FRONTEND_DIST_DIR` defaults to `/app/frontend/dist` in the image and to
`frontend/dist` locally.

### Health

`GET /health` checks database and queue connectivity and reports worker
liveness. It returns `200` with `status: "ok"` only when database and queue are
reachable, and `503` with `status: "unavailable"` otherwise. Details are
sanitized (no exception strings, credentials or stack traces).

### REST API (v1)

Routes are served from `/` behind Kong (`https://magicbox.local/device-manager`).
Errors use RFC 7807 `application/problem+json` with `type`, `title`, `status`,
`detail`, `code` and optional `errors`.

- `GET /api/v1/devices` — filters `status`, `online`, `hardware`,
  `firmware_version`; pagination `limit` (default 20, max 100), `offset`.
- `GET /api/v1/devices/{id}` — metadata, computed online state, active
  descriptor, last command.
- `PATCH /api/v1/devices/{id}` — body `{"status": "disabled"}` or
  `{"status": "active"}`; disabled devices are never online and reject commands
  with 409; re-enabled devices stay offline until a new valid message.
- `GET /api/v1/devices/{id}/descriptors` — immutable descriptor history metadata.
- `GET /api/v1/devices/{id}/messages` — recent messages; filters `kind`,
  `channel`, `outcome`, `from`, `to`; pagination.
- `POST /api/v1/devices/{id}/commands` — body `{"name": "...", "params": {...}}`;
  validates command and params against the active descriptor; returns `202`
  with `command_id`, `status: "pending"`, `expires_at`; `422` for unknown
  command/invalid params; `409` for offline/disabled device; `404` for unknown
  device; `503` if the command queue is unavailable.
- `GET /api/v1/devices/{id}/commands` — command history; filter `status`;
  pagination.
- `GET /api/v1/commands/{id}` — command status, timestamps, params, result,
  error and optional `late_result` / `late_result_at`.
- `GET /health`, `/docs`, `/openapi.json`; static SPA assets and client-route
  fallback are served last (unknown `/api/...` and missing assets return 404,
  never HTML).

List responses use `{ "items": [...], "total": N, "limit": L, "offset": O }`.
`issued_by` defaults to `operator` and ignores client-supplied headers; if the
authenticated gateway is configured to overwrite a trusted principal header,
set `AUTHENTICATED_OPERATOR_HEADER` (for example `X-Consumer-Username`) and the
app uses its sanitized value. Gateway/API authentication is still required
before M2 sign-off (F-10 / M2-SEC-01). Write endpoints also enforce
`MAX_REQUEST_BODY_BYTES` (default 64 KiB) and all console/API responses set
CSP, nosniff, frame-deny and referrer-policy headers.

### Queue, MQTT and worker topology

- MQTT listener: `magicbox.local:8883` over TLS with the MagicBox CA (ADR-0005).
- `dm.ingest` is a durable queue bound to `amq.topic` with **uplink-only**
  bindings: `dm.v1.enroll` and `dm.v1.*.up.#`. Server replies and downlink
  topics (`dm.v1.enroll.<uid>.reply`, `dm.v1.<id>.down.*`) must never enter
  `dm.ingest`.
- `dm.commands` is a durable queue consumed by the worker. The API publishes
  `{ "command_id": "..." }` to the default exchange with routing key
  `dm.commands`; the worker publishes the downlink document to
  `dm/v1/{device_id}/down/command` (QoS 1), marks the command `sent` and acks
  after commit. Infra must declare `dm.commands` and grant the shared queue user
  consume/publish permissions accordingly. `QUEUE_DECLARE_TOPOLOGY=true` only
  for local/dev broker declarations.
- Worker consumes with manual ack after commit, bounded prefetch (default 20)
  and persistent messages. Retry queues `dm.ingest.retry.1..3` delay 1 s, 5 s and
  25 s before dead-lettering back to `dm.ingest`; after 3 attempts the message is
  published to `dm.ingest.dlq` and the original is acknowledged. Permanent
  validation failures are acknowledged as rejected and never looped.
- Idempotency: unique dedupe key per message plus unique
  `(device_id, message_id)` in `messages`; a duplicate delivery is acknowledged
  without side effects.
- Uplink types: `enroll`, `register`, `heartbeat`, `channel_data`,
  `command_ack`, `command_result`. Replies on
  `dm/v1/enroll/{hardware_uid}/reply`, `dm/v1/{device_id}/down/register-ack`;
  downlink commands on `dm/v1/{device_id}/down/command`.
- Channel data is validated against the active descriptor channel fields:
  undeclared channel, missing required field, wrong type, enum/min/max/length or
  unknown extra field are stored as `rejected` with a structured error and do
  not update `last_seen_at` or count as valid traffic. Payloads over the normal
  16 KiB envelope limit are rejected at parse time.
- Command state machine: `pending -> sent -> acked -> succeeded|failed`, plus
  `timeout` when `expires_at` passes. Device ack rejected or result failed sets
  `failed`; duplicate `message_id` deliveries are processed once; terminal states
  are never overwritten. A result arriving after a terminal state is stored in
  `late_result` / `late_result_at` (for example after `timeout`) and leaves the
  terminal status intact. No automatic command retry is implemented in M2.
- Timeout sweep runs in the worker every `COMMAND_TIMEOUT_SWEEP_INTERVAL_S`
  (default 5 s); offline sweep every 10 s.

### Fake-device

The fake-device uses `FAKE_DEVICE_MQTT_USERNAME`/`FAKE_DEVICE_MQTT_PASSWORD`
for uplink/heartbeat (fallback `MQTT_ENROLL_*`) and, when
`MQTT_ENROLL_USERNAME`/`MQTT_ENROLL_PASSWORD` are also set to a different
identity, uses those only for the enrollment request (`dm-enroll`). It stores
local test state in `~/.local/share/fake-device/state.json` by default (override
with `FAKE_DEV_STATE_FILE` or `--state-file`; mode `0600`, git-ignored) and
never prints the device token. TLS with CA/hostname verification and the
`--allow-test-broker` guard are unchanged from M1.

```bash
# Enroll, send heartbeats and channel data, and answer commands for 30 s
uv run python -m app.fake_device normal \
  --robotfile examples/robotfile.example.yaml \
  --state-file "$HOME/.local/share/fake-device/state.json" \
  --allow-test-broker --heartbeat-count 2 --channel-count 4 --command-behavior normal

# Command failure / timeout scenarios
uv run python -m app.fake_device command-fail --robotfile examples/robotfile.example.yaml \
  --allow-test-broker --duration 30
uv run python -m app.fake_device command-timeout --robotfile examples/robotfile.example.yaml \
  --allow-test-broker --duration 30

# Channel scenarios and manual send
uv run python -m app.fake_device lossy --robotfile examples/robotfile.example.yaml \
  --allow-test-broker --seed 7 --count 6
uv run python -m app.fake_device duplicate --robotfile examples/robotfile.example.yaml \
  --allow-test-broker --channel telemetry --seed 1
uv run python -m app.fake_device send --robotfile examples/robotfile.example.yaml \
  --allow-test-broker telemetry '{"temperature": 20.5, "relay_on": true}'

# M1 offline / re-register / invalid descriptor scenarios remain available.
```

`normal` simulates all uplink channels at `--channel-interval` (scaled by
`--speed`) up to `--channel-count`, and answers downlink commands (`normal`,
`fail`, `reject`, `silence`). Command dedupe is by `command_id`: a duplicate
downlink is not executed or answered a second time. Deterministic `--seed` is
supported for lossy/channel simulation tests.

### Frontend (React + TypeScript + Vite)

`frontend/` is a responsive operator console served from the same origin by
FastAPI (built into the image; Node is build-only and not present at runtime):

- `/devices` — filters (status, online, hardware, firmware), pagination,
  online/offline/disabled badges, loading/empty/error states.
- `/devices/:id` — state, active descriptor (channels, fields, commands),
  disable/enable, command form with typed validation and confirmation, command
  history and recent messages with channel filter.
- `/commands/:id` — status timeline, params, result/error, late-result banner
  and an explicit "new command" link (new `command_id`, no silent retry).
- Mobile-first layout from 360 px, labelled controls, keyboard focus styling,
  skip link and error boundary; polling pauses when the tab is hidden.
- Same-origin API calls use `${BASE_URL}api/v1/...` so the app works under Kong
  at `/device-manager/`; production build uses `VITE_BASE_PATH=/device-manager/`
  (default in the Dockerfile) and local dev uses `/` with `/api` proxied to
  FastAPI. `VITE_*` variables are public; never put secrets in the bundle.

```bash
cd frontend
npm ci                  # use the committed lockfile
npm run lint
npm run typecheck
npm test
npm run build           # output frontend/dist, copied by Dockerfile
npm run dev             # Vite dev server on 127.0.0.1:5173, /api proxied to :8000
```

The repository Dockerfile uses a pinned Node build stage (`node:26.15.0-trixie-slim`)
to run frontend lint, type-check, tests and the production build, then copies
only `frontend/dist` into the Python runtime image. `FRONTEND_DIST_DIR` points
FastAPI at `/app/frontend/dist`.

### Security notes and M1/M2 scope

- RobotFile parsing uses a safe YAML 1.2 loader (true/false only, no YAML 1.1
  `on`/`yes` booleans or leading-zero ints), rejects custom tags, anchors,
  aliases, duplicate/unknown keys, non-string keys and control characters, and
  caps bytes, nodes and nesting depth.
- Device tokens are CSPRNG-generated (`secrets.token_urlsafe(32)`), returned
  only in the accepted enrollment ack, stored only as SHA-256 hashes, compared
  in constant time, and never logged or returned by the read API.
- Logs are structured JSON and redact sensitive keys and DSN credentials; noisy
  broker/HTTP/SQL loggers are quieted. Missing MQTT/AMQP credentials fail closed
  (no `guest/guest` fallback). TLS verifies the MagicBox CA and hostname.
- **M1/M2 remain test-broker only** until Gate P items (per-device broker auth,
  device token verification and re-enrollment recovery) are closed in M3;
  gateway/API authentication (F-10) must be closed or explicitly accepted
  before real data/commands. Do not enroll real devices or use production
  credentials in M1/M2 tests.

## CI/CD on MagicBox

The Jenkins job is created by `make deploy`; its name is the app name. A push
is picked up within 5 minutes.

| Branch | Stages |
|--------|--------|
| any | Prepare (`ci` image), Lint (ruff), Test (pytest) |
| `main` | + Build (`magicbox.local:5000/<app>:<commit>`), Push (MagicBox registry, credential `registry`), Deploy (Portainer stack `<app>`, image pulled from the registry), Verify (healthy) |

The Dockerfile frontend build stage runs frontend lint/type-check/tests/build
whenever the runtime image is built (main). Branch CI frontend checks require
the shared Jenkins template to add a Node stage; this belongs to Neeskens/Cruyff.

`deploy/stack.yml` publishes `127.0.0.1:${APP_PORT}` (port from the MagicBox
apps registry) to container port 8000; Kong serves it at
`https://magicbox.local/<app>`, with the `/<app>` prefix stripped. Nothing in
`Jenkinsfile` or `deploy/` is app-specific; if the app listens on another
port, change 8000 in `Dockerfile` and `deploy/stack.yml`.

Runtime deployment needs the database/broker/MQTT environment (from the vault),
the durable `dm.commands` queue and a worker process from the same image
(`python -m app.worker`); these infrastructure values and topology belong to
Neeskens/Cruyff. See `.docs/m2-technical-notes.md` for M2 operational notes.
