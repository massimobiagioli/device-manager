# M1 test evidence and story traceability

Local verification (SQLite + in-memory queue/broker): **117 tests passing**, `ruff check .` and `ruff format --check .` clean.

## Live test-broker integration (2026-12-17)

Executed with the deployed test broker (`magicbox.local:8883`, RabbitMQ 4.3.7 MQTT/TLS, narrow bindings) and `.env.app.local`, running the M1 API and worker locally on a temporary SQLite DB (test threshold override 8 s to observe the sweep quickly):

- Fake-device enrolled as `fake-live-001` via `dm-enroll`; enrollment reply received; device created with active descriptor v1.
- Heartbeats via `dm-test-device`, worker consumed them and the API showed the device `online` with `state=online` and recent messages.
- Offline sweep marked it `offline` after the threshold; a second heartbeat brought it back `online` with a new `last_seen_at` and `device_online` log.
- Invalid RobotFile (`--broken-file`) exited 2 with `status=rejected`, `error.code=invalid_robotfile`, `path=hardware`; no extra device created.
- Device token absent from API responses, API/worker logs and stored message rows; `/health` database and queue checks `ok`.
- Broker ACL fix found during this run and applied by Neeskens (infra): MQTT users need vhost permissions on `^mqtt-subscription-.*` for subscribe/bind queue access in addition to `amq.topic`; fake-device transport now waits for MQTT CONNACK before QoS0 heartbeat and uses a distinct client id for the enrollment connection.

## Deployed stack verification (2026-12-17)

- Deployed API and worker (same image, PostgreSQL, RabbitMQ/AMQP TLS, MQTT TLS) are live behind Kong: `https://magicbox.local/device-manager/health` reports `status: ok`, database and queue `ok`, worker `alive: true`; `/api/v1/devices` returns `200`.
- Fake-device against the deployed stack: enrolled `fake-deploy-001`, received the reply, appeared online via the Kong API with active descriptor v1 and enroll+heartbeat messages; `fake-deploy-invalid-001` was rejected with `invalid_robotfile` (path `hardware`, exit 2) and created no device; the plaintext token was absent from API responses.
- Alembic online migrations now use the raw SQLAlchemy URL directly, preserving URL-encoded credentials; covered by a percent-encoded URL migration test.
- Push/CI: remote `main` contains the M1 code, API+worker deploy stack, harness alignment and QA/security docs; Jenkins multibranch build succeeded (lint, 117 tests, image build/push, Portainer deploy, verify) and the deployed image is serving the live endpoints above.

Remaining before M1 can be formally declared complete: Jongbloed final QA execution against the 35 cases and explicit acceptance of Gate P residual risks (real-device/production enrollment remains NO-GO in M1).

| Story | Implementation | Main automated evidence (`tests/`) |
|-------|----------------|-----------------------------------|
| M1-US-02 RobotFile v1 | `app/descriptor/` safe YAML 1.2 parser, strict schema, canonical JSON SHA-256, error paths | `test_descriptor.py` (valid reference, formatting/key-order hash, defaults, matrix of 30 invalid fixtures, size boundaries, YAML 1.2 typing, anchors/aliases, duplicate/unknown keys, control chars, depth) |
| M1-US-03 Lazy enrollment + token | `app/registry/service.py`, `tokens.py`, `app/messaging/mqtt.py` | `test_registry.py::test_enroll_valid_creates_rows_and_stores_token_hashed`, `test_invalid_enroll_creates_no_device_and_is_deduplicated`, `test_already_enrolled_new_message_does_not_issue_new_token`, `test_duplicate_enroll_message_id_is_processed_once`; `test_security.py::test_plaintext_token_only_in_accepted_ack_never_logs_db_or_api`; `test_integration.py::test_duplicate_enrollment_and_invalid_robotfile_e2e` |
| M1-US-04 Re-registration / immutable versions | `app/registry/service.py` `register_device`, `app/persistence/models.py` `robotfiles` | `test_registry.py::test_register_new_version_same_hash_downgrade_and_invalid`; `test_api.py::test_register_changes_active_descriptor_exposed_by_api`; `test_integration.py::test_fake_device_re_registration_versions_and_idempotency` |
| M1-US-05 Heartbeat + online/offline | `app/state/service.py`, `app/registry/service.py` heartbeat path | `test_registry.py::test_heartbeat_updates_contact_and_is_idempotent`, `test_disabled_device_is_rejected_and_never_online`; `test_state.py` threshold boundaries, sweep, online transition and worker heartbeat; `test_integration.py::test_fake_device_enroll_heartbeat_offline_api_e2e` |
| M1-US-06 Durable consumer / retry / DLQ | `app/messaging/envelope.py`, `rabbitmq.py`, `app/messaging/worker.py`, `app/worker.py` | `test_worker.py` duplicate, invalid rejected without retry, malformed ack, transient retry success, DLQ after 3 attempts, ack-after-commit, commit failure retry, unknown types; `test_envelope.py` strict envelope, topic/device consistency, size limits, reply/downlink rejected; `test_migrations.py` idempotent Alembic upgrade |
| M1-US-07 Fake-device | `app/fake_device/` CLI, client, guard, paho transport | `test_fake_device.py` guard default-deny/prod refusal/test users, 0600 state and token redaction, invalid-robotfile sends broken descriptor and exits 2, separate enroll/uplink credentials, plaintext refusal; `test_integration.py` enroll → API → heartbeat → offline → online → re-register |
| M1-US-08 Read API + RFC 7807 | `app/api/devices.py`, `schemas.py`, `errors.py`, `app/health.py` | `test_api.py` health, list/filter/pagination validation, detail with state/last_seen/descriptor/last_command, descriptors, messages filters, problem+json 404/422, OpenAPI; `test_health.py`; `test_security.py::test_health_error_details_are_sanitized` |
| M1-US-09 Security hardening / docs | config redaction, logging, narrow bindings, safe parser, `.dockerignore`, `.env.example`, README and technical notes | `test_security.py` settings/log redaction, token canary in logs/DB/API, reply/downlink rejection, sanitized health; config default `QUEUE_DECLARE_TOPOLOGY=false`; broker binding/ACL and packet limit follow-ups tracked with Neeskens/Cruyff |

## QA plan (`Shared/device-manager/.docs/analysis/m1-qa-test-plan.md`) notes

- Local tests cover the plan's HC, RV, EN, AE, RR, HB, DP, RT, AP-01..05, AP-07, FD and SC behaviors through focused unit/integration tests; test function names are descriptive rather than QA IDs.
- `AP-06` (POST commands) and `dm.commands` are M2/M3 scope and intentionally not implemented in M1.
- Real test-broker smoke checks completed by Neeskens/Cruyff: F-01 binding smoke, TLS/ACL, retry/DLQ and persistence; Rep's live fake-device end-to-end against `magicbox.local:8883` + local API/worker passed as documented above.
- Commit/push/CI/deploy: pushed to `main` by Neeskens; API+worker+PostgreSQL deployed and verified live as documented above. Jenkins build status is owned by Neeskens/Cruyff; live deployment is serving the M1 endpoints.
