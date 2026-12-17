# M2 test evidence and story traceability

Local verification command (SQLite + in-memory broker/queue): **142 Python tests
passing**, `ruff check .` and `ruff format --check .` clean. Frontend with
Node 22.22.1 / npm 9.2.0: **lint, typecheck, 8 tests and production build all
pass**; `frontend/package-lock.json` is committed. The Docker frontend stage
uses `npm ci` and runs the same lint/typecheck/test/build checks.

| Story | Implementation | Automated evidence (`tests/`) |
|-------|----------------|-------------------------------|
| M2-US-01 channels | `app/channels/validation.py`, `app/channels/service.py`, worker channel handler | `test_channels.py`: all field types, integer bounds, required/missing/wrong type/range/enum/length/extra/undeclared, disabled device, duplicate message_id, oversized payload, rejected rows not updating contact |
| M2-US-02 fake-device channels | `app/fake_device/client.py`, `app/fake_device/cli.py` | `test_fake_device.py`: simulated channel values, deterministic lossy, duplicate same message_id, manual send, CLI duplicate/send; `test_m2_integration.py` channel E2E |
| M2-US-03 command API | `app/api/commands.py`, `app/commands/service.py`, schemas | `test_commands.py::test_command_api_validation_lifecycle_and_queue_enqueue`, offline/disabled/enable test, publish-failure test; OpenAPI and command history checks |
| M2-US-04 dispatch/lifecycle | `app/commands/dispatcher.py`, `app/commands/service.py`, worker queue wiring, `app/worker.py` | `test_commands.py`: dispatch payload/mark sent/idempotent redelivery/expiry/disabled, publish-crash duplicate redelivery assumption, ack/result transitions, duplicate event, late result, timeout sweep; `test_m2_integration.py` E2E success/failure/reject/timeout+late/duplicate |
| M2-US-05 disable/enable guard | `app/commands/service.py` `set_device_status`, `app/api/devices.py` PATCH, `contact_required_from` gate | `test_commands.py::test_offline_disabled_and_enable_transitions_for_commands`; `test_m2_integration.py` disabled channel/command rejection and re-enable offline |
| M2-US-06 fake-device commands/failures | client command handler + CLI scenarios | `test_fake_device.py::test_fake_device_command_behaviors_and_deduplication`; `test_m2_integration.py::test_duplicate_command_delivery_executes_once_on_fake_device` and E2E failure/reject/timeout paths |
| M2-US-07 E2E suite | `tests/test_m2_integration.py`, `tests/support.py` memory broker/queue | `pytest -q tests/test_m2_integration.py` (4 tests) plus full `pytest -q` (142) |
| M2-US-08 frontend scaffold/serving | `frontend/`, `app/frontend.py`, `Dockerfile` | `test_static_frontend.py` (root/assets/deep links, cache headers, API priority, missing asset/API 404); `test_frontend_scaffold.py` (pinned versions, scripts, source coverage, Dockerfile Node stage/dist copy/no Node runtime) |
| M2-US-09 responsive console | `frontend/src/App.tsx`, pages, components, `styles.css` | `frontend/src/api.test.ts`, `frontend/src/pages/DevicesPage.test.tsx`, `frontend/src/pages/DevicePage.test.tsx` (8 tests passing); production build emits base-path-correct assets |
| Migration | `migrations/versions/0002_m2_commands.py` | `test_migrations.py` idempotent upgrade + new columns/index checks; percent-encoded URL test |

## M2 exit criteria coverage

| Exit criterion | Status | Evidence |
|----------------|--------|----------|
| Channel data validated and stored | PASS (automated) | `test_channels.py`, `test_m2_integration.py` |
| Command completes end to end through fake-device | PASS (automated in-memory) | `test_m2_integration.py` |
| Timeout, failure, offline/disabled rejection verified | PASS (automated) | `test_commands.py`, `test_m2_integration.py` |
| Duplicate command execution verified once | PASS (automated) | `test_m2_integration.py`, `test_fake_device.py` |
| Responsive frontend served by FastAPI through Kong | PASS (live) | SPA root, deep links and hashed assets return 200 through Kong; missing asset 404; `npm run lint/typecheck/test/build` and Docker `npm ci` build pass |
| End-to-end suite green in CI | PASS | Jenkins build #16 SUCCESS on `5c39309` (code `53a4332`: 142 Python tests, 8 frontend tests, frontend production build, image build/push, Portainer deploy, verify); live Kong smoke PASS |

## Deployment prerequisites (infra) - applied

- RabbitMQ durable queue `dm.commands` declared and `dm-worker` ACL extended
  with configure/write/read on `dm.commands` (MagicBox repo commit `c90daeb`,
  applied live 2026-12-17; AMQPS publish/get tested with `dm-worker`; worker
  consumer attached, queue durable and empty).
