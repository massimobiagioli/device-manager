# Device Manager — MQTT Topics Report (Platform ↔ Devices)

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | MQTT topics used between the platform and devices |
| Version | 1.0 |
| Date | 2026-12-18 |
| Author | Krol (Software Analyst) |
| Verified against | `origin/main` at `a46252a` (application code, fake-device, tests, docs) |
| Scope | Test-broker / test-lab; production and real devices are NO-GO until Gate P closure |

## 1. Summary

All platform-level device traffic uses the MQTT topic namespace **`dm/v1/`** on the
MagicBox RabbitMQ MQTT plugin:

- **Endpoint:** `magicbox.local:8883`, MQTT over TLS with the MagicBox CA;
  MQTT 3.1.1; plaintext port `1883` is not exposed.
- **Total topics:** **9** — **6 device → platform** and **3 platform → device**.
- **Payloads:** UTF-8 JSON, published with `retain=False` (no retained messages).
- **Server MQTT client id:** `device-manager-server`.
- **Device token:** required on enrolled uplinks when `REQUIRE_DEVICE_TOKEN=true`
  (default); sent as `device_token` in the envelope, returned in plaintext only
  once in the enrollment reply, stored hashed.
- **QoS:** all replies and downlinks are published at QoS 1; device uplinks use
  the QoS shown in the table below.

## 2. Topic catalogue

Placeholders:

- `{device_id}`: UUID assigned by the platform at enrollment.
- `{hardware_uid}`: device hardware identifier, `^[A-Za-z0-9_-]{8,64}$`.
- `{channel}`: channel name declared in the active RobotFile,
  `^[a-z][a-z0-9_]{1,31}$`.

| MQTT topic | Direction | Envelope `type` | QoS | Purpose |
|------------|-----------|-----------------|-----|---------|
| `dm/v1/enroll` | device → platform | `enroll` | 1 | First-contact enrollment with `hardware_uid` and RobotFile. No `device_id` or `device_token`. |
| `dm/v1/enroll/{hardware_uid}/reply` | platform → device | `enroll_ack` | 1 | Enrollment result: `accepted` with `device_id`, one-time `device_token`, `heartbeat_interval_s`; or `rejected` with `error`. |
| `dm/v1/{device_id}/up/register` | device → platform | `register` | 1 | Re-registration / descriptor update with a RobotFile. |
| `dm/v1/{device_id}/down/register-ack` | platform → device | `register_ack` | 1 | Registration result: `accepted` with `descriptor_id`, or `rejected` with `error`. |
| `dm/v1/{device_id}/up/heartbeat` | device → platform | `heartbeat` | 0 | Liveness signal and last-contact update. |
| `dm/v1/{device_id}/up/channel/{channel}` | device → platform | `channel_data` | 0 or 1 (from RobotFile channel `qos`) | Data on an uplink channel declared in the active RobotFile. |
| `dm/v1/{device_id}/up/command-ack` | device → platform | `command_ack` | 1 | Command accepted or rejected by the device. |
| `dm/v1/{device_id}/up/command-result` | device → platform | `command_result` | 1 | Command execution outcome (`succeeded` or `failed`). |
| `dm/v1/{device_id}/down/command` | platform → device | command document (no `type` field) | 1 | Command to execute, including `command_id`, name, params, issue and expiry timestamps. |

No other MQTT topic is accepted by the platform for device traffic. Unknown
topics, malformed topics, wildcards in a published topic, a mismatch between
topic and envelope type/device/channel, and payloads outside the namespace are
rejected without reaching the database.

## 3. Flow details

### 3.1 Enrollment

1. Device subscribes to `dm/v1/enroll/{hardware_uid}/reply` at QoS 1.
2. Device publishes `dm/v1/enroll` at QoS 1 with `payload.hardware_uid`, an
   optional `payload.name`, and the RobotFile v1 in `payload.robotfile`.
