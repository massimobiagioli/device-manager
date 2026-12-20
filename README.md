# device-manager

URL: `https://magicbox.local/device-manager`

## AI harness and docs

- [AGENTS.md](AGENTS.md) — operating manual for the team and AI agents.
- [.docs/CONSTITUTION.md](.docs/CONSTITUTION.md) — purpose, scope, non-negotiable requirements.
- [.docs/PRINCIPLES.md](.docs/PRINCIPLES.md) — engineering principles.
- [.docs/STACK.md](.docs/STACK.md) — pinned stack and versions.
- [.docs/analysis/functional-technical-analysis.md](.docs/analysis/functional-technical-analysis.md) — functional and technical analysis.
- [.docs/analysis/implementation-plan.md](.docs/analysis/implementation-plan.md) — 3-milestone implementation plan (user stories and deliverables).
- [.docs/analysis/mqtt-spike.md](.docs/analysis/mqtt-spike.md) — MQTT broker spike, test broker details and smoke test.
- [.docs/m1-technical-notes.md](.docs/m1-technical-notes.md) — M1 implementation notes: modules, schema, messaging, API and fake-device.
- [.docs/m1-test-evidence.md](.docs/m1-test-evidence.md) — M1 test evidence and story traceability.
- [.docs/m2-technical-notes.md](.docs/m2-technical-notes.md) — M2 channels, commands, timeout/guards, fake-device and frontend notes.
- [.docs/m2-test-evidence.md](.docs/m2-test-evidence.md) — M2 traceability and verification commands.
- [.docs/m3-technical-notes.md](.docs/m3-technical-notes.md) — M3 auth/token, rollups/retention, DLQ/retry, dashboards and soak notes.
- [.docs/m3-test-evidence.md](.docs/m3-test-evidence.md) — M3 traceability, test counts and open sign-off items.
- [.docs/operations-runbook.md](.docs/operations-runbook.md) — v1 operations runbook (auth, onboarding, dashboards, token rotation, DLQ, retry, logs).
- [.docs/analysis/performance-report.md](.docs/analysis/performance-report.md) — M3 local synthetic performance benchmark and gaps.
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

Milestone 3 adds hourly message rollups, fleet samples/rollups and retention;
provisioned Grafana dashboards in `dashboards/`; a single-user console with no
login prompt and no HTTP Basic challenge (Basic auth is removed and banned);
per-device token verification and rotation; per-device ingest rate limiting;
DLQ inspect/requeue API; explicit command retry (new `command_id`, `retry_of_id`);
bounded dispatcher retries; `/health/live` and `/health/ready`; deterministic
fake-device `soak`; and the operations runbook. Real devices/actuators/production
remain NO-GO until Gate P broker isolation and owner/security sign-off are
recorded.

### Layout

```text
app/
  api/          FastAPI routes, Pydantic schemas, RFC 7807 errors
  catalog/      hardware/firmware tables, compatibility checks and device sweep
  descriptor/   RobotFile v1 safe YAML parser, validator, canonical SHA-256 hash
  registry/     enrollment, token hashing, re-registration, descriptor versions
  state/        heartbeat contact tracking, online threshold, offline sweep
  channels/     channel validation and ingestion service
  commands/     command issuance/lifecycle, dispatch and timeout sweep
  messaging/    MQTT envelope/replies, paho publisher, RabbitMQ transport/DLQ, ingest handler
  persistence/  SQLAlchemy models, sessions, Alembic migration runner
  fake_device/  fake-device client, broker guard, scenarios and CLI
  frontend.py   static SPA serving and deep-link fallback
  stats/        rollups, fleet samples, retention and aggregation helpers
  operations/   (package) operational helpers; DLQ APIs live in api/ops.py
  security.py   CSRF/same-origin, security headers and request body cap
  main.py       API app factory (`uvicorn app.main:app`)
  celery_app.py Celery app: AMQPS broker, durable `dm.celery`, Beat schedule
  tasks.py      Celery tasks: ingest, command dispatch, heartbeat/sweeps/rollups/retention
  simulator/    C11 bare-metal templates with static ROBOTFILE_YAML, compatibility, virtual compiler, virtual device service, Playbook generator/HTML/PDF
  assistant/    PydanticAI + DeepSeek circuit assistant, config loader, validation, attachments
config/         non-secret assistant model configuration (assistant.yaml)
  ingest_gateway.py raw ingress relay (`python -m app.ingest_gateway`) -> Celery tasks
  worker.py     legacy single-process worker fallback (`python -m app.worker`)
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

# Celery runtime for device messages and periodic jobs (separate terminals):
uv run python -m app.ingest_gateway       # raw dm.ingest/dm.commands -> Celery dm.celery
uv run celery -A app.celery_app worker --loglevel=INFO --queues=dm.celery \
  --without-gossip --without-mingle --concurrency=1
uv run celery -A app.celery_app beat --loglevel=INFO \
  --schedule=/tmp/celerybeat-schedule
```

