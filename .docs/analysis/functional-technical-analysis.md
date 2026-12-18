# Device Manager — Functional and Technical Analysis

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | Functional and technical analysis |
| Version | 0.3 (draft for review) |
| Date | 2026-12-17 |
| Author | Krol (Software Analyst) |
| Reviewers | Rep (Lead Dev), Neeskens (DevOps), Cruyff (Owner), Michels (AI Engineer) |
| Status | Draft — decisions in section 19 open |

> Convention: document written in English per the MagicBox golden rules.
> All numeric targets and defaults are **proposals** to confirm; they are not
> measured facts. No secrets, credentials or fixed IPs appear in this document.
>
> Change note (v0.2): added the responsive web frontend requirement — a React +
> TypeScript + Vite app in `frontend/`, built to static assets and served by
> FastAPI (sections 8.6 and 12.1). Q5 is resolved.
>
> Change note (v0.3): Q1 is resolved. The M1 spike passed with the RabbitMQ MQTT
> plugin (ADR-0005 Accepted): TLS-only listener `magicbox.local:8883`, narrow
> uplink bindings `dm.v1.enroll` and `dm.v1.*.up.#`, durable retry/DLQ topology.
> M1 remains a test-broker scope only; per-device broker auth and token
> verification stay Gate P work for real devices.

---

## 1. Executive summary

Device Manager is the central server for a fleet of MQTT-connected IoT circuits
("devices": ESP32 or Raspberry Pi Pico boards). Each device describes itself with
a YAML **RobotFile** (hardware, firmware version, channels, commands, monitored
values). On first contact a device **enrolls lazily** with a registration message;
the server creates or updates the device record and keeps its state current.

The server ingests messages from a queue, validates and dispatches them to the
owning handlers (registry, state, channels, commands), exposes a small REST API
for reading devices and sending commands, serves a responsive web frontend, and
feeds Grafana dashboards. The frontend is a React + TypeScript + Vite app kept
in `frontend/`, built to static assets and served by FastAPI on the same origin.
A **fake-device** application connects to the same queue and speaks the same
protocol, so the whole path can be tested without physical hardware.

**Recommended shape for the first increment**

- One FastAPI service in a **modular monolith** layout: API process + worker
  process from the same image, PostgreSQL as the source of truth, RabbitMQ as
  queue, Grafana reading PostgreSQL for dashboards.
- MQTT through the **RabbitMQ MQTT plugin** (already-present broker) if Neeskens
  confirms it fits; otherwise Mosquitto in front of RabbitMQ.
- Lazy enrollment on a dedicated topic: valid RobotFile in, server-assigned
  `device_id` and device token out.
- Fixed protocol v1: standard topics, JSON envelope, QoS 1 where it matters,
  idempotency by `message_id`, command tracking with ack/result/timeout.
- Responsive web UI: React + TypeScript + Vite app in `frontend/`, built into
  the service image and served by FastAPI with SPA fallback (section 8.6).
- Manual-first dashboards: messages per day/month/year, online devices,
  registrations, command success rate, by hardware and firmware.

---

## 2. Problem statement and goals

### 2.1 Problem statement

A growing set of small MQTT circuits has no single place to register, monitor,
describe and command them. Device behaviour is implicit in firmware; there is no
inventory, no live state, no reliable command path, and no view of message volume
or fleet health.

### 2.2 Goals

- **G1 — Self-describing devices.** Every device carries a RobotFile v1 that the
  server validates and stores as a versioned descriptor.
- **G2 — Lazy registration.** A device becomes known on its first valid
  enrollment message; no manual pre-creation.
- **G3 — Live state.** The server tracks online/offline state, last contact,
  firmware and descriptor versions.
- **G4 — Channel messaging.** Devices publish monitored data on named channels
  declared in the RobotFile; the server validates payloads against the descriptor.
- **G5 — Commands.** The server can send commands declared in the RobotFile and
  records the full outcome (published, acknowledged, succeeded/failed, timeout).
- **G6 — Queue-based dispatch.** Uplink messages pass through a durable queue;
  handlers are isolated and retryable.
- **G7 — Useful Grafana dashboards.** Message counts per day/month/year, online
  devices, fleet composition, command health.
- **G8 — Fake-device.** A test application exercises the same protocol in both
  directions, including failure scenarios.
- **G9 — Responsive web frontend.** Operators use a responsive React + TypeScript
  + Vite application in `frontend/`, built into the service image and served by
  FastAPI, to monitor devices and issue commands without a separate web server.

### 2.3 Non-goals (v1)

- Firmware over-the-air (OTA) updates.
- Native mobile apps, offline-first PWA behaviour, and multi-user role
  management beyond the gateway-level operator access.
- Server-side rendering (SSR) for the frontend: the UI is a client-side
  single-page app served as static files by FastAPI.
- Multi-tenant or multi-site separation (assumed single fleet; confirm Q10).
- Long-term raw message analytics beyond the retention window.
- Replacing the MQTT broker, or custom downlink channels beyond commands.

### 2.4 Assumptions

- Devices are on the MagicBox LAN (or reachable through the LAN firewall) and
  support MQTT 3.1.1.
- Raspberry Pi Pico means **Pico W** or a Pico with a network module; a classic
  Pico has no network interface (confirm Q2).
- The existing MagicBox stack is the platform: RabbitMQ, PostgreSQL, Grafana +
  Loki + Alloy, Kong, Jenkins, RustFS, Dkron. **No MQTT broker stack exists yet**
  and must be added or enabled by Neeskens.
- MagicBox apps are FastAPI services built by Jenkins and served by Kong at
  `https://magicbox.local/<app>` with the prefix stripped.
- The frontend lives in `frontend/` inside the repository, is built with Vite
  into static assets and is served by the FastAPI app on the same origin (no
  separate web server, no CORS). This follows the FastAPI "serve a frontend"
  pattern: https://fastapi.tiangolo.com/tutorial/frontend/#serve-a-frontend.

---

## 3. Glossary

| Term | Meaning |
|------|---------|
| Device | One physical circuit (ESP32 / Raspberry Pi Pico) with a stable identity. |
| RobotFile | YAML descriptor of the circuit type: hardware, firmware version, channels, commands, heartbeat. |
| Descriptor version | Immutable stored revision of a RobotFile for a device, identified by content hash. |
| Channel | Named logical message stream declared in the RobotFile (e.g. `telemetry`, `events`). |
| Enrollment | First-contact registration that creates a device and returns `device_id` + token. |
| Re-registration | Registration from a known device, typically after a firmware/RobotFile change. |
| Message envelope | Standard JSON wrapper carried on every MQTT topic. |
| Uplink / downlink | Device → server / server → device. |
| Command | Named action declared in the RobotFile, sent by the server to one device. |
| Fake-device | Test application that speaks the device protocol over MQTT/queue. |
| Frontend (SPA) | Responsive React + TypeScript + Vite app in `frontend/`, built to static assets and served by FastAPI. |
| DLQ | Dead-letter queue for messages that failed processing repeatedly. |

---

## 4. Actors and use cases

| Actor | Goal |
|-------|------|
| Device (firmware) | Enroll, register its descriptor, send heartbeats and channel data, receive commands and report outcomes. |
| Operator / developer | Use the responsive web frontend or REST API to see devices and state, inspect descriptors and messages, send commands; read Grafana dashboards. |
| Platform service (Device Manager) | Validate, register, dispatch, persist, monitor and command devices; build and serve the web frontend. |
| QA / developer | Run the fake-device to test normal and failure paths end to end; test the frontend on desktop and mobile viewports. |
| Infra (Neeskens) | Provide broker, queue, database, Grafana datasource, route and deployment; CI builds the frontend with the backend. |

### Use case diagram (context)

```mermaid
flowchart LR
  dev[Device / Firmware] -- MQTT --> broker[(MQTT Broker)]
  fake[Fake-device] -- MQTT --> broker
  broker -- binding --> q[(RabbitMQ ingest queue)]
  q --> worker[Device Manager worker]
  worker --> db[(PostgreSQL)]
  worker -- MQTT publish --> broker
  broker -- downlink --> dev
  api[Device Manager API<br/>FastAPI + frontend static files] --> db
  api -- command queue --> qcmd[(RabbitMQ command queue)]
  qcmd --> worker
  ops[Operator] --> browser[Responsive web frontend<br/>React + TypeScript + Vite]
  browser --> api
  ops --> grafana[Grafana]
  grafana --> db
  api --> qcmd
```

---

## 5. Functional requirements

