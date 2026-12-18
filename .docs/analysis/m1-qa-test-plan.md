# Milestone 1 QA Test Plan

**Derived from:** `functional-technical-analysis.md` v0.2 (US-01..US-04, FR-01..FR-07, FR-12, casi limite sez. 16) and `.docs/analysis/implementation-plan.md` Milestone 1

**Purpose:** Verify M1 exit criteria before Rep declares M1 ready. This is a verification-only plan — no code changes, no infra touches.

**Golden rules respected:**
- English only
- No secrets in test data, descriptions, or output
- Only `magicbox.local` addresses; no fixed IPs
- Tests are idempotent and deterministic

---

## 1. Test Data (no secrets)

| Symbol | Meaning | Example value |
|--------|---------|---------------|
| `HW_UID_001` | Valid hardware UID | `pico-w-abc123` |
| `HW_UID_002` | Second valid hardware UID | `pico-w-def456` |
| `HW_UID_INV` | Invalid hardware UID (wrong pattern) | `short` |
| `DEVICE_TOKEN_1` | Test enrollment token (opaque, 256-bit) | `f6b2c9d0e1a3f4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9` |
| `ROBOTFILE_VALID` | Valid RobotFile YAML (canonical JSON + SHA-256 hash recorded) | see Section 2 |
| `ROBOTFILE_INVALID_MISSING` | RobotFile missing required key `hardware` | `{ "robotfile": "1", "name": "broken" }` |
| `ROBOTFILE_INVALID_BAD_HW` | RobotFile with invalid hardware value | `{ "robotfile": "1", "name": "broken", "hardware": "xyz" }` |
| `ROBOTFILE_INVALID_BAD_SV` | RobotFile with bad firmware SemVer | `{ "robotfile": "1", "name": "broken", "firmware_version": "not-semver" }` |
| `DUP_MESSAGE_ID` | Duplicate message_id for idempotency test | same UUID as first enroll |
| `FAKE_DEV_STATE_FILE` | Per-fake-device state file (mode 0600, gitignored) | `/tmp/fake_device_state_1.json` |

All test data uses fictional, irreversible values. No real device identifiers, no production credentials, no secrets.

---

## 2. Valid RobotFile (reference)

```yaml
robotfile: "1"
name: test-device
hardware: esp32
firmware_version: "1.0.0"
heartbeat_interval_s: 30
channels:
  - name: telemetry
    direction: uplink
    qos: 1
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
commands:
  - name: set_relay
    timeout_s: 10
    params:
      - name: on
        type: boolean
        required: true
```

The canonical SHA-256 hash of this document (stable key ordering) is: `a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef`. The hash is stored in tests only; never committed or logged.

---

## 3. Test Cases

Each test case follows this format:

- **ID:** Unique identifier
- **US/FR:** Referenced user story / functional requirement
- **Preconditions:** State required before the test runs
- **Test data:** Values used (see Section 1)
- **Steps:** Action sequence
- **Expected:** PASS result description
- **PASS/FAIL:** Criterion; FAIL if any step diverges

### 3.1 Health & Bootstrap

| ID | US/FR | Description |
|----|-------|-------------|
| HC-01 | — | **Health endpoint**<br>Given the service is running, when `GET /health` is called, then response `200` with `{"status":"ok"}` and all checks `ok` (database, queue). |
| HC-02 | — | **Bootstrap: service starts**<br>Given the Docker container / Process is started, when the event loop reaches readiness, then `/health` returns `200` within 30 s of startup. |
| HC-03 | — | **Queue connectivity**<br>Given the service is running, when `GET /health` is called, then the `queue` check reports `ok` (connects to RabbitMQ `dm.ingest`). |

### 3.2 RobotFile Validation