The single-process `uv run python -m app.worker` fallback remains for local
harness compatibility; do not run it next to the Celery gateway because both
would consume the same raw queues. See `.docs/analysis/celery-ingest.md`.

Configuration is environment-based; copy `.env.example` to a git-ignored `.env`
and fill real values from the vault. Never commit `.env`, credentials or device
tokens. `DATABASE_URL` uses PostgreSQL in MagicBox
(`postgresql+psycopg://...`); SQLite (`sqlite:///...`) is supported for local
tests. Alembic migrations run at API startup by default
(`RUN_MIGRATIONS_ON_STARTUP=true`) or explicitly with `uv run alembic upgrade head`.
The repository image contains the API (`CMD`), Celery worker/Beat (`celery -A
app.celery_app ...`) and ingest gateway (`python -m app.ingest_gateway`) entry
points; `FRONTEND_DIST_DIR` defaults to `/app/frontend/dist` in the image and to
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

- `GET/POST /api/v1/hardware`, `PATCH/DELETE /api/v1/hardware/{id}` — hardware
  catalog loaded by the operator: `code` (e.g. `ESP8266`), `description`,
  `active`. `code` is immutable after creation; PATCH accepts `description`
  and `active`. DELETE returns `204` for an unreferenced row and `409
  hardware_in_use` (Italian detail with firmware/device counts) without
  cascading when firmware, devices or descriptors still reference it.
  Compatibility is computed and read-only. Migration `0010_firmware_code_fixtures` trims the
  starter catalog to two real hardware fixtures (`ESP8266`, the real Espressif
  ESP8266EX part, and `RPI_PICO`, RP2040; "ESP8286" is the owner's accepted
  spelling) with one firmware `1.0.0` each; migration `0011_mock_test_fixture`
  adds the test-lab fixture hardware `MOCK` with firmware `MOCK01` (`1.0.0`) and
  exactly one seeded offline test device `Device test MOCK` (`hardware_uid`
  `mock-test-001`, active RobotFile v1 descriptor with telemetry, `set_relay`
  and `read_sensor`). Upstream release provenance is mapped in
  `.docs/analysis/hardware-firmware-catalog.md`. ESP8266EX remains Espressif's
  current ESP8266 part (no newer silicon revision).
- `GET/POST /api/v1/firmware`, `PATCH/DELETE /api/v1/firmware/{id}` — firmware
  catalog linked to hardware: `hardware_id`, `code` (required immutable mnemonic
  of exactly 6 alphanumeric characters A-Z 0-9, normalized uppercase, globally
  unique; fixture codes `ESP826`, `RPICO1` and `MOCK01`), `version` (SemVer,
  e.g. `1.0.0`), `description`, `active`; `code`, `hardware_id` and `version`
  are immutable after creation, PATCH accepts `description` and `active`; list
  responses include `hardware_code` and natural version order; unique per
  hardware/version and unique code. DELETE returns `204` for unreferenced rows
  and `409 firmware_in_use` when devices/descriptors use that version.
