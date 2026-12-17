# M2 test evidence and story traceability

Local verification command (SQLite + in-memory broker/queue): **140 tests passing**,
`ruff check .` and `ruff format --check .` clean. Frontend npm checks require
Node/npm tooling (not installed on the Rep host); the Docker frontend stage runs
`npm run lint`, `npm run typecheck`, `npm test`, `npm run build`.

| Story | Implementation | Automated evidence (`tests/`) |
|-------|----------------|-------------------------------|
| M2-US-01 channels | `app/channels/validation.py`, `app/channels/service.py`, worker channel handler | `test_channels.py`: all field types, integer bounds, required/missing/wrong type/range/enum/length/extra/undeclared, disabled device, duplicate message_id, oversized payload, rejected rows not updating contact |
| M2-US-02 fake-device channels | `app/fake_device/client.py`, `app/fake_device/cli.py` | `test_fake_device.py`: simulated channel values, deterministic lossy, duplicate same message_id, manual send, CLI duplicate/send; `test_m2_integration.py` channel E2E |
| M2-US-03 command API | `app/api/commands.py`, `app/commands/service.py`, schemas | `test_commands.py::test_command_api_validation_lifecycle_and_queue_enqueue`, offline/disabled/enable test, publish-failure test; OpenAPI and command history checks |
| M2-US-04 dispatch/lifecycle | `app/commands/dispatcher.py`, `app/commands/service.py`, worker queue wiring, `app/worker.py` | `test_commands.py`: dispatch payload/mark sent/idempotent redelivery/expiry/disabled, publish-crash duplicate redelivery assumption, ack/result transitions, duplicate event, late result, timeout sweep; `test_m2_integration.py` E2E success/failure/reject/timeout+late/duplicate |
| M2-US-05 disable/enable guard | `app/commands/service.py` `set_device_status`, `app/api/devices.py` PATCH, `contact_required_from` gate | `test_commands.py::test_offline_disabled_and_enable_transitions_for_commands`; `test_m2_integration.py` disabled channel/command rejection and re-enable offline |
| M2-US-06 fake-device commands/failures | client command handler + CLI scenarios | `test_fake_device.py::test_fake_device_command_behaviors_and_deduplication`; `test_m2_integration.py::test_duplicate_command_delivery_executes_once_on_fake_device` and E2E failure/reject/timeout paths |
| M2-US-07 E2E suite | `tests/test_m2_integration.py`, `tests/support.py` memory broker/queue | `pytest -q tests/test_m2_integration.py` (4 tests) plus full `pytest -q` (140) |
| M2-US-08 frontend scaffold/serving | `frontend/`, `app/frontend.py`, `Dockerfile` | `test_static_frontend.py` (root/assets/deep links, cache headers, API priority, missing asset/API 404); `test_frontend_scaffold.py` (pinned versions, scripts, source coverage, Dockerfile Node stage/dist copy/no Node runtime) |
| M2-US-09 responsive console | `frontend/src/App.tsx`, pages, components, `styles.css` | `frontend/src/api.test.ts`, `frontend/src/pages/DevicesPage.test.tsx` (source-level tests present; run with npm) |
| Migration | `migrations/versions/0002_m2_commands.py` | `test_migrations.py` idempotent upgrade + new columns/index checks; percent-encoded URL test |

## M2 exit criteria coverage

| Exit criterion | Status | Evidence |
|----------------|--------|----------|
| Channel data validated and stored | PASS (automated) | `test_channels.py`, `test_m2_integration.py` |
| Command completes end to end through fake-device | PASS (automated in-memory) | `test_m2_integration.py` |
| Timeout, failure, offline/disabled rejection verified | PASS (automated) | `test_commands.py`, `test_m2_integration.py` |
| Duplicate command execution verified once | PASS (automated) | `test_m2_integration.py`, `test_fake_device.py` |
| Responsive frontend served by FastAPI through Kong | Static serving PASS; npm build/component checks pending Node tooling and Jenkins/deploy verification | `test_static_frontend.py`, `frontend/` |
| End-to-end suite green in CI | Python suite PASS locally; Jenkins/CI and live test-broker run pending Neeskens/Cruyff | `pytest -q` (140 passed) |

## Deployment prerequisites (infra)

- RabbitMQ durable queue `dm.commands` plus ACL for the API/worker queue user.
- Docker image build of the Node frontend stage (`node:26.15.0-trixie-slim`),
  then Portainer API+worker deploy and live smoke through Kong.
- M2 remains test-broker only; Gate P and F-10 acceptance remain before real
  devices/production.