### 5.1 Requirements with MoSCoW priority

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | A device enrolls lazily with an MQTT message carrying `hardware_uid` and a RobotFile; the server creates the device and returns `device_id` and a device token. | Must |
| FR-02 | The server validates the RobotFile against schema v1 and rejects invalid descriptors with a machine-readable error; failed enrollment creates no device. | Must |
| FR-03 | A known device re-registers after firmware/descriptor change; the server stores a new immutable descriptor version and updates device metadata. | Must |
| FR-04 | A device sends heartbeats; the server computes online/offline state from the descriptor heartbeat interval and last contact. | Must |
| FR-05 | A device sends data on channels declared in its RobotFile; payloads are validated against channel field definitions. | Must |
| FR-06 | Uplink messages are consumed from a durable queue, handled idempotently, and retried before landing in a DLQ. | Must |
| FR-07 | The operator can list/filter devices, read device detail (state, active descriptor, recent messages), and send a declared command with validated parameters. | Must |
| FR-08 | The server tracks each command through pending/sent/acked/succeeded/failed/timeout with timestamps and exposes its status. | Must |
| FR-09 | The server enforces a per-command timeout from the RobotFile; commands to offline/disabled devices are refused. | Must |
| FR-10 | Messages and fleet state feed Grafana dashboards: messages per day/month/year, online devices, registrations, hardware/firmware mix, command health. | Must |
| FR-11 | A fake-device enrolls, runs, sends channel data, receives and answers commands, and supports failure scenarios. | Must |
| FR-12 | Broker authentication, transport encryption, device token verification, payload size limits and safe YAML parsing protect the path. | Must |
| FR-20 | A responsive single-page frontend built with React, TypeScript and Vite lives in `frontend/`; its static assets are built into the service image and served by FastAPI at `/` with SPA fallback, working behind the Kong `/device-manager` route. | Must |
| FR-21 | The frontend lets the operator list/filter devices, open device detail (state, descriptor, recent messages), send declared commands with validation, and see command status; it consumes the same-origin `/api/v1` API. | Must |
| FR-13 | The server exposes structured JSON logs (Loki) and health endpoints; queue/DLQ depth and ingestion errors are visible in dashboards. | Should |
| FR-14 | The operator can disable/enable a device; disabled devices cannot send commands or be counted online. | Should |
| FR-15 | Raw messages and hourly rollups have configurable retention; rollups cover the year view. | Should |
| FR-22 | The frontend handles loading, empty and error states, is usable on mobile, tablet and desktop widths, and supports keyboard navigation, labelled controls and sufficient contrast. | Should |
| FR-16 | The operator can retry a failed/timed-out command explicitly (new command id; no silent auto-retry). | Could |
| FR-17 | Prometheus `/metrics` endpoint and Grafana alert rules (device offline, DLQ growing). | Could |
| FR-23 | Live device/command updates in the UI through polling or server-sent events without a full page reload. | Could |
| FR-18 | Custom downlink channels beyond declared commands. | Won't (v1) |
| FR-19 | Firmware OTA delivery. | Won't (v1) |

### 5.2 User stories and acceptance criteria

**US-01 — Lazy enrollment (FR-01, FR-02, FR-12)**
As a device, I want to enroll on first boot so that the platform knows me without
manual setup.
- Given a device publishes a valid `enroll` message on `dm/v1/enroll` with a
  unique `hardware_uid` and a valid RobotFile, when it is processed, then a
  device exists with status `active`, a new `device_id`, and the server replies
  on `dm/v1/enroll/{hardware_uid}/reply` with `device_id` and a one-time token.
- Given an invalid RobotFile (missing field, bad semver, unknown hardware,
  duplicate command name), when processed, then no device/descriptor is created
  and the reply carries `status: rejected` with an error code and field path.
- Given the same `hardware_uid` enrolls again while already enrolled, then the
  server does not issue a new token (`already_enrolled`); recovery requires an
  operator action (reset/re-enroll flow, to be specified in increment 5).
- Enrollment messages are idempotent by `message_id`: processing twice yields one
  device and one descriptor.

**US-02 — Descriptor update (FR-03)**
As a device with new firmware, I want to re-register so that the server knows my
new capabilities.
- Given an enrolled device publishes `register` on
  `dm/v1/{device_id}/up/register` with a RobotFile whose content hash differs
  from the active one, when processed, then a new immutable descriptor row is
  stored, `firmware_version` and `active_descriptor_id` are updated, and later
  commands are validated against the new descriptor.
- Given the same RobotFile hash, when processed, then no new descriptor is stored
  and the device metadata is refreshed idempotently.

**US-03 — Online state (FR-04, FR-14)**
As an operator, I want to see which devices are online so that I can trust the
fleet overview.
- Given an active device sent a message within `online_threshold` (see 6.4),
  then it is `online`; once `last_seen_at` is older than the threshold, the next
  sweep marks it `offline`.
- Given a device is `disabled`, then it is never counted online and commands are
  rejected with 409.

**US-04 — Channel data (FR-05, FR-06)**
As a developer, I want device data validated against the RobotFile so that bad
firmware cannot pollute the store.
- Given a device publishes on `up/channel/{channel}` for a channel declared
  `direction: uplink`, when the payload matches the field definitions, then the
  message is stored, counted in rollups, and `last_seen_at` is updated.
- Given an undeclared channel or payload violating a rule (missing required
  field, wrong type, out of min/max, too large), then the message is rejected
  with a logged validation error; it is not stored as valid data and not counted
  as valid traffic (counted as rejected).
- Given the same `message_id` is delivered twice, then it is processed once.

**US-05 — Commands (FR-07, FR-08, FR-09, FR-16)**
As an operator, I want to send a declared command and see its outcome.
- Given `POST /api/v1/devices/{id}/commands` with a command declared in the
  active descriptor and valid params, then the API returns 202 with a
  `command_id`; the worker publishes the command and status moves
  `pending → sent → acked → succeeded|failed`.
- Given an unknown command or invalid params, then 422 and no command is queued.
- Given an offline or disabled device, then 409.
- Given no ack/result within `timeout_s`, then status becomes `timeout`; a late
  result is stored as a late event and does not silently flip a terminal state.
- Given a duplicate `command_id` arrives at the device, the device executes it
  once (device requirement, verified with fake-device).

**US-06 — Dashboards (FR-10, FR-13, FR-15)**
As an operator, I want dashboards for volume, fleet state and command health.
- Messages per day (last 30 days), per month (last 12), per year are readable
  within the dashboard target response time; daily/months/years sum correctly
  against the hourly rollup.
- Online devices now and online trend are visible; fleet by hardware and
  firmware version; command success/failure/timeout and DLQ depth are visible.

**US-07 — Fake-device (FR-11)**
As QA, I want a fake-device so that the full flow can run without hardware.
- Given a RobotFile and a test broker, the fake-device enrolls, sends heartbeats
  and channel data at a configurable interval, receives commands, and returns
  ack + result.
- Scenarios cover: normal, offline (stop heartbeat), lossy (drop/delay), invalid
  descriptor, command failure, duplicate delivery.
- It refuses to start against a production broker unless an explicit test flag
  and non-production credentials are provided (see 14.4).

**US-08 — Responsive web frontend (FR-20, FR-21, FR-22)**
As an operator, I want a responsive web app served by FastAPI so that I can
monitor devices and send commands from a desktop or phone.
- Given the `frontend/` app is built with Vite, when the FastAPI service starts,
  then `/` serves `index.html`, hashed assets load under the configured base
  path, and client-side routes fall back to `index.html` without shadowing
  `/api`, `/health`, `/docs` or `/openapi.json`.
- Given the app is opened through Kong at
  `https://magicbox.local/device-manager/`, when the browser loads assets or a
  deep link, then Vite `base` and the router `basename` match the public path
  after the Kong prefix strip.
- Given the operator opens the device list on phone, tablet or desktop, then
  devices are listed and filterable, the detail shows state, active descriptor
  and recent messages, the command form validates against the active descriptor,
  and the resulting command status is visible.
- Given API errors, empty data or slow responses, then the UI shows readable
  loading, empty and error states; the frontend bundle never contains secrets.
- Given a client-side deep link is refreshed, then the server returns the SPA
  shell (HTTP 200) and the client router renders the requested view; unknown
  asset paths return 404.

---

## 6. Domain model

### 6.1 Entities

```mermaid
classDiagram
  class Device {
    uuid id
    string hardware_uid
    string name
    enum hardware
    string firmware_version
    enum status
    datetime last_seen_at
    uuid active_descriptor_id
  }
  class RobotFileVersion {
    uuid id
    uuid device_id
    string schema_version
    string content_hash
    json parsed
    text raw_yaml
    datetime created_at
  }
  class DeviceState {
    uuid device_id
    bool online
    datetime last_seen_at
    datetime last_heartbeat_at
  }
  class Message {
    bigint id
    uuid device_id
    uuid message_id
    string kind
    string channel
    json payload
    datetime received_at
    enum outcome
  }
  class Command {
    uuid id
    uuid device_id
    string name
    json params
    enum status
    datetime issued_at
    datetime expires_at
    json result
  }
  Device "1" --> "*" RobotFileVersion
  Device "1" --> "1" DeviceState
  Device "1" --> "*" Message
  Device "1" --> "*" Command
```