- `GET /api/v1/firmware/{id}/boilerplate` and
  `POST /api/v1/simulator/project-package` — the two entry points of one
  firmware project package (ADR-0012), built by `app/firmware_package.py` from
  `templates/firmware-project/`. Both return `application/zip`
  (`Cache-Control: no-store`) with the same layout: `AGENTS.md`, `README.md`,
  `Makefile` (`help` default; `doctor`, `build`, `flash`, `run`, `clean`;
  `HW=ESP8266`, `RPI_PICO` or `MOCK`), `project.json`, `robotfile.yaml`,
  `.docs/`, `.agents/skills/`, `.vscode/` (tasks: `Firmware: flash` is the
  default build task), `src/main.c`, `src/robotfile.h` (static
  `ROBOTFILE_YAML`), `src/bsp.c`, `include/bsp.h` (the simulator's read-only
  BSP contract) and `include/broker_config.h`. The boilerplate
  (`boilerplate-<CODE>-<version>.zip`) holds the files of a new simulator
  project for the row's board; the simulator export (`progetto-<slug>.zip`)
  holds the project as edited, plus its circuit. `make flash HW=MOCK` and
  `make run HW=MOCK` work with any host C compiler; physical boards need their
  toolchain and a real BSP. No secrets or fixed IPs are included.
- `GET /api/v1/simulator/assistant/status`,
  `POST /api/v1/simulator/assistant/propose` — embedded AI circuit assistant
  (PydanticAI, DeepSeek-only provider). Model and base URL come from
  `config/assistant.yaml`; `DEEPSEEK_API_KEY` lives only in the Portainer
  stack environment or a git-ignored `.env` and is mapped into the containers
  by `deploy/stack.yml`. The assistant returns a structured, server-side
  validated proposal (active catalog hardware/firmware, board match, widget
  kinds/properties, wire ports, virtual compiler check); nothing is persisted
  until the operator clicks **Applica proposta**. Optional attachment uploads
  (up to 3 files: txt, md, PDF, or photos PNG/JPG/WebP) are in-memory only,
  bounded and treated as untrusted data. Photos are sent directly to the
  vision-capable DeepSeek-V4.1-Flash model (`deepseek-flash` in
  `config/assistant.yaml`); text/PDF content is extracted server-side and
  injected as untrusted context. See `.docs/analysis/circuit-assistant.md`.
- `POST /api/v1/simulator/playbook`, `GET /api/v1/simulator/playbook/{id}`,
  `GET .../{id}/view`, `GET .../{id}/pdf` — dynamically generates and stores the
  circuit Playbook: kit list, LEGO-style step-by-step instructions, standalone
  printable HTML (opens in a new tab) and A4 PDF download. Snapshots are saved
  under `PLAYBOOK_STORAGE_DIR` (`storage/playbooks`, configurable to the
  MagicBox storage mount) with manifest/kit/HTML/PDF files and mirrored in the
  `simulator_playbooks` table with retention; validation reuses the exclusive
  simulator compatibility rules. In production the snapshots are saved in
  MagicBox RustFS object storage (`PLAYBOOK_STORAGE_BACKEND=s3`,
  `https://magicbox.local:9100`, path-style, bucket
  `device-manager-playbooks`, prefix `device-manager/playbooks`) with scoped
  credentials injected through the stack environment (`PLAYBOOK_S3_ACCESS_KEY`,
  `PLAYBOOK_S3_SECRET_KEY`, MagicBox CA `/run/magicbox-ca.crt`); the local
  filesystem backend is only a dev/test fallback. See
  `.docs/analysis/circuit-playbook.md`.
