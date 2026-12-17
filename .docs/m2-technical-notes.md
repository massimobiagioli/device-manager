# M2 technical notes — channels, commands and operator console

## Scope delivered

- **M2-US-01 channel ingestion**: `app/channels/validation.py` validates channel
  payloads against the active RobotFile fields (string, integer, number,
  boolean, enum, required, min/max, min_length/max_length, strict extra-field
  rejection). `app/channels/service.py` dedupes by `(device_id, message_id)`,
  persists `ok` and `rejected` rows in `messages` with structured error JSON,
  updates contact only on accepted messages, rejects disabled devices and
  undeclared channels, and leaves rejected rows out of valid traffic.
- **M2-US-02 fake-device channels/lossy/duplicate**: fake-device simulates all
  uplink channels, supports manual `send <channel> <json>`, deterministic
  `lossy` drops/delays, and `duplicate` publishes the same `message_id` twice.
- **M2-US-03 command API**: `POST /api/v1/devices/{id}/commands` validates the
  command and params against the active descriptor at issue time, stores
  `descriptor_id`, `issued_by` (`operator` by default; only a configured
  gateway-overwritten principal header is trusted, never `X-Operator-Id`),
  `issued_at`, `expires_at = issued_at + timeout_s`, returns `202` with
  `command_id`/`expires_at`, and returns RFC 7807 `404/409/422/503` as
  appropriate. `GET /api/v1/commands/{id}` and
  `GET /api/v1/devices/{id}/commands` expose history and full lifecycle fields.
- **M2-US-04 dispatch/lifecycle**: API publishes `{"command_id": ...}` to
  durable queue `dm.commands`; `CommandDispatcher` in the worker consumes it,
  publishes the downlink document on `dm/v1/{device_id}/down/command` (QoS 1)
  and marks the command `sent` after commit. Ack/result handlers drive
  `pending -> sent -> acked -> succeeded|failed`; rejected ack marks `failed`;
  duplicates are processed once; timeout sweep marks expired commands `timeout`
  and late results are stored in `late_result`/`late_result_at` without
  overwriting terminal states. If the process crashes between MQTT publish and
  DB commit, queue redelivery may publish the same `command_id` again; the
  device dedupes execution by `command_id`.
- **M2-US-05 disable/enable**: `PATCH /api/v1/devices/{id}` validates
  `status` (`active`/`disabled`). Disabled devices are never online and reject
  commands (`409 device_disabled`) and ingest messages (`device_disabled`
  rejected rows). Re-enabled devices stay offline (`contact_required_from`
  gate) until a fresh valid message. Disabled state is also checked at dispatch.
- **M2-US-06 fake-device commands**: fake-device subscribes to its downlink
  topic after enrollment, dedupes by `command_id`, sends ack then result, and
  supports delay, failure, rejection and silence/timeout; CLI scenarios
  `command-fail`, `command-timeout`, `lossy`, `duplicate`, `offline`, manual
  `send`.
- **M2-US-07 end-to-end suite**: `tests/test_m2_integration.py` runs enroll,
  channel data, duplicate/rejected messages, command success/failure/rejection,
  timeout + late result, offline/disabled guards, duplicate command delivery
  through the in-memory broker/queue/DB stack. Failure/timeout paths are covered
  in `tests/test_commands.py` and `tests/test_channels.py`.
- **M2-US-08 frontend scaffold/serving**: `frontend/` is React + TypeScript
  strict + Vite with router, typed same-origin API client, lint/typecheck/test
  scripts and committed source; Dockerfile builds it in a pinned Node stage and
  copies only `frontend/dist` into the runtime image. `app/frontend.py` serves
  static assets with no-cache `index.html`, immutable hashed assets, SPA
  fallback for client routes, 404 for missing assets/unknown API paths, and
  keeps `/api`, `/health`, `/docs`, `/openapi.json` ahead of the mount.
- **M2-US-09 console**: screens `/devices`, `/devices/:id`, `/commands/:id`
  with filters/pagination, descriptor viewer, messages with channel filter,
  typed command form, confirmation, command timeline and explicit new-command
  link; loading/empty/error states, skip link, labelled controls, keyboard focus
  and mobile-first 360 px layout.
- **Migration**: `0002_m2_commands` adds `commands.late_result`,
  `commands.late_result_at`, timeout sweep index and
  `device_state.contact_required_from`.

## Queue / broker state (applied by infra)