### 6.2 Device identity

- `hardware_uid`: stable identifier burned/provisioned on the board (e.g. derived
  from MAC), pattern `^[A-Za-z0-9_-]{8,64}$`. Natural key for enrollment.
- `device_id`: server-assigned, URL-safe short UUID. The device stores it plus
  its token in non-volatile memory after enrollment.
- A device has at most one active descriptor and one state row; descriptor
  history is kept for audit and troubleshooting.

### 6.3 Channels

- A **channel** is declared in the RobotFile with a name, direction (`uplink`),
  QoS and a list of fields with type and validation rules.
- Channel messages travel on `dm/v1/{device_id}/up/channel/{channel}` with a
  generic envelope (section 9). The descriptor is the contract; the server
  rejects undeclared channels and field violations.
- Reserved system message kinds are not channels: `enroll`, `register`,
  `heartbeat`, `command-ack`, `command-result`, and the downlink `command`.
- v1 supports server-to-device interaction only through **commands** declared in
  the RobotFile.

### 6.4 Device state model

```mermaid
stateDiagram-v2
  [*] --> active: valid enrollment
  active --> offline: no message for online_threshold
  offline --> active: next valid message
  active --> disabled: operator disables
  offline --> disabled: operator disables
  disabled --> offline: operator enables
```

- `online` is not a stored enum but a computed flag: `active` AND
  `last_seen_at >= now − online_threshold`.
- `online_threshold = max(2 × heartbeat_interval_s, 60 s)`, configurable; the
  descriptor default is 30 s (proposal; bounds 5–600 s).
- Any valid message updates `last_seen_at`; heartbeat additionally updates
  `last_heartbeat_at`.
- Offline detection runs as a worker sweep every 10 s (proposal).

### 6.5 Command lifecycle

```mermaid
stateDiagram-v2
  [*] --> pending: API accepts
  pending --> sent: published to downlink topic
  pending --> rejected: validation / offline / disabled
  sent --> acked: device accepted
  acked --> succeeded: result succeeded
  acked --> failed: result failed
  sent --> timeout: expires_at passed
  acked --> timeout: expires_at passed
  timeout --> succeeded: late result (recorded, flagged late)
  timeout --> failed: late result (recorded, flagged late)
  sent --> timeout: no ack
```

- Commands are validated against the **active descriptor at issue time**; the
  command stores the descriptor id used for audit.
- `expires_at = issued_at + timeout_s` (descriptor value; default 10 s, bounds
  1–300 s).
- No silent automatic retry of commands (non-idempotent risk); explicit retry
  creates a new command (FR-16).
- Device dedupes execution by `command_id` and remembers recently executed ids
  (retention on device: at least the command timeout window).

---

## 7. RobotFile v1 specification

### 7.1 Design rules

- YAML 1.2, parsed with a safe loader; no custom tags, no executable content.
- Size limit: 64 KiB UTF-8 (proposal); reject larger.
- Required top-level keys: `robotfile`, `name`, `hardware`, `firmware_version`,
  `heartbeat_interval_s`, `channels`, `commands`.
- Unknown top-level keys are rejected (fail fast, clear error path). Future
  extensions bump `robotfile` schema version.
- The descriptor describes a **device type**, not one physical instance; the
  instance identity (`hardware_uid`, `device_id`) lives in the enrollment.
- `content_hash` is SHA-256 of the canonicalized parsed document (stable key
  ordering); formatting-only changes do not create a new version.

### 7.2 Example

```yaml
robotfile: "1"
name: greenhouse-thermostat
description: ESP32 thermostat with one relay and a temperature sensor.
hardware: esp32              # esp32 | rpi_pico
firmware_version: "1.0.0"    # semver MAJOR.MINOR.PATCH
heartbeat_interval_s: 30     # 5..600

channels:
  - name: telemetry
    direction: uplink        # only uplink allowed in v1
    qos: 1                   # 0 or 1
    fields:
      - key: temperature
        type: number
        unit: "degC"
        min: -40
        max: 85
        required: true
      - key: relay_on
        type: boolean
        required: true
  - name: events
    direction: uplink
    qos: 1
    fields:
      - key: severity
        type: enum
        values: [info, warning, error]
        required: true
      - key: code
        type: string
        max_length: 64
        required: true
      - key: message
        type: string
        max_length: 256
        required: false

commands:
  - name: set_relay
    description: Switch the relay on or off.
    timeout_s: 10            # 1..300
    params:
      - name: on
        type: boolean
        required: true
  - name: read_sensor
    description: Request an immediate sensor reading.
    timeout_s: 5
    params: []
```

### 7.3 Field reference

| Path | Required | Rule |
|------|----------|------|
| `robotfile` | yes | String `"1"`; unsupported versions rejected with `unsupported_schema`. |
| `name` | yes | Slug `^[a-z0-9][a-z0-9-]{1,62}$`. |
| `description` | no | String, max 512 chars. |
| `hardware` | yes | `esp32` or `rpi_pico`. |
| `firmware_version` | yes | SemVer `MAJOR.MINOR.PATCH` (pre-release/build suffix allowed). |
| `heartbeat_interval_s` | yes | Integer 5–600; default proposal 30. |
| `channels` | yes | 1–16 entries; unique `name` `^[a-z][a-z0-9_]{1,31}$`; `direction: uplink`; `qos` 0 or 1. |
| `channels[].fields` | yes | 1–64 entries; unique `key` within channel; types: `string`, `integer`, `number`, `boolean`, `enum`. |
| field rules | — | `required` boolean (default false); `min`/`max` for integer/number; `min_length`/`max_length` for string; `values` for enum. |
| `commands` | yes | 0–32 entries; unique `name` `^[a-z][a-z0-9_]{1,31}$`; `timeout_s` 1–300 (default 10). |
| `commands[].params` | yes | List (may be empty); unique `name`; same scalar types and constraints as fields. |

### 7.4 Validation errors

Errors are returned in the enrollment/registration reply and logged with the
descriptor hash:

```json
{
  "status": "rejected",
  "error": {
    "code": "invalid_robotfile",
    "message": "commands[0].timeout_s must be between 1 and 300",
    "path": "commands[0].timeout_s"
  }
}
```

Error codes: `invalid_payload`, `invalid_robotfile`, `unsupported_schema`,
`already_enrolled`, `unauthorized`, `device_disabled`.

---

## 8. Technical architecture

### 8.1 Context and constraints

| Existing MagicBox capability | Use in Device Manager |
|------------------------------|------------------------|
| RabbitMQ 4.3.7 | Queue for ingestion, command dispatch, DLQ. **No MQTT listener today.** |
| PostgreSQL 18.6 | Registry, descriptors, state, messages, commands, rollups. |
| Grafana + Loki + Alloy | Dashboards over PostgreSQL; structured logs in Loki. |
| Kong | Route `/device-manager` → FastAPI (API + frontend static assets). |
| Jenkins + registry | Build frontend and backend, build and deploy the single service image. |
| Dkron | Available, not required if the worker loop handles sweeps and rollups. |
| No Prometheus | Dashboards read PostgreSQL rollups in v1; `/metrics` deferred. |

**Infra change required (Neeskens):** an MQTT entry point reachable by devices.
See 8.2 for the options.

### 8.2 MQTT broker decision

| Option | Pros | Cons | Verdict |
|--------|------|------|---------|
| **A. RabbitMQ MQTT plugin** | One broker already deployed; MQTT messages land natively in RabbitMQ exchanges/queues; one operational surface. | MQTT 3.1.1 only; enabling a plugin and opening 1883/8883 is an infra change; plugin behavior must be validated with a spike. | **Recommended for MVP**, subject to Neeskens' spike. |
| B. Mosquitto + RabbitMQ | Dedicated, mature MQTT broker; MQTT 5 if needed. | Second broker to deploy, monitor and patch; needs a bridge/connector to RabbitMQ. | Fallback if A fails or MQTT 5 is required. |
| C. Device → Mosquitto only, no RabbitMQ | Fewer parts for tiny fleets. | Contradicts the queue-based dispatch requirement; no durable work queue/DLQ. | Rejected. |

The application architecture below is broker-agnostic: it assumes MQTT topics are
bound or bridged into the `dm.ingest` queue.

### 8.3 Components

