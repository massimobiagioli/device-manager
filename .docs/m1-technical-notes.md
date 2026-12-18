# M1 Backend and Fake-Device — Technical Notes

Scope: implementation notes for M1-US-02..M1-US-09. The functional contract is
in `functional-technical-analysis.md` v0.2 (sections 5, 7, 9, 10, 11, 12) and
`.docs/analysis/implementation-plan.md` Milestone 1. M2/M3 features (channels, commands,
frontend, dashboards) are out of scope.

## Runtime and modules

- API: FastAPI app factory in `app/main.py`, served by uvicorn on port 8000.
- Worker: `python -m app.worker`, same image, consumes RabbitMQ `dm.ingest`,
  publishes MQTT replies and runs the offline sweep + worker liveness heartbeat.
- Modules: `descriptor` (schema/hash), `registry` (devices, credentials,
  descriptors), `state` (contact/online/offline), `channels`, `commands`,
  `stats` (M2/M3 skeletons), `api` (read routes), `messaging` (envelope, MQTT
  publisher, RabbitMQ transport, ingest worker), `fake_device`.
- Settings are Pydantic `BaseSettings`; secrets (`DATABASE_URL`, queue/MQTT
  passwords) use `SecretStr` and are not included in `repr`/`model_dump`.
  Missing queue/MQTT credentials fail closed; there is no guest fallback.

## Persistence

Alembic revision `0001_initial` creates: `devices`, `device_credentials`,
`robotfiles`, `device_state`, `messages`, `message_rollup_hourly`,
`fleet_samples_minute`, `fleet_rollup_hourly`, `commands` and
`worker_heartbeats`. Migrations run at API startup by default
(`RUN_MIGRATIONS_ON_STARTUP=true`, idempotent) or via
`uv run alembic upgrade head`.

Key invariants:

- `devices.hardware_uid` unique; `robotfiles` unique `(device_id, content_hash)`
  and `(device_id, version)`; descriptor versions immutable.
- `device_credentials` stores only SHA-256 token hash; plaintext never stored.
- `messages.dedupe_key` unique for all message dedupe, plus
  `(device_id, message_id)` unique; `device_id` is nullable only for rejected
  pre-enrollment messages. Rejected payloads omit the RobotFile body.
- `device_state` holds `online`, `last_seen_at`, `last_heartbeat_at`;
  `devices.last_seen_at` mirrors contact.
- `messages.id` uses `BIGINT` on PostgreSQL and `INTEGER` on SQLite (tests).

## Flows

### Enrollment (`dm/v1/enroll`)

1. Validate the common envelope, topic/type consistency, UUID `message_id`,
   RFC 3339 `sent_at`, strict payload keys and `hardware_uid` pattern.
2. Dedupe by `enroll:{message_id}`. If the message was already processed, reply
   `rejected` with `already_enrolled` (no new token, no side effects) when a
   device exists; re-validate for a previously rejected invalid enrollment.
3. If `hardware_uid` is known, record a rejected audit row (without RobotFile),
   reply `already_enrolled` without `device_id`/token; device and descriptor are
   unchanged.
4. Validate RobotFile v1. On failure, record a rejected message with
   `device_id = null` (payload without RobotFile), reply `rejected` with
   `error.code/message/path`, create no device/descriptor/credential/state.
5. On success, in one transaction create device, descriptor v1, credential
   hash, state row and ok message; commit; then publish the accepted ack with
   the CSPRNG token (returned only in this ack). Concurrent enroll races are
   resolved by unique constraints and become `already_enrolled` without a new
   token.

### Re-registration (`dm/v1/{device_id}/up/register`)

- Unknown device: log rejection, reply `unauthorized`, no database side effects.
- Disabled device: reply `device_disabled`, no state/contact update.
- Invalid RobotFile: record rejected message without RobotFile, no descriptor,
  contact or state change, reply rejected (no side effects on the device).
- Same content hash as active descriptor: no new row; refresh firmware/name/
  contact; reply accepted with active descriptor id.
- Different hash: create next immutable version, update active descriptor id,
  hardware/firmware/name, touch contact, reply accepted with new descriptor id.
