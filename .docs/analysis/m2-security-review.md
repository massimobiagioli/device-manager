# Device Manager — M2 Security Review

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | M2 security review (channels, commands, console) |
| Version | 1.0 |
| Date | 2026-12-17 |
| Author | Suurbier (Security Expert) |
| Recipients | Krol, Rep, Neeskens, Cruyff |
| Scope | M2 implementation at `10ea390`, deployed M2 stack, analysis v0.2, M2 technical notes/evidence, MagicBox Kong and RabbitMQ configuration |
| Status | **NOT security-signed off for M2 completion** while F-10 API authentication remains open; test-broker/no-real-device scope remains NO-GO for production |

> Historical document (M2 snapshot). The app-level 401/403 authentication gate
> required here was later implemented in M3 and then removed per owner
> directive; the current single-user zero-login posture and production blocker
> M3-SEC-09 are in [m3-security-review.md](m3-security-review.md) v2.0.

## 1. Verdict

M2 adds **write and actuation paths** to the fleet: `POST /api/v1/devices/{id}/commands`
sends commands to devices and `PATCH /api/v1/devices/{id}` disables/enables devices.
Those paths, and the console/API data, are currently reachable **without any
authentication**.

I verified live against `https://magicbox.local/device-manager`:

- `GET /api/v1/devices` -> `200` with device data, no credentials.
- `POST /api/v1/devices/{id}/commands` with a nonexistent device and `{}` -> `422`
  validation error, not `401/403`; the request is processed by FastAPI.
- `PATCH /api/v1/devices/{id}` likewise reaches validation (`422`) with no auth.
- `GET /api/v1/commands/{id}` -> `404` for unknown id with no auth.
- Kong app routes generated from `magicbox_apps` have no `key-auth`/`basic-auth`
  plugin, and `app/main.py` has no authentication dependency/middleware.

For M1 this was a read-only exposure of fake test data. For M2 it is an
**unauthenticated command/actuation and device-control API on the LAN**: anyone
who can reach `https://magicbox.local:443` can enumerate devices and queue/write
commands or disable devices. Even though the current fleet is fake test devices
and M2 is test-broker only, this is a high/critical finding under the project's
NFR-SEC-4 ("API exposed via Kong with authentication") and the security gate
("a change with an open high/critical finding is not done").

**Security position:** M2 is not complete until (a) gateway/app authentication is
added and verified, **or** (b) Cruyff/Krol explicitly accept and record the
unauthenticated test-only scope in the M2 acceptance note, with access limited
to trusted lab/test data and authentication mandatory before any real device,
real telemetry or M3 work. As Security Expert I recommend (a) before declaring
M2 finished.

## 2. What is verified good

- **Command validation:** commands/params are validated against the active
  descriptor at issue time, strict extra-field rejection, parameter type/range/
  length/enum checks, selected descriptor id stored, offline/disabled devices
  rejected with `409`, no silent auto-retry, explicit timeout terminal state,
  late results stored without overwriting terminal state (`test_commands.py`,
  `test_m2_integration.py`).
- **Channel validation:** strict validation against active descriptor fields;
  rejected payloads stored as `rejected` and do not count as valid traffic or
  update contact; duplicate `message_id` handling; size limits preserved from
  M1 (`test_channels.py`).
- **Queue dispatcher:** `dm.commands` carries only the `command_id`; dispatcher
  loads the command, checks pending/expired/device availability, publishes on
  `dm/v1/{device_id}/down/command`, marks sent after commit; manual ack/nack;
  redelivery idempotency by command status and device dedupe by `command_id`.
- **Secrets/app hygiene:** no tracked env/key/db/state files; `.env.example`
  only placeholders; `.dockerignore` excludes env files, `frontend/node_modules`
  and `frontend/dist`; frontend source has no `dangerouslySetInnerHTML`,
  `eval`, storage/cookie token handling or embedded secrets; logs redact
  sensitive keys and sanitize DSN credentials; `issued_by` is truncated to 128
  characters; error responses remain sanitized RFC 7807.
- **M1 controls retained:** token never logged/returned by read API, stored
  only as hash; YAML safe parser and limits; TLS CA/hostname verification;
  broker ACLs narrowed for ingest; fake-device guard remains test-only.
- **Verification run (2026-12-17):** `uv run pytest -q` -> 140 passed;
  `ruff check .` / `ruff format --check .` clean; frontend `npm run lint`,
  `npm run typecheck`, `npm test` -> 7 passed. No application code was modified
  by this review.

## 3. Findings and required actions

### M2-SEC-01 — Critical/High: unauthenticated console, API, commands and device PATCH

**Affected:** Kong route `/device-manager`, FastAPI `/api/v1/**`, SPA `/`, `/docs`,
`POST /api/v1/devices/{id}/commands`, `PATCH /api/v1/devices/{id}`, read API.

**Risk:** any LAN host can read fleet/telemetry/command history, submit actuator
commands to online devices, disable/enable devices, and use `/docs`/OpenAPI
without credentials. `issued_by` is attacker-controlled via `X-Operator-Id`.

**Required before M2 sign-off (Neeskens/Cruyff infra + Rep app/tests):**
- Add authentication at the gateway for the `device-manager` route (for
  example Kong `basic-auth` or `key-auth` with the credential stored only in
  the Ansible vault / Portainer secret, not in repo or frontend bundle), or an
  equivalent app-level auth. Protect the console and all `/api/v1/**` routes;
  explicitly decide whether `/health` stays public or is separately protected
  (and update Jenkins/live probes accordingly).