```mermaid
flowchart TB
  subgraph devices[Devices / fake-device]
    d1[ESP32 / Pico W]
    fd[Fake-device]
  end

  subgraph broker[MQTT + Queue]
    mqtt[MQTT listener<br/>RabbitMQ MQTT plugin or Mosquitto]
    ingest[[dm.ingest queue]]
    cmdq[[dm.commands queue]]
    dlq[[dm.ingest.dlq queue]]
  end

  subgraph service[device-manager service]
    browser[Operator browser<br/>React + TypeScript + Vite SPA]
    api[API process<br/>FastAPI + static frontend]
    worker[Worker process<br/>dispatcher]
    modules[Shared modules<br/>descriptor · registry · state · commands · stats]
  end

  pg[(PostgreSQL)]
  graf[Grafana]
  loki[Loki / Alloy]

  d1 -- MQTT publish --> mqtt
  fd -- MQTT publish --> mqtt
  mqtt -- topic binding --> ingest
  ingest --> worker
  worker --> modules
  modules --> pg
  worker -- MQTT publish --> mqtt
  mqtt -- downlink --> d1
  browser -- HTTP same origin --> api
  api --> modules
  api -- enqueue command --> cmdq
  cmdq --> worker
  worker -- retries exhausted --> dlq
  pg --> graf
  service -- JSON logs --> loki
```

### 8.4 Runtime packaging

- **Single image, two processes**: `api` (uvicorn) and `worker` (dispatcher,
  publisher, timeout sweep, offline sweep, rollup job), sharing code modules.
  Deployment: one container with both processes is simpler, but two containers
  from the same image scale and restart independently. **Proposal:** two
  containers (or two proc entries) in one Portainer stack, one image.
- **Modular monolith** modules: `descriptor` (parse/validate/hash),
  `registry` (devices + descriptors), `state` (heartbeat/online),
  `channels` (payload validation + persistence), `commands` (lifecycle,
  timeouts), `stats` (rollups), `api` (HTTP). Clear module boundaries make a
  later split easy without paying microservice costs now.
- **Stack alignment:** built from the MagicBox FastAPI app template, Jenkins
  pipeline, image in the local registry, Kong route `/device-manager`.
- **Single image includes the frontend:** the multi-stage Docker build compiles
  the `frontend/` app and copies its static output into the FastAPI runtime
  image; there is no separate frontend server or runtime Node process.
- **Database migrations:** versioned SQL/Alembic migrations run at deploy or
  startup in a controlled migration step, not implicitly on every request.

### 8.5 Queue topology

| Queue | Bound to / producer | Consumer | Purpose |
|-------|---------------------|----------|---------|
| `dm.ingest` | MQTT topic prefix `dm/v1/` (via exchange binding/bridge) | worker | All uplink messages: enroll, register, heartbeat, channel data, command acks/results. |
| `dm.commands` | API / outbox-style publisher (exchange `dm.out`) | worker publisher | Downlink commands waiting to be published to MQTT. |
| `dm.ingest.dlq` | failed messages after retries | operator / future replay tool | Poison messages and transient failures beyond retry limit. |

- Queues, exchanges and bindings are durable; messages are persistent.
- Worker: manual ack after successful DB transaction; prefetch bounded
  (proposal 20); retry up to 3 times with exponential backoff (e.g. 1 s, 5 s,
  25 s) via a retry queue or delayed exchange; permanent validation failures are
  not retried, they are logged and acknowledged as rejected.
- Idempotency: unique `(device_id, message_id)` in `messages`; duplicate
  delivery is acknowledged without side effects.
- Downlink publish: worker consumes `dm.commands`, publishes to
  `dm/v1/{device_id}/down/command`, marks the command `sent`. If the process
  crashes between publish and mark, the device may receive a duplicate; the
  device dedupes by `command_id`.
- `ingest` exchange naming details depend on the broker choice (8.2) and are
  validated in the spike.

### 8.6 Frontend build and serving

The frontend is a responsive **React + TypeScript** single-page application
built with **Vite**, kept in `frontend/` inside the repository. Exact React,
TypeScript, Vite and Node versions are pinned in `frontend/package.json` and its
lockfile when the scaffold is created (not guessed in this analysis).

```text
device-manager/
  app/                 # FastAPI API + worker
  frontend/            # React + TypeScript + Vite app
    src/
    public/
    index.html
    package.json
    vite.config.ts
    dist/              # build output, generated, not committed
  tests/
```

- **Build (multi-stage Docker):** a Node build stage runs `npm ci` and
  `npm run build`; the output `frontend/dist` is copied into the Python runtime
  image (e.g. `/app/frontend/dist`). Node is build-only and is not part of the
  runtime image.
- **Serving:** FastAPI registers `/api/v1/...`, `/health`, `/docs` and
  `/openapi.json` first, then mounts the built directory with
  `StaticFiles(directory=..., html=True)` at `/` and adds a catch-all route
  returning `index.html` for client-side routes, following
  https://fastapi.tiangolo.com/tutorial/frontend/#serve-a-frontend. API routes
  always win over the SPA fallback; unknown asset paths return 404, never HTML.
- **Public base path:** Kong strips the `/device-manager` prefix before
  forwarding to FastAPI, while the browser still sees
  `https://magicbox.local/device-manager/`. Vite `base` and the React router
  `basename` must therefore use the public path (`/device-manager/` in the
  MagicBox image, `/` for local development, configurable at build time through
  a variable such as `VITE_BASE_PATH`). Without this, hashed assets and deep
  links resolve outside the Kong route.
- **Caching:** `index.html` is served no-cache; content-hashed files under
  `assets/` are immutable and cached long.
- **Local development:** `npm run dev` runs the Vite dev server with `/api`
  proxied to the local FastAPI server; production uses only the FastAPI origin.
- **CI:** Jenkins runs frontend lint, type-check, tests and the production build
  before building the image; the lockfile is committed and Node/npm versions are
  pinned.
- **Same-origin API:** the browser calls `/api/v1/...` (or `${base}api/v1/...`
  derived from the configured base path) on the same origin; no CORS
  configuration and no proxy in production.
- **Secrets:** Vite `VITE_*` variables are embedded in the public bundle; they
  may hold public configuration only (base path, API prefix, feature flags),
  never credentials or tokens.

---

## 9. Messaging contract

### 9.1 Topics

| Topic | Direction | QoS | Purpose |
|-------|-----------|-----|---------|
| `dm/v1/enroll` | device → server | 1 | First-contact enrollment (hardware_uid + RobotFile). |
| `dm/v1/enroll/{hardware_uid}/reply` | server → device | 1 | Enrollment result (device_id, token or error). |
| `dm/v1/{device_id}/up/register` | device → server | 1 | Re-registration / descriptor update. |
| `dm/v1/{device_id}/down/register-ack` | server → device | 1 | Registration result/error. |
| `dm/v1/{device_id}/up/heartbeat` | device → server | 0 | Liveness signal. |
| `dm/v1/{device_id}/up/channel/{channel}` | device → server | 0/1 per descriptor | Data on a declared uplink channel. |
| `dm/v1/{device_id}/up/command-ack` | device → server | 1 | Command accepted/rejected. |
| `dm/v1/{device_id}/up/command-result` | device → server | 1 | Command outcome. |
| `dm/v1/{device_id}/down/command` | server → device | 1 | Command to execute. |

- `{device_id}` is the server-assigned id; `{hardware_uid}` matches
  `^[A-Za-z0-9_-]{8,64}$`; `{channel}` matches the descriptor rule.
- Broker ACL intent: a device may only publish on its own `up/` subtree and
  subscribe to its own `down/` and enrollment reply subtrees; enrollment is the
  only open publish path and requires the enrollment credential.
- MQTT client id = `device_id` after enrollment, `hardware_uid` before.

### 9.2 Common envelope (uplink)

```json
{
  "spec_version": "1",
  "message_id": "0b0f0b9e-6f1a-4f0e-9d7e-6f5c1a2b3c4d",
  "type": "channel_data",
  "device_id": "d3f1c2a4-8b7e-4c1a-9f20-1a2b3c4d5e6f",
  "channel": "telemetry",
  "sent_at": "2026-12-17T14:00:12Z",
  "payload": {
    "temperature": 21.5,
    "relay_on": true
  }
}
```

- `message_id`: UUID v4 generated by the device per published message.
- `type`: `enroll`, `register`, `heartbeat`, `channel_data`, `command_ack`,
  `command_result`.
- `sent_at`: RFC 3339 UTC device clock; **informational only**. Server time of
  receipt is authoritative for state and ordering.
- `payload`: type-specific (below). For `enroll`, `device_id` is absent.

### 9.3 Payloads

**Enroll** (`dm/v1/enroll`):

```json
{
  "spec_version": "1",
  "message_id": "…",
  "type": "enroll",
  "sent_at": "…",
  "payload": {
    "hardware_uid": "esp32-a1b2c3d4e5f6",
    "name": "Greenhouse thermostat",
    "robotfile": { "robotfile": "1", "name": "greenhouse-thermostat", "…": "…" }
  }
}
```

`robotfile` is the parsed YAML object (YAML text is also accepted as a string
for simplicity on constrained devices; server parses safely and applies the same
validation). The RobotFile document itself is YAML only: parsed objects are
stored as YAML, JSON text documents are rejected, and downloads are YAML. The
server replies:

```json
{
  "spec_version": "1",
  "message_id": "…",
  "type": "enroll_ack",
  "status": "accepted",
  "device_id": "d3f1c2a4-…",
  "device_token": "<opaque one-time token>",
  "heartbeat_interval_s": 30
}
```

On rejection: `status: "rejected"` plus `error` object (section 7.4), no
`device_id`/token.

**Register** (`up/register`): same as enroll payload minus `hardware_uid` (the
device is authenticated and identified by its topic/credentials), carrying the
full RobotFile. Server replies on `down/register-ack` with
`status: accepted|rejected`, optional `descriptor_id` and error.

**Heartbeat** (`up/heartbeat`):

```json
{
  "spec_version": "1",
  "message_id": "…",
  "type": "heartbeat",
  "device_id": "…",
  "sent_at": "…",
  "payload": { "uptime_s": 3600, "firmware_version": "1.0.0" }
}
```

**Channel data** (`up/channel/{channel}`): envelope with `type: "channel_data"`,
`channel`, and `payload` object validated against the channel fields. Unknown
extra fields are rejected (strict contract).

**Command** (downlink, `down/command`):

```json
{
  "spec_version": "1",
  "command_id": "c1a2b3c4-d5e6-4f70-8a9b-0c1d2e3f4a5b",
  "device_id": "…",
  "name": "set_relay",
  "params": { "on": true },
  "issued_at": "2026-12-17T14:05:00Z",
  "expires_at": "2026-12-17T14:05:10Z"
}
```

**Command ack** (`up/command-ack`): `payload` = `{ "command_id": "…",
"status": "accepted" | "rejected", "reason": "optional" }`.

**Command result** (`up/command-result`): `payload` = `{ "command_id": "…",
"status": "succeeded" | "failed", "result": { }, "error": "optional" }`.

### 9.4 Delivery semantics

- **At-least-once** end to end: MQTT QoS 1 + durable queue + manual ack +
  idempotent handlers. Exactly-once is not promised.
- **Ordering** is not relied upon across messages or reconnects; state uses
  server receive time, and command state transitions use monotonic lifecycle
  rules (a terminal state is not overwritten; late results are recorded).
- **Payload limits** (proposal): envelope ≤ 16 KiB for normal messages; enroll /
  register ≤ 64 KiB including RobotFile. Oversized payloads are rejected and
  logged, never queued unbounded.
- **Rate limiting** (proposal): per-device cap on ingest (e.g. 20 msg/s burst,
  configurable); excess is dropped with a metric/log before hitting the DB.

---

## 10. Key flows

### 10.1 Lazy enrollment

```mermaid
sequenceDiagram
  participant D as Device
  participant B as MQTT Broker
  participant Q as dm.ingest
  participant W as Worker
  participant DB as PostgreSQL

  D->>B: CONNECT (enrollment credential)
  D->>B: SUBSCRIBE dm/v1/enroll/{hardware_uid}/reply
  D->>B: PUBLISH dm/v1/enroll (enroll + RobotFile)
  B->>Q: route message
  Q->>W: deliver
  W->>W: validate envelope + RobotFile v1
  alt valid and new
    W->>DB: insert device, descriptor v1, state
    W->>B: PUBLISH enroll reply (device_id, token)
    B-->>D: enroll_ack
    D->>D: store device_id + token in NVM
  else invalid
    W->>B: PUBLISH enroll reply (rejected + error)
    B-->>D: enroll_ack rejected
  end
  W->>Q: ack
```

- The device retries enrollment with backoff (e.g. 1, 2, 4 … 30 s) until it
  gets a reply; retries reuse the same `message_id` (idempotent).
- No manual approval step in v1; the enrollment credential gates enrollment.

### 10.2 Re-registration after firmware update

Device boots with new firmware + updated RobotFile → publishes `register` on its
own `up/register` → worker validates, stores a new descriptor if the content
hash changed, updates `firmware_version`, replies on `down/register-ack`.
Subsequent commands are validated against the new descriptor.

### 10.3 Channel message ingestion

```mermaid
sequenceDiagram
  participant D as Device
  participant B as MQTT Broker
  participant Q as dm.ingest
  participant W as Worker
  participant DB as PostgreSQL

  D->>B: PUBLISH up/channel/telemetry
  B->>Q: route
  Q->>W: deliver
  W->>DB: dedupe (device_id, message_id)
  W->>W: validate channel + fields
  W->>DB: tx: insert message, update last_seen, upsert rollup
  W->>Q: ack
```

### 10.4 Command dispatch

```mermaid
sequenceDiagram
  participant O as Operator
  participant A as API
  participant DB as PostgreSQL
  participant Q as dm.commands
  participant W as Worker
  participant B as MQTT Broker
  participant D as Device

  O->>A: POST /devices/{id}/commands {name, params}
  A->>DB: load device + active descriptor
  A->>A: validate name/params, online/disabled
  A->>DB: insert command pending (expires_at)
  A->>Q: publish command_id
  A-->>O: 202 {command_id}
  Q->>W: deliver
  W->>B: PUBLISH down/command
  B-->>D: command
  W->>DB: status sent, sent_at
  D->>B: PUBLISH up/command-ack
  B->>Q: route
  Q->>W: deliver
  W->>DB: status acked
  D->>B: PUBLISH up/command-result
  B->>Q: route
  Q->>W: deliver
  W->>DB: status succeeded/failed
  O->>A: GET /commands/{command_id}
  A->>DB: read status
  A-->>O: 200
```

### 10.5 Timeout and offline sweeps

- Worker loop every ~5 s: commands whose `expires_at` passed and not terminal →
  `timeout`; log event.
- Worker loop every ~10 s: active devices with `last_seen_at` older than
  `online_threshold` → `offline`; log transition event. Fleet sample written
  once per minute.

---

## 11. Data model

Proposal; column details and types are finalized by Rep in migrations.

| Table | Purpose | Key fields / constraints |
|-------|---------|--------------------------|
| `devices` | Device registry | `id` uuid PK, `hardware_uid` unique, `name`, `hardware`, `firmware_version`, `status` (`active`/`disabled`), `active_descriptor_id` FK, `enrolled_at`, `last_seen_at`, `created_at`, `updated_at` |
| `device_credentials` | Device auth | `device_id` PK/FK, `token_hash` (SHA-256), `created_at`, `rotated_at`; token plaintext never stored |
| `robotfiles` | Immutable descriptor versions | `id` uuid PK, `device_id` FK, `schema_version`, `hardware`, `firmware_version`, `content_hash`, `raw_yaml` (or JSONB parsed), `created_at`; unique `(device_id, content_hash)` |
| `messages` | Raw uplink log / dedupe | `id` bigserial, `device_id`, `message_id` uuid, `kind`, `channel` nullable, `payload` jsonb, `received_at`, `outcome` (`ok`/`rejected`), `error` text; unique `(device_id, message_id)`; index `(device_id, received_at)` |
| `message_rollup_hourly` | Volume for dashboards | `bucket` timestamptz, `device_id`, `kind`, `channel`, `count`; PK `(bucket, device_id, kind, channel)` |
| `fleet_samples_minute` | Fleet trend | `sampled_at` timestamptz, `registered`, `online`, `offline`, `disabled`, `dlq_depth`; retained short term |
| `fleet_rollup_hourly` | Long-term fleet trend | `bucket`, `avg_online`, `max_online`, `avg_registered`; retained 2 years |
| `commands` | Command tracking | `id` uuid PK, `device_id` FK, `descriptor_id` FK, `name`, `params` jsonb, `status`, `issued_by`, `issued_at`, `sent_at`, `acked_at`, `completed_at`, `expires_at`, `result` jsonb, `error`, `attempts`; index `(device_id, issued_at)`, partial index on non-terminal statuses for sweeps |
| `audit_log` (optional, Could) | Admin actions | `id`, `actor`, `action`, `target`, `at`, `details` jsonb |

**Retention defaults (proposal):** raw `messages` 30 days; hourly message and
fleet rollups 2 years; `fleet_samples_minute` 14 days; commands 180 days;
descriptor versions kept indefinitely. All configurable via environment/settings.

**Rollups:** a worker job runs every 5 minutes (proposal), recomputes the last
2 full hours from `messages` with idempotent upserts (`ON CONFLICT … DO UPDATE`),
and prunes expired rows on a schedule. Recomputing overlapping windows removes
the risk of missed increments after a crash.

**Indexes:** listed above cover the main queries: device message history,
command sweeps, and dashboard time-range aggregation.

---

## 12. REST API (v1)

Served by FastAPI; exposed through Kong at `https://magicbox.local/device-manager/`.
Auth: gateway-level credential (same pattern as other MagicBox apps); command
issuer recorded in `issued_by`. Detailed auth mechanism is an infra/app decision
(no secrets in this document).