- `GET /api/v1/simulator/templates`, `POST /api/v1/simulator/compile` (requires `circuit`),
  `GET/POST /api/v1/simulator/devices`, `GET /api/v1/simulator/devices/{id}`,
  `POST /api/v1/simulator/devices/{id}/ingest`, `POST /api/v1/simulator/devices/{id}/flash`
  — C11 bare-metal circuit simulator projects (`language: "c"`) with static
  `static const char ROBOTFILE_YAML[] = "..."` in the source, server-side
  hardware/firmware/board/pin/RobotFile compatibility validation, deterministic
  virtual C11 subset compiler (rejects Arduino/C++ and MicroPython), virtual
  device promotion (real registry device with the extracted static descriptor +
  trusted simulator ingress for heartbeat/channel_data/command_ack/
  command_result), and the virtual Flash wizard endpoint. BSP boundary: minimal
  `bsp.h` wraps GPIO/timer/transport while ESP Wi-Fi/TLS and Pico W CYW43 stay
  vendor/driver code; no physical hardware is flashed; test-lab only. See
  `.docs/analysis/circuit-simulator.md` and `.docs/analysis/simulator-compatibility-robotfile.md`.
- `GET /api/v1/devices` — filters `status`, `online`, `hardware` (catalog code
  or hardware code observed on a device), `firmware_version`, `compatible`
  (`true`/`false`), `is_virtual`, and `q` (free-text search, max 64 chars:
  case-insensitive substring of the device name or device code `hardware_uid`;
  `%` and `_` are literal); sorting `sort` (`name`,
  `hardware`, `firmware_version`, `status`, `last_seen_at`) and `order`
  (`asc`, `desc`); pagination `limit` (default 20, max 100), `offset`.
  Each item includes computed read-only `compatible`. Enrollment and
  re-registration reject RobotFiles whose hardware/firmware is missing,
  mismatched or inactive (`invalid_robotfile`, path `hardware` or
  `firmware_version`) and do not insert/update the device. Toggling catalog
  active state and API startup reconcile all devices: incompatible devices
  are disabled, auto-disabled ones return active when compatible again, and
  manually disabled devices remain disabled.
- `GET /api/v1/devices/{id}` — metadata, computed online state, active
  descriptor, last command.
- `PATCH /api/v1/devices/{id}` — body `{"status": "disabled"}` or
  `{"status": "active"}`; disabled devices are never online and reject commands
  with 409; re-enabled devices stay offline until a new valid message.
- `GET /api/v1/devices/{id}/descriptors` — immutable descriptor history metadata.
- `GET /api/v1/devices/{id}/descriptors/{descriptor_id}/robotfile` — downloads
  the RobotFile as YAML (`application/yaml`, `<name>-v<version>.robot.yaml`,
  `nosniff`, `no-store`). RobotFiles are YAML only; JSON text documents are
  rejected, parsed JSON payload objects are stored as YAML, and legacy JSON rows
  are normalized to YAML on download.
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
  error, optional `late_result` / `late_result_at`, `retry_of_id` and
  `dispatch_attempts`.
- `POST /api/v1/commands/{id}/retry` — explicit retry for `failed`/`timeout` only;
  returns `202` with a new `command_id` (`retry_of_id` audit link); `409`
  `command_not_retryable` for non-terminal/succeeded; no silent auto-retry.
- `POST /api/v1/devices/{id}/rotate-token` — rotates the device bearer token and
  returns the new token once (`Cache-Control: no-store`); old token is invalid
  immediately; only the hash is stored.
- `GET /api/v1/ops/dlq` and `POST /api/v1/ops/dlq/requeue` — inspect (does not
  remove) and requeue dead letters (optional operator auth when enabled).
- `GET /health`, `/health/live` (liveness), `/health/ready` (DB/queue/worker),
  `/docs`, `/openapi.json`; static SPA assets and client-route fallback are
  served last (unknown `/api/...` and missing assets return 404, never HTML).

List responses use `{ "items": [...], "total": N, "limit": L, "offset": O }`.
### Authentication and audit identity (M3)