- Verify with tests/commands: unauthenticated `GET /`, `/api/v1/devices`,
  `/api/v1/commands/{id}`, `POST .../commands`, `PATCH /devices/{id}` return
  `401/403`; authenticated requests succeed; `hide_credentials`/upstream does
  not receive auth headers.
- Frontend must not embed the credential. If a user-facing login/key is
  required, use a controlled gateway/browser flow, and document how QA/operators
  provide credentials.
- If the owner/Krol instead accept the test-only exception, record it explicitly
  in the M2 acceptance note with the conditions: only fake test devices, no real
  telemetry/actuators, network restricted to the lab, authentication mandatory
  before real devices or M3. Do not claim M2 production-ready.

**Evidence:** Kong `roles/stacks/templates/kong/kong.yaml.j2` app routes have no
auth plugin by default; `app/main.py` has no auth; live probes above.

### M2-SEC-02 — Medium/High: `issued_by` audit identity is spoofable

`app/api/commands.py` sets `issued_by = request.headers.get("X-Operator-Id") or
"operator"`, truncated to 128 characters in `create_command`. With no
authentication, any caller can forge the audit actor; even after adding gateway
auth, a client-supplied header can spoof the actor unless the gateway
overwrites/strips it or the app derives identity from the authenticated
principal.

**Required:** derive `issued_by` from the authenticated principal (gateway
consumer/credential identity or verified header set/overwritten by Kong), reject
or ignore client-supplied `X-Operator-Id`, and add a test proving a spoofed
header cannot change the recorded issuer. Sanitize/validate the final string
(length, printable characters). If single shared operator credential is used in
M2, record that `issued_by` is only a label until per-user auth/RBAC in M3.

### M2-SEC-03 — High / Gate P: command actuation must remain test-broker only

M2 makes command actuation real while the M1 Gate P risks remain open:

- shared `dm-enroll` can read all enrollment replies;
- `dm-test-device` topic ACL is broad (`^dm\.v1\..*\.up\..*$` write and
  `^dm\.v1\..*\.down\..*$` read), so a holder of that test credential can
  publish as/read downlinks of other devices;
- no per-device broker authentication and no application-level device-token
  verification on ingest;
- TLS is server-auth only (no mTLS);
- no token rotation/re-enrollment recovery.

**Required:** keep M2 test-broker only with fake devices and no real
actuators/data; record explicit Cruyff/Krol acceptance of these residual risks
for M2 test scope; real-device/production enrollment and real commands remain
**NO-GO** until Gate P is closed in M3 (Q4/Q9).

### M2-SEC-04 — Medium: command dispatcher hot-requeue on MQTT failures

`CommandDispatcher.process_delivery` on an unexpected publish/DB error calls
`ops.nack(delivery.delivery_tag, requeue=True)` with no backoff or DLQ (Krol
also tracked this for M3). During an MQTT outage or poison message, the same
command can redeliver in a tight loop, consuming worker CPU/broker capacity and
leaving commands pending. It is not a new authentication bypass, but it is an
availability risk on the new command path.

**Recommendation:** add bounded retry/backoff + DLQ/failed transition in M3
before production; for M2, accept only as tracked M3 reliability risk with
owner acceptance and monitor `dm.commands`/worker logs.

### M2-SEC-05 — Low/Medium hardening: SPA/API security headers and request body caps

- The SPA/API responses do not set explicit `Content-Security-Policy`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy` or frame-ancestors
  restrictions. React escapes output and no secrets are in the bundle, so this
  is defense-in-depth, not a direct bypass; add at gateway or app in M3 (or
  cheaply now).
- `POST /commands` and `PATCH /devices` have strict Pydantic models
  (`extra=forbid`) and field validation, but there is no explicit request-body
  size limit at the app/proxy layer. Add a bounded body limit (e.g. gateway/app
  middleware) to reduce LAN DoS surface; test-scope acceptance is possible
  until then.

## 4. Residual risks requiring explicit acceptance

All M1 Gate P residuals (F-02 shared enrollment/device credentials, F-05 no
device-token verification/per-device broker auth, F-12 no token
recovery/rotation, TLS without mTLS) remain open for M2 and now also cover the
new command downlink path. They are acceptable for M2 **only** with:

1. explicit Cruyff/Krol acceptance recorded in the M2 acceptance note;
2. no real devices, no real actuators, no production credentials/data;
3. F-10 decision above (authentication fixed or explicitly test-only accepted);
4. M2-SEC-02 `issued_by` fix or explicit acknowledgment of shared-operator label;
5. M2-SEC-04 tracked for M3.

## 5. Sign-off checklist for M2

- [ ] Gateway/app authentication implemented and tested (`401/403` unauthenticated
  for `/`, `/api/v1/**`, command POST, device PATCH; authenticated path works;
  `/health` decision documented and Jenkins probe updated).
- [ ] `issued_by` derived from authenticated principal; spoofed
  `X-Operator-Id` ignored; test covered.
- [ ] Explicit M2 acceptance of test-broker-only scope and Gate P residuals
  recorded by Cruyff/Krol; no real devices/commands; NO-GO production stated.
- [ ] M2-SEC-04 hot-requeue risk accepted/tracked for M3; M2-SEC-05 hardening
  tracked (or headers/body cap added).
- [ ] Final M2 evidence updated with auth check results (or acceptance note) and
  QA PASS/FAIL; no test devices/tokens left after cleanup.