- Durable queue `dm.commands` is declared by Ansible (MagicBox commit `c90daeb`)
  and live on RabbitMQ (default exchange routing key `dm.commands`); the API
  publishes command ids to it and the worker consumes from it with manual
  ack/nack.
- `dm-worker` has configure/write/read on `dm.commands` in addition to
  `dm.ingest`, retry/DLQ and `amq.default` publication rights.
  `QUEUE_DECLARE_TOPOLOGY=true` only on a local/dev broker.
- MQTT ACL intent unchanged: server publishes replies and `down/command`;
  test device subscribes to `down/command`. Gate P per-device isolation remains
  M3; real-device/production enrollment and real commands remain NO-GO.

## Frontend build/runtime notes

- Public base path is build-time: `VITE_BASE_PATH=/device-manager/` in the
  MagicBox image (default Dockerfile ARG), `/` locally. Vite `base`,
  `import.meta.env.BASE_URL` and the BrowserRouter basename all derive from it;
  API calls use `${BASE_URL}api/v1/...` on the same origin.
- `node`/`npm` are build-only in the Dockerfile (`node:26.15.0-trixie-slim`);
  FastAPI serves `frontend/dist` at runtime (`FRONTEND_DIST_DIR`). No Node in
  the runtime image.
- `frontend/package-lock.json` is committed. With Node/npm available, checks
  were verified locally: `npm run lint`, `npm run typecheck`, `npm test`
  (8 frontend tests) and `VITE_BASE_PATH=/device-manager/ npm run build` all
  pass; the build emits `dist/index.html` and hashed assets. The Dockerfile
  frontend stage uses `npm ci` and runs the same checks before copying only
  `dist` into the runtime image. Python tests verify static serving, SPA
  fallback, cache headers and scaffold invariants.

## Known M2 limitations / deferred to M3

- No explicit command retry endpoint (`FR-16` Could is M3-US-06); UI links to a
  new command form that creates a new `command_id`.
- No automatic command retry; timeouts are terminal.
- API/gateway authentication (F-10 / M2-SEC-01) remains an infranet decision and
  M2 security blocker; app records `operator` by default and ignores
  `X-Operator-Id`. `AUTHENTICATED_OPERATOR_HEADER` can be set only after Kong
  auth overwrites/strips that upstream header. Security headers (CSP, nosniff,
  frame-deny, referrer-policy) and a 64 KiB write-body cap are enforced in app
  middleware (M2-SEC-05). Dispatcher MQTT hot-requeue remains tracked M3
  (M2-SEC-04).
- Gate P residual risks remain: shared enrollment/device credentials, no
  per-device broker ACLs, no device token verification on ingest, no
  re-enrollment recovery, TLS server-auth only.
- Rollups/dashboards/retention are M3 (`app/stats` skeleton only).

## Deployed verification

The M2 image was deployed on the MagicBox stack and verified live behind Kong
on 2026-12-17 (see `.docs/m2-test-evidence.md`): SPA root/deep links served,
fake-device enroll + channel data accepted, command `set_relay` issued (202),
dispatched through `dm.commands` to MQTT, acked and completed `succeeded`, and
disabled-device command rejection returned 409 `device_disabled`.

## M2 security hardening (Rep follow-up)

In response to `.docs/analysis/m2-security-review.md`:

- **M2-SEC-02 fixed:** `X-Operator-Id` is ignored; `issued_by` is `operator`
  unless `AUTHENTICATED_OPERATOR_HEADER` is configured for a gateway-overwritten
  header, and values are sanitized/truncated to 128 printable characters. Tests
  cover spoofed headers, trusted principal and sanitization.
- **M2-SEC-05 partially fixed:** `app/security.py` middleware adds CSP,
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer` and `Permissions-Policy`, and rejects
  POST/PUT/PATCH bodies above `MAX_REQUEST_BODY_BYTES` (64 KiB) with RFC 7807
  `413 payload_too_large`. Gateway-level limits remain defense in depth.
- **Krol frontend conditions fixed:** `<html lang="it">`; command history table
  maps `Creato=issued_at`, `Inviato=sent_at`, `Completato=completed_at`.
- **Still open (not code-only):** M2-SEC-01/F-10 gateway/API authentication
  (Neeskens/Cruyff/Krol decision, credential only in vault); M2-SEC-03 Gate P
  test-only residual-risk acceptance; M2-SEC-04 hot-requeue tracked for M3;
  branch CI running frontend checks is a Jenkins template/infra item.