- **Single-user console (no login):** HTTP Basic authentication is removed and
  banned for the console; the app never sends `WWW-Authenticate` or a `401`
  login challenge. `API_AUTH_*` settings no longer exist and are ignored if
  left in old Portainer env. The console, `/docs`, `/api/v1/**` and `/ops/**`
  are served directly on the LAN behind Kong; `/health` has no auth block.
- If operator authentication is needed later, it must be an in-app branded,
  accessible login screen (SPA) or Kong SSO; never browser HTTP Basic.
  `issued_by` is the fixed `operator` label by default; a gateway-overwritten
  `AUTHENTICATED_OPERATOR_HEADER` may supply an audit actor for future Kong SSO.
  `X-Operator-Id` is always ignored.
- **CSRF protection is always enabled:** state-changing requests
  (`POST`/`PUT`/`PATCH`/`DELETE`) need `X-Device-Manager-CSRF: 1` (configurable
  via `CSRF_HEADER_NAME`/`CSRF_HEADER_VALUE`) and same-origin
  `Origin`/`Sec-Fetch-Site`; otherwise the API returns `403`
  `csrf_validation_failed`/`cross_origin_rejected`. The console adds the header
  automatically; CLI clients must send it on every write.
- Write endpoints enforce `MAX_REQUEST_BODY_BYTES` (default 64 KiB, `413
  payload_too_large`) for both declared Content-Length and chunked/streamed
  bodies; all console/API responses set CSP, nosniff, frame-deny and
  referrer-policy headers.

### Queue, MQTT and Celery topology

- MQTT listener: `magicbox.local:8883` over TLS with the MagicBox CA (ADR-0005).
- `dm.ingest` is a durable raw queue bound to `amq.topic` with **uplink-only**
  bindings: `dm.v1.enroll` and `dm.v1.*.up.#`. Server replies and downlink
  topics (`dm.v1.enroll.<uid>.reply`, `dm.v1.<id>.down.*`) must never enter
  `dm.ingest`.
- `dm.commands` is a durable raw queue. The API publishes
  `{ "command_id": "..." }` to the default exchange with routing key
  `dm.commands`.
- **Celery architecture:** `app.ingest_gateway` consumes both raw queues with
  manual ack, forwards each raw delivery as a JSON Celery task onto durable
  `dm.celery` (publisher confirms on), and acknowledges the raw delivery only
  after the Celery publish succeeds. Celery worker (`app.tasks`) executes
  `device_manager.ingest_message` (existing `IngestWorker`) and
  `device_manager.dispatch_command` (existing `CommandDispatcher`); Celery Beat
  schedules the worker heartbeat, offline/command-timeout sweeps, rollups,
  fleet samples and retention pruning. Celery uses AMQPS/CA from `QUEUE_*`,
  JSON only, `task_acks_late`, `task_reject_on_worker_lost`, no result backend
  and prefetch multiplier 1. Infra must declare `dm.celery`, grant the
  `dm-worker` user configure/write/read on `dm.celery` (queue + direct
  exchange) in addition to the raw/retry/DLQ queues, and run gateway + worker +
  Beat from the same image. `QUEUE_DECLARE_TOPOLOGY=true` only for local/dev
  broker declarations.
- Transient ingest failures are published by the Celery task to the durable
  RabbitMQ retry queues `dm.ingest.retry.1..3` (TTL 1 s, 5 s, 25 s) which
  dead-letter back to `dm.ingest` and re-enter through the gateway; after
  `WORKER_MAX_ATTEMPTS` (3) the message is published to raw `dm.ingest.dlq` and
  the task is acknowledged. Permanent validation failures are acknowledged as
  rejected and never looped. Broker-side retry queues keep delays out of Celery
  ETA memory and preserve restart durability.
- Default `CELERY_WORKER_CONCURRENCY=1` keeps the per-device/enrollment
  in-process token buckets equivalent to a single worker; each Celery child
  also gets a process-unique MQTT client id so publishers cannot disconnect
  each other. `/health` still checks DB, queue and worker heartbeat (written by
  the Beat-scheduled heartbeat task executed by the Celery worker).