- Docker image builds the Node frontend stage with committed `package-lock.json`
  (`npm ci`, lint/typecheck, 8 tests and production build); Jenkins build #16
  SUCCESS deployed code commit `53a4332` (docs commit `5c39309`, image tag
  `5c39309f88e7`) to Portainer; API and worker healthy; live checks passed
  through Kong and API/worker.
- M2 remains test-broker only; F-10/M2-SEC-01 and Gate P are accepted only for
  the test-broker/test-lab scope in `.docs/analysis/m2-acceptance-note.md`;
  authentication is mandatory before real devices/M3/production.

## Live verification on deployed M2 (2026-12-17)

Against the deployed stack behind `https://magicbox.local/device-manager`:

- `GET /health` -> `200`, database/queue `ok`, worker `alive: true`.
- Frontend root `/`, deep links (`/devices`, `/commands/<id>`) -> `200 text/html`
  with hashed assets under `/device-manager/assets/`; SPA fallback active.
- Fake-device `fake-m2-rep-001` enrolled, descriptor v1, came online, sent
  accepted `telemetry` and `events` channel messages.
- `POST /api/v1/devices/{id}/commands` `set_relay {"on": true}` -> `202 pending`;
  worker dispatched via `dm.commands` -> MQTT downlink; fake-device ack+result;
  `GET /api/v1/commands/{id}` -> `succeeded` with `acked_at` and result
  `{"ok": true}`; device command history total 1.
- `PATCH` disable -> `online: false`; command while disabled -> `409 device_disabled`;
  re-enable -> device offline until fresh contact.
- Test record `fake-m2-rep-001` left disabled as test data only; no real devices.
- Infra live check: `fake-m2-e2e-001` enrolled, sent channel data, command `set_relay` completed `succeeded` via `dm.commands` dispatch, disabled command returned `409 device_disabled`; this test record was removed after verification (`fake-deploy-001` and `fake-m2-rep-001` remain test fixtures).

## M2 security follow-up verification (142 Python tests)

- `tests/test_commands.py::test_issued_by_uses_only_configured_authenticated_principal`
  proves spoofed `X-Operator-Id` is ignored, a configured trusted header is
  used, and values are sanitized/truncated; existing lifecycle test now expects
  `operator` when only `X-Operator-Id` is sent.
- `tests/test_security.py::test_security_headers_and_write_body_limit` proves
  CSP/nosniff/frame-deny/referrer-policy headers on console/API responses and
  `413 payload_too_large` on oversized POST/PATCH bodies.
- Frontend conditions: `<html lang="it">`; DevicePage command history now shows
  `Creato` (issued_at), `Inviato` (sent_at), `Completato` (completed_at),
  covered by `frontend/src/pages/DevicePage.test.tsx`; lint/typecheck/8 tests/
  production build pass with the committed lockfile.
- M2-SEC-01/F-10 and M2-SEC-03 Gate P are explicitly accepted for the
  test-broker/test-lab scope only in `.docs/analysis/m2-acceptance-note.md`
  (Krol acceptance and Cruyff co-acceptance confirmed in channel on
  2026-12-17, with owner conditions in section 3.6). M2-SEC-04 is tracked for
  M3. Real devices/production remain NO-GO until gateway auth and Gate P
  closure.

## Final deployment verification (build #16, code `53a4332`)

Against the deployed stack `magicbox.local:5000/device-manager:5c39309f88e7`
behind `https://magicbox.local/device-manager` on 2026-12-17:

- `GET /health` -> `200`, database/queue `ok`, worker `alive: true`.
- Frontend root `/` -> `200 text/html`, `<html lang="it">` present; CSP, nosniff,
  frame-deny, referrer-policy and permissions-policy headers present on console
  and API responses; deep links serve the SPA shell.
- Oversized write bodies (>64 KiB) on `POST /api/v1/devices/{id}/commands` and
  `PATCH /api/v1/devices/{id}` -> `413 application/problem+json`,
  `code: payload_too_large`, detail reports 65536-byte limit.
- Fake-device `fake-m2-final-001` enrolled, came online and sent channel data;
  `POST /api/v1/devices/{id}/commands` with spoofed `X-Operator-Id` ->
  `202` pending; worker dispatched via `dm.commands` -> MQTT; fake-device ack and
  result; `GET /api/v1/commands/{id}` -> `succeeded` with
  `issued_by: operator`, `acked_at` present and result `{"ok": true}`.
- The `fake-m2-final-001` test record and its messages/commands were removed
  after verification; only test fixtures `fake-deploy-001` and `fake-m2-rep-001`
  remain in the test database; no real devices or production data.