| Method | Path | Purpose | Status codes |
|--------|------|---------|--------------|
| GET | `/health` | Liveness/readiness incl. DB/queue connectivity | 200, 503 |
| GET | `/api/v1/devices` | List/filter devices (`status`, `online`, `hardware`, `firmware_version`, pagination) | 200 |
| GET | `/api/v1/devices/{id}` | Detail: metadata, state, active descriptor, last command | 200, 404 |
| GET | `/api/v1/devices/{id}/descriptors` | Descriptor history metadata | 200 |
| GET | `/api/v1/devices/{id}/messages` | Recent messages, filters kind/channel/time, paginated | 200 |
| POST | `/api/v1/devices/{id}/commands` | Send declared command `{name, params}` | 202, 400, 404, 409, 422 |
| GET | `/api/v1/devices/{id}/commands` | Command history | 200 |
| GET | `/api/v1/commands/{id}` | Command status/result | 200, 404 |
| PATCH | `/api/v1/devices/{id}` | Enable/disable device | 200, 404, 422 |

**Error model:** RFC 7807 `application/problem+json`:

```json
{
  "type": "about:blank",
  "title": "Device offline",
  "status": 409,
  "detail": "Device d3f1… is offline; command not queued.",
  "code": "device_offline"
}
```

**Command request validation:** command name must exist in the active
descriptor; params must satisfy each param's type/required/min/max; no extra
params; `issued_by` from the authenticated principal.

**Examples:**

```http
POST /api/v1/devices/d3f1c2a4-8b7e-4c1a-9f20-1a2b3c4d5e6f/commands
Content-Type: application/json

{ "name": "set_relay", "params": { "on": true } }
```

```json
{
  "command_id": "c1a2b3c4-d5e6-4f70-8a9b-0c1d2e3f4a5b",
  "status": "pending",
  "expires_at": "2026-12-17T14:05:10Z"
}
```

### 12.1 Frontend application (React + TypeScript + Vite)

The operator interface is a responsive SPA in `frontend/`. It talks only to the
same-origin REST API; it has no direct MQTT or database access and no separate
backend-for-frontend.

**v1 screens and capabilities**

| View | Content and actions |
|------|---------------------|
| Device list `/devices` | Table/cards with name, hardware, firmware, status (online/offline/disabled), last seen; filters by status, hardware, firmware; pagination; loading, empty and error states. |
| Device detail `/devices/:id` | Header with state and actions (disable/enable, refresh); tabs/sections for overview, active descriptor (channels, fields, commands), recent messages with channel filter, command history. |
| Send command | Form generated from the commands in the active descriptor: typed inputs, required/range validation before submit, validation errors mapped to fields, confirmation step for actuating commands, success/error feedback with `command_id`. |
| Command detail `/commands/:id` | Status timeline (`pending → sent → acked → succeeded/failed/timeout`), params, result/error, timestamps; explicit retry action when enabled (FR-16). |
| App shell | Responsive navigation, backend health/indicator, global error boundary and retry, no dead ends on small screens. |

**UX and responsiveness**

- Mobile-first layout; usable from 360 px to desktop widths; tables adapt with
  horizontal scroll or card layout; touch targets comfortably sized; no
  horizontal page scroll.
- Loading skeletons or spinners, empty states with guidance, RFC 7807 API errors
  shown in plain language with correlation details.
- Accessibility: semantic HTML, labelled inputs, keyboard navigation, visible
  focus, adequate contrast (WCAG 2.1 AA target, proposal).
- Status freshness: v1 refreshes device/command data by polling (proposal:
  every 10 s on detail views, 30 s on lists, pause when the tab is hidden) plus
  a manual refresh; SSE/live updates are a Could (FR-23).

**Technical conventions**

- Vite + React + TypeScript with `strict` mode; a single typed API client module
  wrapping `fetch`, base path handling, JSON parsing and problem+json errors.
- Client-side routes use a router `basename` matched to the public base path
  (`/device-manager` under Kong, `/` locally). Route paths in this table are
  relative to that basename.
- No secrets, tokens or environment credentials in the bundle or source;
  authentication is the same gateway-level operator access as the API.
- Suggested test setup (proposals): unit/component tests with Vitest and Testing
  Library, production build + type-check in CI, and one Playwright smoke test
  through the FastAPI/Kong path covering list → detail → command.
- Out of scope in v1: SSR, offline PWA, native apps, admin/RBAC screens.

---

## 13. Grafana dashboards

**Data source:** Grafana PostgreSQL (already-deployed Grafana; add datasource via
infra config). Dashboard timezone: UTC unless the operator prefers local time
(confirm Q7). Auto-refresh 30 s for operational panels, 5 m for trend panels.

### 13.1 Dashboard "Device Manager — Overview"

| Panel | Type | Definition |
|-------|------|------------|
| Registered devices | Stat | `count(*)` from `devices` (optionally split active/disabled). |
| Online devices now | Stat + % | Active devices with `last_seen_at >= now() - threshold`; percentage of active. |
| Offline devices | Stat | Active minus online. |
| Messages today | Stat | Sum of `message_rollup_hourly.count` since local midnight (or last 24 h). |
| Commands today | Stat | Count from `commands` issued today; success ratio. |
| Online devices trend | Time series | `fleet_samples_minute.online` over selected range (or hourly rollup for long ranges). |
| Registrations per day | Bar chart | Devices grouped by `enrolled_at::date`. |
| Fleet by hardware | Pie/donut | `devices` grouped by `hardware`. |
| Fleet by firmware | Table | `devices` grouped by `firmware_version` with online count. |
| Recent errors / DLQ | Stat | Rejected messages in last hour; `dlq_depth` from fleet sample. |

### 13.2 Dashboard "Device Manager — Messages"

| Panel | Type | Definition |
|-------|------|------------|
| Messages per day (30 d) | Bar | Hourly rollup grouped by day: `date_trunc('day', bucket)` in dashboard timezone. |
| Messages per month (12 m) | Bar | Hourly rollup grouped by month. |
| Messages per year | Bar | Hourly rollup grouped by year (needs 2-year rollup retention). |
| Messages by kind/channel | Stacked bar | Rollup grouped by `kind` / `channel`. |
| Top devices by volume | Table/bar | Sum per device over selected range, top 10. |
| Rejected messages | Time series | Rejected outcome from messages (short window) / logged errors. |

Example SQL (Grafana PostgreSQL, messages per day):

```sql
SELECT
  $__timeGroupAlias(bucket, '1d'),
  sum(count) AS "messages"
FROM message_rollup_hourly
WHERE $__timeFilter(bucket)
GROUP BY 1
ORDER BY 1;
```

### 13.3 Dashboard "Device Manager — Commands"

| Panel | Type | Definition |
|-------|------|------------|
| Command outcomes (range) | Stat/bar | Count of `commands` by status. |
| Success rate | Gauge | `succeeded / terminal` in range. |
| Command volume over time | Stacked bar | Grouped by status over time. |
| Command latency | Time series | p50/p95 of `acked_at - sent_at` and `completed_at - sent_at` (where timestamps exist). |
| Top failing commands | Table | Group by `name`, count failed/timeout. |
| Pending/sent backlog | Stat | Non-terminal commands older than expected. |

### 13.4 Dashboard "Device Manager — Devices" (optional)

Device table with status, hardware, firmware, last seen, active descriptor hash;
device message history link (API/Explore). Out of scope for MVP if time-boxed.

**Definition of done for dashboards:** each dashboard JSON lives in the project
repo (`dashboards/` directory) and is provisioned via Grafana provisioning;
panels show no data cleanly before the first message; queries use rollups for
ranges above 48 h so the year panel stays fast.

---

## 14. Fake-device

### 14.1 Purpose

An application that connects to the same broker/queue as a real device and can
send and receive messages, used for local development, integration tests, demos
and QA acceptance of every FR above.

### 14.2 Behaviour

- Python CLI packaged in the project (`tools/fake_device` or a `fake-device`
  subpackage), uses the same topic contract and RobotFile parser/validator.
- **Enroll**: generates or accepts a `hardware_uid`, sends `enroll` with a
  RobotFile, waits for `enroll_ack`, stores `device_id`/token in a local state
  file (test-only, not committed).
- **Run**: connects as device, subscribes to its downlink topics, publishes
  heartbeats at `heartbeat_interval_s` (scaled by `--speed` if desired), sends
  simulated values for each uplink channel at a configurable interval, and
  handles commands from the RobotFile with stub handlers that return configured
  results.
- **Manual operations**: `send <channel> <json>`, `command` listener output,
  `emit-event`, `re-register --robotfile new.yaml`.
- **Command handling**: dedupes by `command_id`; sends `command-ack` then
  `command-result`; configurable delay, failure or silence (to test timeout).

### 14.3 Scenarios