- Idempotency: unique dedupe key per message plus unique
  `(device_id, message_id)` in `messages`; a duplicate delivery is acknowledged
  without side effects.
- Uplink types: `enroll`, `register`, `heartbeat`, `channel_data`,
  `command_ack`, `command_result`. Non-enroll envelopes may carry
  `device_token`; with `REQUIRE_DEVICE_TOKEN=true` (default) the worker verifies
  it against the stored SHA-256 hash and rejects missing/wrong tokens with
  `unauthorized` (without updating contact or storing the token). Replies on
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
- Timeout sweep runs via Celery Beat every `COMMAND_TIMEOUT_SWEEP_INTERVAL_S`
  (default 5 s); offline sweep every 10 s.
- M3 worker jobs: message rollups and fleet rollups every 5 minutes (2-hour
  lookback, idempotent), fleet minute sample every 60 s with DLQ depth and
  rejected count, retention prune hourly (raw messages 30 d, rollups 2 y,
  minute samples 14 d, commands 180 d; all configurable).
- Rate limits: per-device ingest token bucket (default 10 msg/s, burst 20)
  charged only after token verification so invalid attempts cannot drain a
  legitimate device's bucket; enrollment has per-hardware_uid (2/s, burst 20)
  and global (10/s, burst 50) limits; buckets are capped at
  `RATE_LIMIT_MAX_BUCKETS` with O(1) eviction. Excess messages are acknowledged
  and dropped before DB with a `rate_limited` log event. Queue prefetch remains
  bounded; normal/enroll size limits 16/64 KiB. Operator mutations (commands,
  retry, disable/enable, token rotation, DLQ requeue) log the authenticated
  `actor` in structured logs.
- Dispatcher publish failures are bounded (`COMMAND_DISPATCH_MAX_ATTEMPTS=3`,
  0.5 s backoff), then the command is marked `failed`; no infinite hot requeue.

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

# Deterministic multi-device soak
uv run python -m app.fake_device soak --robotfile examples/robotfile.example.yaml \
  --allow-test-broker --device-count 50 --interval 1 --duration 60 --seed 1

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

- Responsive left side menu: fixed desktop sidebar with grouped **Dispositivi**
  / **Hardware** / **Firmware** links, health badge and brand; below 900px it
  becomes an accessible off-canvas drawer with hamburger trigger, backdrop and
  Escape close.
- `/devices` — filters (status, online, hardware, firmware, compatibility),
  pagination, online/offline/disabled badges, read-only compatibility label,
  loading/empty/error states.
- `/hardware` — hardware catalog with full inline CRUD: Codice/Descrizione/Stato
  create form, Modifica (immutable code, editable description/active, unsaved
  changes guard), Elimina with inline confirmation and safe `409 in uso` path
  (`Disattiva invece`), filters (Stato, Cerca per codice/descrizione) and active
  `role="switch"` toggle; shared sortable `DataTable` with non-sortable Azioni
  column, sticky actions and block paginator (page size 10).
- `/firmware` — firmware catalog with **Codice** as first sortable column
  (default ascending), then Hardware, Versione, Descrizione, Attivo and
  non-sortable Azioni (`Modifica`, **Scarica Boilerplate**, `Elimina`). Full
  inline CRUD with immutable code/hardware/version, unsaved changes guard,
  inline delete confirmation with `409 in uso` + `Disattiva invece`; create form
  order Codice, Hardware, Versione, Descrizione, Stato switch; filters (Stato,
  Hardware, Cerca per codice/hardware/versione/descrizione); download ZIP with
  `Preparazione…` state, attachment filename, success toast and Italian error
  toast with `Riprova`.
- `/devices/:id` — state, RobotFile view/download panel, active descriptor
  (channels, fields, commands), disable/enable, command form with typed
  validation and simplified confirmation, command history and recent messages
  with channel filter.