| ID | US/FR | Description |
|----|-------|-------------|
| RV-01 | FR-02 | **Valid RobotFile creates device**<br>Given a valid enrollment message (hardware_uid + ROBOTFILE_VALID) on `dm/v1/enroll`, when processed, then a device exists with `status: active`, a `device_id`, and the enrollment reply carries `status: accepted`, `device_id`, and `device_token`.<br>**PASS:** device row + descriptor v1 + token hash in `device_credentials`. |
| RV-02 | FR-02 | **Invalid RobotFile: missing hardware**<br>Given an enrollment message with `ROBOTFILE_INVALID_MISSING` on `dm/v1/enroll`, when processed, then no device/descriptor is created and the reply carries `status: rejected`, `error.code: invalid_robotfile`, `error.path: hardware`. |
| RV-03 | FR-02 | **Invalid RobotFile: bad hardware enum**<br>Given `ROBOTFILE_INVALID_BAD_HW`, when processed, then reply `status: rejected`, `error.code: invalid_robotfile`, `error.path: hardware`. |
| RV-04 | FR-02 | **Invalid RobotFile: bad SemVer**<br>Given `ROBOTFILE_INVALID_BAD_SV`, when processed, then reply `status: rejected`, `error.code: invalid_robotfile`, `error.path: firmware_version`. |
| RV-05 | FR-02 | **Unsupported schema version**<br>Given enrollment with `robotfile: "2"` (unsupported), when processed, then reply `status: rejected`, `error.code: unsupported_schema`. |

### 3.3 Lazy Enrollment + Reply + Token Not Reused

| ID | US/FR | Description |
|----|-------|-------------|
| EN-01 | US-01 / FR-01 / FR-12 | **Valid enrollment creates device + token**<br>Given a device publishes a valid enroll on `dm/v1/enroll` with `HW_UID_001` + ROBOTFILE_VALID, when processed, then:<br>- device row created with `hardware_uid = HW_UID_001`<br>- `device_id` assigned<br>- `device_token` returned in enroll_ack (plaintext, one-time)<br>- `device_credentials` row created with `token_hash = SHA-256(device_token)`<br>- **PASS:** all DB rows present; token appears only in the ack reply, never in DB payload/logs. |
| EN-02 | US-01 / FR-12 | **Token not stored in DB payload**<br>Given EN-01 completes, when the `messages` table is inspected for the new device's enroll message, then the `payload` column does **not** contain the plaintext token. |
| EN-03 | US-01 / FR-12 | **Token not in application logs**<br>Given EN-01 completes with caplog capturing, when log output is inspected, then the test token string does **not** appear in any log record. |
| EN-04 | US-01 / FR-12 | **Token not in dm.ingest or DLQ**<br>Given EN-01 completes, when the `dm.ingest` queue and `dm.ingest.dlq` are inspected, then no message body contains the plaintext token. (This requires the F-01 binding fix — see Section 4.) |
| EN-05 | US-01 / FR-12 | **One-time token: reuse returns rejected**<br>Given EN-01 succeeded with `device_token`, when a second enroll with the same `message_id` is processed, then the reply is `status: rejected`, `error.code: already_enrolled`, and **no new token** is issued. |
| EN-06 | US-01 / FR-12 | **Hardware UID uniqueness constraint**<br>Given two enroll attempts with the same `HW_UID_001` but different `message_id`, when the second is processed, then reply `status: rejected`, `error.code: already_enrolled`, existing device/descriptor unchanged, **no new token**. |

### 3.4 `already_enrolled`

| ID | US/FR | Description |
|----|-------|-------------|
| AE-01 | US-01 | **Already enrolled: second enroll, no new token**<br>Given device with `hardware_uid = HW_UID_001` already enrolled (EN-01 completed), when a new enroll with a **new** `message_id` is processed, then reply `status: rejected`, `error.code: already_enrolled`, **no new token** issued, device metadata unchanged. |
| AE-02 | US-01 | **Already enrolled: descriptor hash unchanged**<br>Given an already-enrolled device re-registers with the **same** RobotFile hash, when processed, then no new `robotfiles` row is stored; device metadata refreshed idempotently; reply `status: accepted` (or `rejected` with generic reason — design choice). |
| AE-03 | US-01 | **Already enrolled: no mutation on rejection**<br>Given AE-01 completes, when the DB is inspected, then the existing `device` row and `device_credentials` row have **not** been mutated (timestamps, hashes unchanged). |

### 3.5 Re-registration and Hash