| Scenario | What it does | Verifies |
|----------|--------------|----------|
| `normal` | Enroll, heartbeat, periodic channel data, answer commands | Happy path end to end |
| `soak` | N devices × M minutes at configured rate | Rollups, online counts, load sanity |
| `offline` | Stops heartbeats for a duration then resumes | Offline/online state transitions |
| `lossy` | Randomly drops/delays uplink messages | Idempotency/retry; no double counting |
| `invalid-robotfile` | Sends a broken descriptor | Rejection with error code, no device created |
| `command-fail` | Rejects or fails every command | Ack/result failure states |
| `command-timeout` | Ignores commands | Timeout sweep and late-result handling |
| `duplicate` | Publishes the same `message_id` twice | Dedupe |

- Deterministic mode with a seed for tests; `--device-count` and `--interval`
  drive soak tests.
- pytest integration tests start the stack (compose or test fixtures) and run a
  fake-device scenario, asserting API/database outcomes.

### 14.4 Guard rails

- Fake-device uses an **enrollment credential from the environment**; no secret
  is stored in the repo or docs.
- It refuses to run if the target host is not explicitly marked as test
  (`--allow-test-broker` plus a non-production broker/vhost), to avoid enrolling
  fake devices into the production fleet by accident. Recommended: dedicated
  `device-manager-test` vhost/user on the broker.

---

## 15. Non-functional requirements

Targets marked *(proposal)* must be confirmed against expected fleet size (Q3);
they are goals, not measured benchmarks.

| ID | Area | Requirement |
|----|------|-------------|
| NFR-PERF-1 | Latency | p95 uplink receipt → persisted + state updated ≤ 1 s on LAN *(proposal)*. |
| NFR-PERF-2 | Commands | p95 command API → device receipt ≤ 3 s on LAN; device ack recorded ≤ 5 s *(proposal)*. |
| NFR-PERF-3 | Throughput | Sustain 50 devices at 0.2 msg/s average with 100 msg/s bursts *(proposal, confirm Q3)*. |
| NFR-PERF-4 | Dashboards | Panels ≤ 3 s for 30-day range and ≤ 5 s for yearly range using rollups *(proposal)*. |
| NFR-REL-1 | Durability | No lost accepted uplink once broker/queue acknowledges; durable queues + persistent messages; at-least-once + dedupe. |
| NFR-REL-2 | Recovery | Worker crash mid-message → message redelivered/retried; no duplicate side effects; commands remain tracked. |
| NFR-REL-3 | Idempotency | Duplicate enroll/register/channel/command messages produce a single effect. |
| NFR-REL-4 | Poison messages | Invalid/poison messages go to DLQ after bounded retries without blocking the queue. |
| NFR-SEC-1 | Transport | MQTT over TLS (8883) with MagicBox CA where device supports it; broker ports limited to LAN via firewall; anonymous access disabled. |
| NFR-SEC-2 | Identity | Enrollment requires a fleet enrollment credential; per-device token issued at enrollment and stored hashed at rest; tokens never logged. |
| NFR-SEC-3 | Input safety | Safe YAML loading, strict schemas, size limits, per-device rate limits, strict param validation before publishing commands. |
| NFR-SEC-4 | Least privilege | Devices can only address their own topics; API exposed via Kong with authentication; command issuance audited (`issued_by`). |
| NFR-SEC-5 | Secrets | Only in Ansible vault / environment; none in repo, docs, logs or dashboards. |
| NFR-OBS-1 | Logs | JSON logs to stdout with `message_id`/`command_id` correlation; shipped to Loki by Alloy. |
| NFR-OBS-2 | Health | `/health` reflects API, DB and queue connectivity; worker exposes a liveness signal (heartbeat row/log). |
| NFR-OBS-3 | Metrics (Could) | `/metrics` Prometheus endpoint for ingest rate, handler latency, queue lag, DLQ depth. |
| NFR-MAINT-1 | Tests | Unit tests for descriptor validation and command state machine; integration tests with fake-device; frontend lint, type-check, component tests and a smoke test through FastAPI/Kong; coverage target agreed with QA. |
| NFR-MAINT-2 | Deploy | Same template/CI/CD as MagicBox apps; idempotent deploy; multi-stage image build includes frontend static assets; pinned base image and dependencies via lockfile. |
| NFR-FE-1 | Responsiveness | Frontend usable from 360 px to desktop widths without horizontal page scroll; tables adapt; touch-friendly controls *(proposal)*. |
| NFR-FE-2 | Frontend performance | Initial gzipped JS+CSS bundle ≤ 300 kB *(proposal to validate after scaffold)*; fast route transitions; polling interval configurable. |
| NFR-FE-3 | Accessibility | Keyboard navigation, visible focus, labelled controls, WCAG 2.1 AA contrast target *(proposal)*. |
| NFR-FE-4 | Static serving | Frontend built into the same image and served by FastAPI at `/`; SPA fallback excludes `/api`, `/health`, `/docs`, `/openapi.json`; works behind Kong `/device-manager`. |
| NFR-FE-5 | Frontend security | No secrets in the bundle (`VITE_*` is public); same-origin API calls; React output escaping; no tokens in URLs; a restrictive CSP/frame policy where feasible. |
| NFR-FE-6 | Frontend maintainability | TypeScript strict mode, lint and type-check in CI, committed lockfile; versions recorded in `frontend/package.json` and `.docs/STACK.md` when scaffolded. |
| NFR-IOT-1 | Device limits | Protocol fits ESP32/Pico W: MQTT 3.1.1, small JSON payloads, QoS 0/1, no shared subscriptions required. |
| NFR-IOT-2 | Offline tolerance | Devices retry enrollment/registration with backoff and buffer/continue when broker is unreachable (firmware responsibility; contract documented). |

---

## 16. Failure handling and edge cases

| Situation | Expected behaviour |
|-----------|--------------------|
| Enroll with invalid RobotFile | Reply `rejected` + error code/path; no device created; counted as rejected; not retried as transient. |
| Enroll from already-enrolled `hardware_uid` | Reply `already_enrolled`; no token re-issue; logged; operator recovery path later. |
| Re-register with same descriptor hash | Idempotent metadata refresh; no new descriptor row. |
| Re-register with firmware downgrade | Accepted and recorded as new descriptor version; warning logged (no blocking in v1). |
| Channel data for undeclared channel | Rejected and logged (outcome `rejected`); any authenticated message updates `last_seen_at`, but rejected payloads never count as valid traffic. |
| Payload violates field rule | Rejected with field error; not stored as valid; visible in logs/rejected metric. |
| Duplicate `message_id` | Acked, no side effect, not double-counted. |
| Worker/DB temporarily unavailable | Message requeued/retried with backoff; after N attempts → DLQ; alert via dashboard. |
| Command sent while device goes offline | Command times out; API reads `timeout`; explicit retry creates a new command. |
| Command result arrives after timeout | Stored with `late` flag; terminal `timeout` remains, result visible in `commands.result`/audit. |
| Broker restarts | Durable queues/bindings; devices reconnect and re-send unacked QoS 1 messages; heartbeat refreshes state. |
| Malformed JSON on any topic | Rejected at deserialization; not retried; logged, DLQ optional/after validation failure (never looped). |
| Device clock wrong | `sent_at` only informational; server receive time used for state, ordering and rollups. |
| Browser refreshes a client-side route (`/devices/:id`) | FastAPI returns `index.html` (SPA fallback, HTTP 200); API/health/docs paths are never swallowed by the fallback. |
| Frontend opened through Kong `/device-manager/` with wrong base | Vite `base` and router `basename` match the public path; smoke test hits the Kong URL, not only loopback. |
| Request for a missing asset | 404 from static serving, never the SPA HTML. |
| API unavailable or returns 4xx/5xx | Frontend shows an error state with retry and the RFC 7807 detail; no blank screen or crash. |

---

## 17. Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| RabbitMQ MQTT plugin does not behave as needed (routing, TLS, ACL, persistence) | Architecture delay | Time-boxed spike by Neeskens early (increment 0); fallback Mosquitto + bridge (option B). |
| No MQTT broker in current infra | Blocks end-to-end testing | Neeskens adds/enables broker + firewall rule + TLS cert before increment 1 tests. |
| Enrollment credential shared across fleet | Compromised device can enroll fake devices | Rotatable enrollment credential; per-device token; broker ACL; phase 2 per-device broker credentials/mTLS. |
| Device clock/timestamps unreliable | Wrong ordering/counting | Server receive time authoritative; sent_at informational. |
| Rollup/retention mismatch breaks year dashboard | Missing history | Recompute overlapping windows; rollups retained 2 years; explicit test that sums match for a seed dataset. |
| Grafana year query slow on raw data | Poor dashboards | Query rollups only; validate with seeded data; indexes/PK on bucket. |
| Command duplication on crash | Double actuation | Device dedupes by `command_id`; no silent server retries; explicit retry only. |
| Payload abuse / oversized YAML | DoS/memory | Size caps, safe loader, rate limits, broker limits, queue prefetch. |
| Frontend served from the wrong base path behind Kong (assets 404, deep links break) | Broken UI in production though local works | Configurable Vite `base` + router `basename`, smoke test through `https://magicbox.local/device-manager/`, static/fallback tests in CI. |
| Frontend/backend contract drift (fields, command params, status values) | Wrong data or failed commands in UI | Server-side validation always authoritative; typed API client + contract tests against FastAPI schema. |
| Node/Vite build slows CI or unpinned dependencies | Unreproducible builds | Pinned Node/npm and lockfile, multi-stage build (Node not in runtime image), CI cache. |
| Scope creep (OTA, custom downlink channels, SSR, native apps) | MVP slips | Explicit non-goals; defer to post-MVP backlog. |
| Pico W availability / network assumption | Hardware test gap | Confirm hardware (Q2); fake-device covers software path; hardware smoke test by device builder. |