3. Platform replies on the device's reply topic:
   - `accepted`: `spec_version`, `message_id`, `type: enroll_ack`,
     `status: accepted`, `device_id`, `device_token`, `heartbeat_interval_s`;
   - `rejected`: `spec_version`, `message_id`, `type: enroll_ack`,
     `status: rejected`, `error: {code, message, path}`.
4. A duplicate enrollment for an already-enrolled `hardware_uid` returns
   `rejected` with `already_enrolled` and does not issue a second token.
5. After acceptance the device subscribes to
   `dm/v1/{device_id}/down/command` at QoS 1.

### 3.2 Re-registration / descriptor update

Device publishes `dm/v1/{device_id}/up/register` at QoS 1 with optional
`payload.name` and `payload.robotfile`. Platform replies on
`dm/v1/{device_id}/down/register-ack` with `accepted` + `descriptor_id` or
`rejected` + `error`. A new immutable descriptor is stored only when the
RobotFile hash changes.

### 3.3 Heartbeat and channel data

- Device publishes `dm/v1/{device_id}/up/heartbeat` at QoS 0 with optional
  `payload.uptime_s` (non-negative integer) and `payload.firmware_version`
  (1–64 chars).
- Device publishes `dm/v1/{device_id}/up/channel/{channel}` using the `qos`
  declared for that channel (0 or 1). The payload must match the fields of the
  active RobotFile channel (required fields, types, ranges, enum values and
  strict rejection of extra fields). Undeclared channels are rejected.

### 3.4 Commands

1. Operator/API creates a command; API validates it against the active
   descriptor and enqueues a command id on the internal AMQP queue
   `dm.commands` (not an MQTT topic).
2. Worker publishes the command document on
   `dm/v1/{device_id}/down/command` at QoS 1.
3. Device executes and deduplicates by `command_id`, then publishes:
   - `dm/v1/{device_id}/up/command-ack` at QoS 1 with
     `payload.command_id`, `payload.status` (`accepted` or `rejected`) and
     optional `payload.reason` (max 512 chars);
   - `dm/v1/{device_id}/up/command-result` at QoS 1 with
     `payload.command_id`, `payload.status` (`succeeded` or `failed`),
     optional `payload.result` object and optional `payload.error` string
     (max 512 chars).
4. Late ack/result messages are recorded without overwriting a terminal command
   state. Duplicate command delivery is deduplicated by the device using
   `command_id`.

## 4. Common uplink envelope

All device-originated messages are JSON objects with this shared structure
(strict keys, unknown keys rejected):

```json
{
  "spec_version": "1",
  "message_id": "uuid",
  "type": "heartbeat",
  "device_id": "uuid",
  "sent_at": "2026-12-18T12:00:00Z",
  "device_token": "one-time-token",
  "payload": {}
}
```

Topic-specific rules:

- `device_id`: absent on `dm/v1/enroll`; required on every enrolled-device
  uplink and must equal the UUID in the topic.
- `channel`: only allowed on channel data and must equal `{channel}` in the
  topic.
- `device_token`: forbidden on enrollment; on other uplinks it must be a
  printable string of 8–512 characters matching the stored device token when
  `REQUIRE_DEVICE_TOKEN=true`.
- `spec_version` must be `"1"`; `message_id` is a UUID; `sent_at` is RFC 3339
  with an explicit offset; `payload` is a JSON object.
- Limits: normal messages up to 16 KiB; enrollment and registration up to
  64 KiB; JSON depth up to 16 and 5,000 nodes; the broker's authenticated MQTT
  packet limit is 128 KiB.
- Topic `type` values: `enroll`, `register`, `heartbeat`, `channel_data`,
  `command_ack`, `command_result`.

## 5. Downlink payload examples

`enroll_ack` (accepted):

```json
{
  "spec_version": "1",
  "message_id": "uuid",
  "type": "enroll_ack",
  "status": "accepted",
  "device_id": "uuid",
  "device_token": "shown-once",
  "heartbeat_interval_s": 30
}
```

`register_ack`:

```json
{
  "spec_version": "1",
  "message_id": "uuid",
  "type": "register_ack",
  "status": "accepted",
  "descriptor_id": "uuid"
}
```

`down/command`:

```json
{
  "spec_version": "1",
  "command_id": "uuid",
  "device_id": "uuid",
  "name": "set_relay",
  "params": {"on": true},
  "issued_at": "2026-12-18T12:00:00Z",
  "expires_at": "2026-12-18T12:00:10Z"
}
```

## 6. Broker and queue mapping (not MQTT topics)

The MQTT plugin publishes into the RabbitMQ `amq.topic` exchange and converts
slashes to dots for the AMQP routing key: `dm/v1/...` becomes `dm.v1...`.

```mermaid
flowchart LR
  D[Device] -->|MQTT/TLS 8883 dm/v1/.../up/...| B[RabbitMQ MQTT plugin]
  B -->|amq.topic routing key dm.v1...| Q[dm.ingest queue]
  Q --> G[ingest-gateway]
  G -->|Celery task JSON| C[dm.celery queue]
  C --> W[Celery worker]
  W -->|MQTT publish replies and down/command| B
  B -->|MQTT/TLS 8883 dm/v1/.../down/... or enroll reply| D
  API[API] -->|command id| CMD[dm.commands queue]
  CMD --> G
```

- `dm.ingest` is bound **only** to `dm.v1.enroll` and `dm.v1.*.up.#`; server
  replies and downlink topics never enter it.
- Internal RabbitMQ/AMQP queues — **not MQTT topics**: `dm.ingest`,
  `dm.ingest.retry.1..3` (TTL 1 s / 5 s / 25 s), `dm.ingest.dlq`,
  `dm.commands`, `dm.celery`, plus RabbitMQ's per-subscription queues
  `mqtt-subscription-*`.
- The `ingest-gateway` process consumes both raw queues, publishes Celery
  tasks to `dm.celery` and acknowledges the raw delivery only after the publish
  succeeds; the Celery worker executes the domain handlers.

### Simulator demo topic (not part of the platform contract)

The circuit simulator's `broker_config.h` / console uses the demo topic
`magicbox/devices/serra-intelligente/events` with payload
`led value changed: new value=<0|1>` on `magicbox.local:8883` (TLS). This is a
simulator example/simulated log, not a Device Manager ingest topic and not
consumed by the platform. The platform↔device contract is exclusively the
`dm/v1/` namespace above.

## 7. Security and current test-lab limits

- **TLS:** server-authentication TLS with the MagicBox CA and hostname
  verification; no plaintext listener. mTLS is not configured (server-auth
  only).
- **Test-lab identity model:** shared MQTT users `dm-enroll` and
  `dm-test-device` have broad test topic permissions; server publishes via
  `dm-server`; worker uses AMQP only (`dm-worker`).
- **Broker ACL intent (production, Gate P open):** per-device MQTT user
  `dm-dev-<device_uuid>` with write only
  `^dm\.v1\.<device_uuid>\.up\..*$` and read only
  `^dm\.v1\.<device_uuid>\.down\..*$`; per-hardware-UID enrollment identity
  reading only its own reply topic; shared test users removed/rotated.
- **NO-GO:** real devices, actuators, real telemetry and production remain
  blocked until Gate P and the other production items in
  `.docs/analysis/m1-m3-closure-checklist.md` close.

## 8. Source references

- `app/messaging/envelope.py` — topic parsing, type/topic consistency, envelope
  validation, reply payload builders.
- `app/config.py` — `dm/v1/` bindings, queue names, payload limits.
- `app/registry/service.py` — enrollment and registration reply topic mapping.
- `app/commands/dispatcher.py`, `app/commands/service.py` — `down/command` and
  command payload.
- `app/fake_device/client.py` — device-side publish/subscribe behaviour and QoS.
- `app/messaging/rabbitmq.py`, `app/ingest_gateway.py`, `app/celery_app.py` —
  `amq.topic` bindings and internal queues.
- `.docs/analysis/mqtt-spike.md`, `.docs/analysis/gate-p-closure-plan.md` —
  broker configuration, ACLs and Gate P.
- `frontend/src/simulator/files.ts` — simulator demo topic only.