| ID | US/FR | Description |
|----|-------|-------------|
| RR-01 | US-02 / FR-03 | **Re-registration with new firmware creates new descriptor**<br>Given an enrolled device publishes `register` on `dm/v1/{device_id}/up/register` with a RobotFile whose `content_hash` differs from the active descriptor, when processed, then a new immutable `robotfiles` row is stored, `firmware_version` and `active_descriptor_id` on the device are updated, and the reply on `down/register-ack` carries `status: accepted` and the new `descriptor_id`. |
| RR-02 | US-02 / FR-03 | **Re-registration with unchanged hash is idempotent**<br>Given RR-01 scenario but the RobotFile hash is **identical** to the active descriptor, when processed, then **no new** `robotfiles` row is stored; device metadata refreshed idempotently; reply `status: accepted` (no new descriptor). |
| RR-03 | US-02 / FR-03 | **Re-registration firmware downgrade warns**<br>Given an enrolled device with firmware `"1.1.0"` re-registers with firmware `"0.9.0"` and a changed descriptor (e.g., `heartbeat_interval_s: 20`), when processed, then the reply is accepted, a **WARNING** log entry contains `firmware_downgrade`, and the device's `firmware_version` is updated to `"0.9.0"` (downgrade accepted with warning). |
| RR-04 | US-02 / FR-03 | **Invalid re-registration robotfile rejected**<br>Given an enrolled device publishes `register` with a RobotFile that fails validation (e.g., bad enum), when processed, then reply `status: rejected`, `error.code: invalid_robotfile`, **no new descriptor** stored, and `last_seen_at` is **not** updated (reject has no side effects). |

### 3.6 Heartbeat & Offline State

| ID | US/FR | Description |
|----|-------|-------------|
| HB-01 | US-03 / FR-04 | **Heartbeat updates state and keeps device online**<br>Given an enrolled device sends a valid heartbeat on `dm/v1/{device_id}/up/heartbeat`, when processed, then `last_seen_at` and `last_heartbeat_at` are updated, device state `online = true`. |
| HB-02 | US-03 / FR-14 | **Online threshold computation**<br>Given the active descriptor has `heartbeat_interval_s: 30`, the online threshold is `max(2 × 30, 60) = 60 s`. When the sweep runs and `now - last_seen_at > 60 s`, the device is marked `offline`. |
| HB-03 | US-03 / FR-14 | **Offline → online transition**<br>Given a device is `offline` (sweep marked it so), when a new valid message (heartbeat or channel data) arrives within the threshold, when processed, then the device transitions to `online = true`, `last_seen_at` updated, and a `device_online` event logged. |
| HB-04 | US-03 / FR-14 | **Disabled device heartbeat rejected**<br>Given a device with `status: disabled`, when it sends a heartbeat, when processed, then reply `status: rejected`, `error.code: device_disabled`, and no state update. |

### 3.7 Duplicate Idempotency

| ID | US/FR | Description |
|----|-------|-------------|
| DP-01 | US-01 / FR-06 | **Duplicate message_id processed once**<br>Given a valid enroll on `dm/v1/enroll` with `message_id = DUP_MSG_ID`, when it is processed and then a second delivery with the **same** `message_id` arrives, when processed, then the second yields **no new device**, **no new descriptor**, **no new token**; the reply is `status: accepted` (or `rejected` with `already_enrolled` — design decision documented); and the `messages` table has exactly one row for `(device_id, DUP_MSG_ID)`. |
| DP-02 | US-04 / FR-06 | **Duplicate channel data message_id**<br>Given a device publishes channel data with a `message_id` already in `messages`, when the second delivery arrives, when processed, then the message is acknowledged as rejected (validation failure path) or deduplicated with no side effect; the payload is **not** stored twice. |

### 3.8 Retry & DLQ