---

## 18. Delivery plan (smallest valuable increments)

### Increment 0 — Decisions and spike (time-boxed)
- Neeskens validates RabbitMQ MQTT plugin (topic routing, QoS 1, TLS, ACL,
  persistence, queue binding) and confirms firewall/port impact; decides A vs B
  (ADR-0001).
- Freeze RobotFile v1 schema and messaging contract (this document, sections 7
  and 9) with Rep and device firmware owner.
- Confirm open questions that block design (Q2, Q4, Q9).
- **Exit:** broker reachable by a throwaway MQTT client; messages visible in
  `dm.ingest`; decision recorded.

### Increment 1 — Registry, enrollment, state (MVP-1)
- Descriptor parser/validator + tests.
- Enrollment (`dm/v1/enroll`), lazy create, token issue, `enroll_ack`.
- Re-registration + immutable descriptor versions.
- Heartbeat, online/offline state and sweep.
- Queue consumer + dedupe + retries + DLQ.
- API: `/health`, list/get devices, device messages.
- Fake-device: enroll + run + heartbeat + channel data (normal scenario).
- **Exit criteria:** fake-device enrolls and appears in API; invalid descriptor
  rejected; duplicate message processed once; offline transition observed;
  integration test green.

### Increment 2 — Channels and commands (MVP-2)
- Channel payload validation against descriptor + persistence.
- Command API, validation, queue, downlink publisher, ack/result/timeout.
- Fake-device command handling + failure/timeout scenarios.
- **Exit criteria:** command completes end to end through fake-device; timeout
  works; offline device command returns 409; duplicate command executes once.

### Increment 3 — Responsive web frontend (MVP-3)
- React + TypeScript + Vite app in `frontend/`; strict TS, router, typed API
  client, Vite base path configured for the Kong route.
- Multi-stage Docker build compiles the frontend and copies `frontend/dist` into
  the FastAPI image; FastAPI serves static assets with SPA fallback without
  shadowing `/api`, `/health`, `/docs`, `/openapi.json`.
- UI: device list/filters, device detail (state, descriptor, recent messages),
  command form validated against the descriptor, command status view; loading,
  empty and error states; responsive mobile/tablet/desktop layout.
- Frontend lint, type-check, component tests and a smoke test through
  `https://magicbox.local/device-manager/`.
- **Exit criteria:** UI usable on mobile and desktop through Kong; device data
  and command status match the API; deep-link refresh works; CI builds the
  frontend and the service image; no secrets in the bundle.

### Increment 4 — Dashboards (MVP-4)
- Rollup job for messages and fleet samples; retention/pruning job.
- Grafana datasource (PostgreSQL) + provisioned dashboards in
  `dashboards/` (overview, messages, commands).
- **Exit criteria:** seeded dataset shows correct day/month/year counts, online
  count and trends; dashboards provisioned by deploy.

### Increment 5 — Hardening (MVP-5, Should/Could)
- TLS + broker ACL verification with a real device or TLS test client.
- Device disable/enable; token rotation/re-enrollment recovery flow.
- Rate limits, oversized/burst tests, DLQ inspection/requeue.
- Optional `/metrics` + Grafana alerts; performance test at target fleet size.
- **Exit criteria:** security checklist signed off by security owner; soak test
  results documented.

**Definition of Done (all increments):** code reviewed, tests (unit +
fake-device integration + frontend build/component tests) passing in CI,
descriptor/messaging contract updated, docs updated, no secrets, deployed via
the standard pipeline with a health check, acceptance criteria of the increment
demonstrated.

---

## 19. Open questions and decisions needed

**Resolved since v0.1:** Q5 — a web UI is required in v1: a responsive React +
TypeScript + Vite app in `frontend/`, built into the service image and served by
FastAPI (sections 8.6 and 12.1).

**Resolved since v0.2 (M1):** Q1 — the MQTT broker is the RabbitMQ MQTT plugin
(RabbitMQ 4.3.7), TLS-only on `magicbox.local:8883`; see ADR-0005 and
`.docs/analysis/mqtt-spike.md`. Mosquitto remains a documented fallback only.

| ID | Question | Why it matters | Proposed default | Owner |
|----|----------|----------------|------------------|-------|
| Q2 | Pico model: Pico W / network module? Which MQTT client library on devices? | Classic Pico has no network; affects payload size and TLS feasibility on device. | Assume Pico W, MQTT 3.1.1, small JSON. | Cruyff / firmware owner |
| Q3 | Expected fleet size and message rates (devices, msgs/s, burst)? | Confirms/revises NFR performance targets and retention. | Design for 50 devices / 10 msg/s avg, 100 msg/s burst. | Product owner |
| Q4 | How is the enrollment credential provisioned and rotated per device/batch? | Security of lazy enrollment; anti-cloning. | Fleet enrollment secret in vault + per-device token; phase 2 per-device broker credentials/mTLS. | Neeskens + Cruyff |
| Q6 | Retention values (raw 30 d, rollups 2 y, commands 180 d)? | Storage sizing and year dashboard. | As proposed in section 11. | Product owner + Neeskens |
| Q7 | Dashboard timezone: UTC or local (e.g. Europe/Rome)? | Day/month/year boundaries affect counts. | UTC stored; dashboard configurable, default UTC. | Product owner |
| Q8 | Is firmware OTA in scope now or later? | If now, adds a large downlink workflow. | Out of scope v1. | Product owner |
| Q9 | Per-device broker authentication (dynamic users vs app-layer token) in which increment? | Affects topic isolation and implementation. | App-layer validation + broker ACL in MVP; per-device broker credentials in increment 5. | Neeskens + Rep |
| Q10 | Multi-site / multi-tenant needed? | Data model and ACL scope. | Single fleet in v1. | Product owner |

---

## 20. Proposed ADRs

Project ADRs live in the project repo `.docs/adr/` (infra ADRs still go to the
MagicBox repo `.docs/adr/` and are owned by Neeskens).

| ADR | Decision | Alternatives | Main trade-off |
|-----|----------|--------------|----------------|
| ADR-P1 | RabbitMQ MQTT plugin as MQTT entry point (accepted as ADR-0005 after the spike passed) | Mosquitto; broker only | One broker to operate vs MQTT 3.1.1-only and plugin dependency. |
| ADR-P2 | Modular monolith: FastAPI API + worker, one image, PostgreSQL + RabbitMQ | Microservices; single process | Simplicity and easy transactions vs coarser scaling; modules keep split option open. |
| ADR-P3 | RobotFile v1 + lazy enrollment over MQTT with server-assigned `device_id` | Manual pre-registration; REST registration | No manual setup vs need a sound enrollment credential and recovery flow. |
| ADR-P4 | Grafana reads PostgreSQL rollups in v1 | Prometheus + exporters; Loki-derived metrics | No new stack and simple queries vs less flexible metric modelling; `/metrics` deferred. |
| ADR-P5 | At-least-once messaging + idempotent handlers and device dedupe | Exactly-once (not achievable simply) | Robustness with small dedupe bookkeeping vs no exactly-once guarantee. |
| ADR-P6 | Responsive React + TypeScript + Vite frontend in `frontend/`, built into the service image and served by FastAPI (StaticFiles + SPA fallback) | API + Grafana only; separate Node web server; Next.js SSR | One origin and one deployable vs adding Node/Vite build tooling and base-path handling behind Kong. |

---

## 21. What this document delivers next

1. Review by Rep (feasibility, module/data model, API), Neeskens (broker/queue,
   Grafana datasource, deploy, firewall), Cruyff (hardware/security).
2. Neeskens runs the increment-0 MQTT spike; Rep validates the RobotFile schema
   and messaging contract with a skeleton parser.
3. Answers to Q2–Q4 unblock the remaining M1 hardware/credential items; Q6–Q8
   can be answered before increment 4. Q1 is resolved: RabbitMQ MQTT plugin
   (ADR-0005). Q5 is resolved: responsive React + TypeScript + Vite frontend in
   `frontend/`, served by FastAPI (increment 3).

No production code or infrastructure has been changed by this analysis.