- `/commands/:id` — status timeline, params, result/error, late-result banner,
  `retry_of_id` audit link, explicit **Riprova comando** for failed/timeout
  (new `command_id`) and a "new command" link (no silent retry).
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

### Grafana dashboards and operations

- `dashboards/` holds provisioned Grafana dashboards (`overview.json`,
  `messages.json`, `commands.json`) and provisioning templates for a read-only
  PostgreSQL datasource whose password comes only from Grafana environment/vault.
  Long-range volume/fleet panels use rollups. Wiring steps are in
  `dashboards/README.md`; operations procedures (auth, onboarding, disable,
  token rotation, DLQ, retry, logs, troubleshooting) are in
  `.docs/operations-runbook.md`.
- Optional Prometheus `/metrics` and Grafana alert rules (M3-US-08 Could) are
  deferred per ADR-0004; dashboards plus `/health*` are the v1 monitoring path.

### Security notes and M1/M2/M3 scope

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
- **M3 uses a single-user console with no login (HTTP Basic removed and
  banned), CSRF/Origin protections on every write, per-device token
  verification and token rotation, rate limits, security headers/body caps,
  DLQ/requeue and explicit retry.** Device token verification
  (`REQUIRE_DEVICE_TOKEN=true`) remains mandatory for non-enroll uplinks.
- **Real devices/actuators/production remain NO-GO** until Gate P closes
  per-device broker ACLs/mTLS, credential rotation for real hardware and
  security/owner sign-off; M3 test-broker scope uses fake devices only. See
  `.docs/analysis/m2-acceptance-note.md` and `.docs/m3-technical-notes.md`.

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

`deploy/stack.yml` runs the containers with host networking and binds uvicorn
to `127.0.0.1:${APP_PORT}` (port from the MagicBox apps registry); nothing
is published on `0.0.0.0`. Kong serves it at `https://magicbox.local/<app>`,
with the `/<app>` prefix stripped.

Runtime env wiring is a two-step change: a value must be present in the
Portainer stack environment **and** referenced in `x-app-environment` in
`deploy/stack.yml`. Git-ignored `.env.app.local` files are not copied into
containers, so a secret saved only there never reaches the running app.
Jenkins Verify fails the deploy if `DATABASE_URL`, `QUEUE_USERNAME`,
`QUEUE_PASSWORD`, `MQTT_USERNAME`, `MQTT_PASSWORD` or `DEEPSEEK_API_KEY` is
missing/empty in the app container, or if `PLAYBOOK_STORAGE_BACKEND=s3` without
`PLAYBOOK_S3_ACCESS_KEY`/`PLAYBOOK_S3_SECRET_KEY`. After deploy check
`/health` and `/api/v1/simulator/assistant/status` (`ready: true`).

Runtime deployment needs the database/broker/MQTT environment (from the vault),
`REQUIRE_DEVICE_TOKEN=true`, the M3 hardening settings (`CSRF_HEADER_*`,
`RATE_LIMIT_MAX_BUCKETS`, `ENROLL_*`), raw queues `dm.ingest`/`dm.commands`,
durable `dm.celery` with the `dm-worker` ACL, and four processes from the same
image: API, `python -m app.ingest_gateway`, Celery worker (`celery -A
app.celery_app worker --queues=dm.celery --without-gossip --without-mingle`)
and Celery Beat (`celery -A app.celery_app beat --schedule=/tmp/celerybeat-schedule`).
Do not keep the legacy `python -m app.worker` container running next to the
Celery gateway. The console has no operator login; HTTP Basic is removed and
banned, and any old `API_AUTH_*` env in Portainer is ignored. These
infrastructure values and Portainer services belong to Neeskens/Cruyff.
See `.docs/analysis/celery-ingest.md`, `.docs/m3-technical-notes.md` and
`.docs/operations-runbook.md` for operational notes.