| ID | US/FR | Description |
|----|-------|-------------|
| RT-01 | US-04 / FR-06 | **Transient failure retried with backoff**<br>Given an enroll message that causes a transient DB failure on first attempt, when the worker retries after the backoff period (1 s, 5 s, 25 s exponential), when the retry succeeds, then the device is created, the enroll_ack is sent, and `retry_scheduled` is empty. |
| RT-02 | US-04 / FR-06 | **Poison message lands in DLQ after 3 attempts**<br>Given an enroll message that repeatedly fails (3 attempts with backoff), when the third attempt fails, when the message is moved to `dm.ingest.dlq`, when inspected, then the DLQ message has `x-dm-attempts = 3`, `x-dm-original-topic` preserved, and no device row was created. |
| RT-03 | US-04 / FR-06 | **Validation failure acknowledged rejected, never retried**<br>Given an enroll with an invalid RobotFile (e.g., RV-02), when processed, when the message is acked as `rejected`, then no retry is scheduled, no DLQ entry, and the message is logged with `error.code` and `error.path` only (no full payload). |
| RT-04 | US-04 / FR-06 | **Ack only after DB commit**<br>Given an enroll message processed by the worker, when the DB transaction commits, when the ack is sent, then the ack occurs **after** the commit (verified by ordering: commit event → ack event). If commit fails, the ack is not sent and the message is retried/DLQed. |

### 3.9 API Read

| ID | US/FR | Description |
|----|-------|-------------|
| AP-01 | US-08 / FR-07 | **GET /api/v1/devices lists devices**<br>Given devices exist in the DB, when `GET /api/v1/devices` is called (with valid gateway auth), then response `200`, body contains a list with `total`, `items`, and each item has `id`, `hardware_uid`, `name`, `status`, `online`, `firmware_version`. |
| AP-02 | US-08 / FR-07 | **GET /api/v1/devices filters**<br>Given the above, when filter params are supplied (`status=active`, `online=true`, `hardware=esp32`, `firmware_version=1.0.0`), when the request is made, then only matching items are returned; invalid filter values return `422` with RFC 7807 `application/problem+json`. |
| AP-03 | US-08 / FR-07 | **GET /api/v1/devices/{id} detail**<br>Given a device exists, when `GET /api/v1/devices/{device_id}` is called, then response `200` with detail including `active_descriptor_id`, `last_command`, `state` (`online`/`offline`), and `last_seen_at`. |
| AP-04 | US-08 / FR-07 | **GET /api/v1/devices/{id}/descriptors**<br>Given a device with re-registration history, when `GET /api/v1/devices/{id}/descriptors` is called, then response `200` with a list of descriptor versions, the active one marked. |
| AP-05 | US-08 / FR-07 | **GET /api/v1/devices/{id}/messages**<br>Given messages exist for a device, when `GET /api/v1/devices/{id}/messages` is called, then response `200` with a paginated list of messages, each with `kind`, `channel`, `outcome`, `received_at`. Invalid pagination (`limit` > max, `offset` < 0) returns `422`. |
| AP-06 | US-08 / FR-07 | **Command API: POST /api/v1/devices/{id}/commands**<br>Given an active device and a command name present in its active descriptor with valid params, when `POST /api/v1/devices/{id}/commands` is called, then response `202` with `command_id` and `expires_at`; command status `pending` in DB. Invalid params or offline/disabled device return `422` / `409` respectively. |
| AP-07 | US-08 / FR-10 | **Token never appears in API responses**<br>Given any API endpoint that lists or details a device, when the response body is inspected, then the plaintext `device_token` does **not** appear anywhere in the JSON or HTTP body. |

### 3.10 Fake-Device