- Firmware downgrade is accepted and logged as `firmware_downgrade` warning.

### Heartbeat and online/offline

- Heartbeat updates `last_seen_at`, `last_heartbeat_at`, device `last_seen_at`
  and `online = true` for active devices and logs transition `device_online`.
- `online_threshold = max(2 * heartbeat_interval_s, 60 s)` from the active
  descriptor. Online is computed as active AND last contact age <= threshold.
- Offline sweep sets `online = false` and logs `device_offline`; disabled
  devices are never online. Boundary at exactly threshold stays online.
- Any valid message from a known active device updates last contact; rejected
  payloads never count as valid traffic (messages have `outcome: rejected`).

### Durable queue and retries

Topology declared by infrastructure (Ansible) and only optionally by the worker
transport when `QUEUE_DECLARE_TOPOLOGY=true` (default `false`, least-privilege
worker user):

- durable queue `dm.ingest`, bound to `amq.topic` with `dm.v1.enroll` and
  `dm.v1.*.up.#` (uplink only; replies/downlink excluded);
- durable `dm.ingest.dlq`;
- retry queues `dm.ingest.retry.1..3` with TTL 1000/5000/25000 ms dead-lettering
  back to `dm.ingest`.

Consumer uses manual ack, prefetch 20. Success: DB transaction commits, then
ack. Permanent validation failure (malformed envelope, invalid RobotFile,
unsupported M1 type): log code/path without body, ack rejected, no loop.
Unexpected/transient failure: publish to retry queue with incremented
`x-dm-retry-count` and `x-dm-original-topic`, ack original; after the configured
max attempts (default 3 total attempts) publish to DLQ and ack. `x-dm-last-error`
and DLQ metadata are sanitized and truncated; no payload is logged. Retries
restore the original topic from `x-dm-original-topic` so routing keys changed by
dead-lettering do not break topic validation.

## RobotFile v1 validation

- Input: YAML text/bytes or parsed mapping; byte limit enforced before decoding
  or parsing (default 64 KiB).
- YAML 1.2 core resolution via custom `SafeLoader`: only true/false booleans
  (case variants), strict decimal ints (no `01` leading-zero trick, no hex/
  octal), finite decimal floats, null; no implicit timestamps. Anchors and
  aliases are rejected; custom tags rejected; duplicate keys, non-string keys,
  control characters, node count (>5000) and nesting depth (>20) rejected.
- Schema rules from analysis 7.3: required top-level keys, unknown-key rejection
  at every object level, slug/SemVer enums, heartbeat 5..600, channels 1..16
  unique names/direction uplink/qos 0|1, fields 1..64 unique keys/types/rules,
  commands 0..32 unique names/timeout default 10 (1..300)/params rules.
- Defaults (`field.required=false`, `command.timeout_s=10`) are included in the
  normalized canonical document; SHA-256 is computed over deterministic JSON
  with sorted keys; formatting/comments/key order do not change the hash.
- Errors are `{code, message, path}` with paths like
  `commands[0].timeout_s`; schema version mismatch uses `unsupported_schema`.

## Messaging contract

- Uplink topics accepted: `dm/v1/enroll`,
  `dm/v1/{uuid}/up/register`, `dm/v1/{uuid}/up/heartbeat` (M2 types
  `channel_data`, `command_ack`, `command_result` parse as valid v1 envelopes
  but are acknowledged as unsupported in M1). Reply/downlink topics are
  rejected before payload handling; bodies are never logged.
- Envelope validation: strict keys, `spec_version: "1"`, UUID `message_id`,
  RFC 3339 `sent_at` with offset, topic/type/device_id/channel consistency,
  JSON node/depth limits, byte limits 16 KiB normal / 64 KiB enroll/register.
- MQTT publisher (server replies) requires credentials, uses MQTT 3.1.1 over
  TLS with CA/hostname verification by default (`magicbox.local:8883`), and
  closes/reconnects on publish failure.

## Read API