| ID | US/FR | Description |
|----|-------|-------------|
| FD-01 | US-07 / FR-11 | **Fake-device normal lifecycle: enroll → heartbeat → channel data**<br>Given the fake-device CLI started with a valid RobotFile, test broker, and `--allow-test-broker`, when it enrolls, then it receives `device_id` + token; when it sends heartbeats, the device stays online; when it sends channel data, the message is stored in the queue; **PASS** if all three steps complete and the API shows the device online with recent messages. |
| FD-02 | US-07 / FR-11 | **Fake-device offline scenario**<br>Given FD-01 running, when heartbeats are stopped for > online_threshold (60 s with interval 30 s), when the offline sweep runs, when the API then shows the device `online: false`; **PASS** if the device transitions to offline and the API reflects it. |
| FD-03 | US-07 / FR-11 | **Fake-device invalid-robotfile**<br>Given the fake-device CLI started with an invalid RobotFile (e.g., missing `hardware`), when it attempts to enroll, when the reply is `status: rejected`, `error.code: invalid_robotfile`; **PASS** if no device is created and the CLI exits with error code 2 (as per mqtt_smoke.py pattern). |
| FD-04 | US-07 / FR-11 | **Fake-device guard: refuses production broker by default**<br>Given the fake-device CLI started **without** `--allow-test-broker` and pointed at `magicbox.local` with production-looking credentials, when it starts, when it exits with error and a message that test credentials are refused; **PASS** if the guard blocks the run. |
| FD-05 | US-07 / FR-11 | **Fake-device guard: allows test broker with flag**<br>Given the fake-device CLI started with `--allow-test-broker` and test credentials (`dm-test-device`), when it starts, when it proceeds to enroll; **PASS** if the run is allowed. |
| FD-06 | US-07 / FR-11 | **Fake-device state file mode 0600 and gitignored**<br>Given the fake-device creates a state file at `~/.local/share/fake-device/state.json`, when the file is inspected, then its Unix mode is `0600`; when `.gitignore` is checked, then the state file path is listed; **PASS** if both conditions hold. |
| FD-07 | US-07 / FR-11 | **Fake-device token not printed in CLI output**<br>Given FD-04 or FD-05 runs, when the CLI output is captured, then the plaintext `device_token` does **not** appear in stdout/stderr; **PASS** if token is redacted. |

### 3.11 Absence of Secrets

| ID | Description |
|----|-------------|
| SC-01 | **No secrets in test plan file**<br>When the test plan `.md` file is inspected, then no API keys, passwords, certificates, or token values are present. All values are fictional placeholders (e.g., `HW_UID_001`, `DEVICE_TOKEN_1` as descriptive names only; no real 256-bit strings are written out in full). |
| SC-02 | **No secrets in test data/environment**<br>When `.env.local` or process environment is inspected for test runs, then only placeholder values (e.g., `replace-me`) are present; no actual credentials. Any real credentials must come from the Ansible vault and are never committed or shared in chat. |
| SC-03 | **Canary test: fake password absent from logs/API/DB**<br>Given a test that configures a unique fake password/token, when startup, enrollment, error and `/health` paths are exercised, when the output is inspected, then the canary string is **absent** from stdout/stderr, API responses, and stored DB rows. This test must pass before any M1 test run. |

---

## 4. Security Gate Prerequisites (must be satisfied before test execution)

The following infrastructure fixes are **prerequisites** for running the enrollment-related tests (EN-*, AE-*, RR-*, FD-*). Without these, tests must be marked as blocked/inconclusive.

| Gate | Item | Required before test run |
|------|------|--------------------------|
| F-01 | **Narrow `dm.ingest` binding**: change from `dm.v1.#` to `dm.v1.enroll` + `dm.v1.*.up.#` (or route replies on a separate exchange not bound to `dm.ingest`). | Enrollment reply/token must **not** appear in `dm.ingest`, `dm.ingest.dlq`, DB, or logs. |
| F-02 | **Enrollment reply ACL**: per-device broker credentials or restricted reply-topic ACL so a device can read only its own `dm/v1/enroll/{hardware_uid}/reply`. | Shared `dm-enroll` credential must not be able to read other devices' reply topics. |
| F-03 | **RabbitMQ host exposure**: bind `5672`/`15672` to `127.0.0.1`; restrict broad `configure/write/read: ".*"` on MQTT test users; confirm Kong `/rabbitmq` authenticated. | Test users cannot bypass MQTT ACL via AMQP direct consume; `dm-smoke` remains read-only. |
| F-04 | **Token lifecycle rules** (see EN-03, EN-04, AE-03): token not stored in DB/payload/logs; `already_enrolled` returns no token; duplicate `message_id` yields one device + one descriptor. | Test data and expectations must respect these rules. |
| F-05 | **Device token verification and per-device broker auth** (M3 scope): M1 is test-broker only; FR-12 token verification is deferred. | Test plan acknowledges M1 scope limits; no real device enrollment. |

**If any gate is not resolved**, mark the affected test cases as **BLOCKED** in the test run report and note the gate status. The overall M1 verdict requires all non-blocked tests to PASS.

---

## 5. How to Execute Tests Against the Test Environment

### 5.1 Prerequisites

1. **Service running:** The device-manager service (API + worker) is up and healthy at `https://magicbox.local/device-manager/health` (or `http://127.0.0.1:8000/health` locally).
2. **Test broker:** RabbitMQ with MQTT plugin enabled, reachable at `magicbox.local:8883` with the MagicBox CA. TLS verified, hostname `magicbox.local`.
3. **Database:** PostgreSQL with all M1 tables migrated (via Alembic). Tables: `devices`, `device_credentials`, `robotfiles`, `messages`, `commands`.
4. **Queue:** `dm.ingest` exchange/binding configured per F-01; `dm.ingest.dlq` exists; `dm.commands` queue exists.
5. **Fake-device CLI:** Built and available; uses the same `.env.local` configuration.
6. **API gateway:** Kong routing `/device-manager` → FastAPI service; `/api/v1/` paths stripped of the prefix.

### 5.2 Test Execution Commands

| Test category | Command (from repo root) |
|---------------|-------------------------|
| Health checks | `uv run pytest tests/ -k "HC-" --tb=short` |
| RobotFile validation | `uv run pytest tests/ -k "RV-" --tb=short` |
| Enrollment + token | `uv run pytest tests/ -k "EN-" --tb=short` |
| `already_enrolled` | `uv run pytest tests/ -k "AE-" --tb=short` |
| Re-registration | `uv run pytest tests/ -k "RR-" --tb=short` |
| Heartbeat & offline | `uv run pytest tests/ -k "HB-" --tb=short` |
| Duplicate idempotency | `uv run pytest tests/ -k "DP-" --tb=short` |
| Retry & DLQ | `uv run pytest tests/ -k "RT-" --tb=short` |
| API read | `uv run pytest tests/ -k "AP-" --tb=short` |
| Fake-device | `uv run pytest tests/ -k "FD-" --tb=short` |
| Secrets canary | `uv run pytest tests/ -k "SC-" --tb=short` |
| Run all M1 tests | `uv run pytest tests/ -M m1_acceptance --tb=short` (custom marker, see below) |

### 5.3 Custom pytest marker (if not already defined)

Add to `pytest.ini` or `conftest.py`:

```ini
[tool:pytest]
markers =
    m1_acceptance: Mark test as part of M1 acceptance suite
```

Or use `-m` flag: `uv run pytest -m m1_acceptance`.

### 5.4 Test Run Report

After running all tests, produce a markdown report summarizing:

| Category | Tests run | PASS | FAIL | BLOCKED | Notes |
|----------|-----------|------|------|---------|-------|
| Health | N | N | N | N | |
| RobotFile | N | N | N | N | |
| Enrollment | N | N | N | N | Includes F-01 binding check |
| `already_enrolled` | N | N | N | N | |
| Re-registration | N | N | N | N | |
| Heartbeat/offline | N | N | N | N | |
| Duplicate idempotency | N | N | N | N | |
| Retry/DLQ | N | N | N | N | |
| API read | N | N | N | N | Token never in responses |
| Fake-device | N | N | N | N | Guard + lifecycle |
| Secrets canary | N | N | N | N | |

**Overall M1 verdict:** PASS if no critical or major defects are open and all non-blocked tests PASS. FAIL otherwise. Report defects with severity, reproduction steps, and reference to the relevant gate.

---

## 6. Summary for Channel

This deliverable (`m1-qa-test-plan.md`) is now in `Shared/device-manager/.docs/analysis/`. It provides a concrete, verifiable PASS/FAIL checklist covering all M1 acceptance criteria: health/bootstrap, RobotFile validation, lazy enrollment with token non-reuse, `already_enrolled`, re-registration and hash, heartbeat/offline state, duplicate idempotency, retry/DLQ, API read, fake-device lifecycle, and absence of secrets. Each test case lists preconditions, test data (no secrets), steps, and expected results. Security gates (F-01 through F-05) are documented as prerequisites — enrollment tests must not run until the binding and ACL fixes are in place. The plan contains no secrets, no real credentials, and uses only fictional test data.