Endpoints: `/api/v1/devices` (filters status/online/hardware/firmware_version,
pagination), `/api/v1/devices/{id}`, `/api/v1/devices/{id}/descriptors`,
`/api/v1/devices/{id}/messages` (kind/channel/outcome/from/to/pagination).
Filters are strictly validated (UUIDs, enums, channel pattern, RFC 3339 range
order, bounded limit) and return 422 RFC 7807. Responses use explicit Pydantic
schemas; token hashes, credentials and raw YAML are never exposed. Device detail
includes computed `online`, descriptor version, active descriptor parsed
document and `last_command` (null in M1).

## Fake-device

- `app/fake_device` CLI (`python -m app.fake_device`): supports separate
  enrollment credentials (`MQTT_ENROLL_USERNAME`/`MQTT_ENROLL_PASSWORD`) and
  uplink credentials (`FAKE_DEVICE_MQTT_USERNAME`/`FAKE_DEVICE_MQTT_PASSWORD`)
  when the broker ACLs separate `dm-enroll` from device uplink; scenarios `normal`,
  `offline`, `invalid-robotfile`, `re-register`; local state file defaults to
  `~/.local/share/fake-device/state.json` (override `FAKE_DEV_STATE_FILE` or
  `--state-file`), mode `0600`, git-ignored; invalid-robotfile exits 2 on a
  rejected reply; token never printed; replies strip `device_token` from CLI
  output.
- Guard default-denies: requires `--allow-test-broker` and non-production
  target/credentials (localhost, a test marker in host/vhost/username, or the
  documented test users `dm-enroll`/`dm-test-device`); production-looking names
  (`device-manager`, `magicbox`, `dm-prod`, anything with `prod`) are refused.
- TLS is on by default (`magicbox.local:8883`) with CA/hostname verification;
  `--no-tls` is allowed only for localhost. Credentials come from environment
  (`MQTT_ENROLL_USERNAME`/`MQTT_ENROLL_PASSWORD` or `FAKE_DEVICE_MQTT_*`), never
  from committed files; state files are written atomically with mode 0600.

## Tests and evidence

- Unit tests cover descriptor fixture matrix (valid + 30 invalid fixtures),
  YAML 1.2/anchors/limits/control characters, envelope/topic/size rules,
  enrollment/token/idempotency/registration/downgrade/disabled flows, state
  threshold boundaries and sweep logs, worker retry/DLQ/acks-after-commit,
  migrations, API filters/pagination/RFC 7807, fake-device guard/state, and
  security canaries (token never logged/stored plaintext/returned, replies in
  queue rejected, log redaction, sanitized health), and percent-encoded
  database URLs across Alembic migrations.
- Integration tests use an in-memory durable queue + MQTT broker bus with the
  real fake-device client, worker, SQLite DB and FastAPI TestClient:
  enroll → API visible → heartbeat online → offline sweep → online again;
  re-registration versioning/idempotency; duplicate enrollment; invalid
  RobotFile rejection with no device.
- 117 tests pass; `ruff check .` and `ruff format --check .` are clean.
- Live test-broker integration and the deployed API+worker stack (PostgreSQL,
  RabbitMQ/AMQP TLS, MQTT TLS, Kong) have been verified: fake-device enroll and
  heartbeat appear via API, sweep transitions offline/online, invalid RobotFile
  is rejected, and the device token stays absent from API/logs/DB. No secrets
  are in this repository.

## Known M1 limitations / Gate P follow-ups

- M1 is test-broker only: no per-device broker authentication and no application
  token verification on MQTT ingest yet (FR-12 token verification deferred to
  M3 per security review F-05). Real devices must not enroll in M1.
- Enrollment reply loss after DB commit leaves the device in `already_enrolled`
  without a token reissue path (security review F-12); operator reset/rotate is
  an M3 flow. Duplicate delivery with the same `message_id` yields
  `already_enrolled` without a token.
- Broker MQTT packet limit is raised to 131072 bytes for authenticated clients
  (131072 deployed) to fit a full 64 KiB RobotFile plus overhead.
- API and worker run from the same image in the Portainer stack with runtime
  DB/RabbitMQ/MQTT environment and CA mount; managed by Neeskens/Cruyff.
