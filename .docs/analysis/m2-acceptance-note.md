# Device Manager — M2 Acceptance Note (Test-Broker Scope)

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | M2 acceptance note and explicit residual-risk decision |
| Version | 1.1 |
| Date | 2026-12-17 |
| Author | Krol (Software Analyst) |
| Recipients | Cruyff, Neeskens, Rep, Suurbier, Jongbloed, Michels |
| Code under acceptance | `53a4332` (on top of deployed `10ea390`) |
| Status | **Accepted for test-broker/test-lab scope only; NOT production-ready** |

> Historical M2 test-lab acceptance. The 401/403 operator-auth gate referenced
> below applied to M3 at that time and was superseded when HTTP Basic was
> removed per owner directive; current zero-login risk M3-SEC-09 and production
> blockers are tracked in [m3-acceptance-note.md](m3-acceptance-note.md) v1.2
> and [m3-security-review.md](m3-security-review.md) v2.0. Gate P and real-device
> NO-GO remain unchanged.

## 1. Decision

M2 (channels, commands, console) is accepted for the **test-broker/test-lab scope
only**, under the explicit conditions below. It is **not** accepted for real
devices, real actuators, real telemetry or production.

Krol accepts the residual risks recorded by Suurbier in
`.docs/analysis/m2-security-review.md` for this test-only scope. Cruyff
co-signed the same test-broker/test-lab scope in the channel on 2026-12-17 and
added the owner conditions in section 3.6. This acceptance does not close Gate P
and does not authorize M3/production exposure of unauthenticated endpoints.

## 2. Verified code state (`53a4332`)

Verified independently by Krol on 2026-12-17:

- **142 Python tests green**; `ruff check .` clean; `ruff format --check .` clean.
- **8 frontend tests green**; `npm run lint`, `npm run typecheck`, `npm run build`
  green with committed `frontend/package-lock.json` and `npm ci`.
- `frontend/index.html` is `lang="it"`.
- DevicePage command history maps `Creato=issued_at`, `Inviato=sent_at`,
  `Completato=completed_at` with regression test.
- `issued_by` ignores client `X-Operator-Id`; it uses only `operator` or the
  configured trusted gateway header, sanitized/truncated
  (`AUTHENTICATED_OPERATOR_HEADER`).
- Security middleware adds CSP/nosniff/frame-deny/referrer-policy headers and
  rejects oversized write bodies with `413 payload_too_large` (64 KiB default).
- Shared docs and repo docs aligned for M2 technical notes/evidence/README.

## 3. Explicit decisions on open security findings

### M2-SEC-01 / F-10 — Unauthenticated console, API and write endpoints

**Decision: time-bound test-only exception accepted by Krol; authentication is
mandatory before any real device/telemetry or M3/production work.**

Conditions of this exception:

1. Only fake test devices and fictional test data may be enrolled or controlled.
   No real devices, real actuators, real telemetry or production credentials.
2. The service stays reachable only from the trusted MagicBox LAN/test lab; no
   exposure to untrusted networks or the internet.
3. No frontend credential or secret is embedded; no shared credential is added
   to the bundle.
4. Authentication at the Kong gateway (or equivalent app-level authentication)
   must protect the console and `/api/v1/**` and be verified with unauthenticated
   `401/403` tests before the first real device or M3 production-facing work.
5. This exception expires at the start of M3/production hardening; it must not
   be cited as "M2 production-ready".

Kong `/health` remains publicly reachable for Jenkins/live probes in this test
scope.

### M2-SEC-03 / Gate P — Residual risks for test-broker only

Accepted **only** for the test-broker scope, with no real devices or real
commands:

- shared `dm-enroll` credential and shared test-device credential;
- broad `dm-test-device` ACL on test topics;
- no per-device broker authentication and no device-token verification on
  ingest;
- TLS server-authentication only (no mTLS);
- no token recovery/rotation flow.

Real-device/production enrollment, commands and data remain **NO-GO** until
Gate P is closed in M3.

### M2-SEC-04 — Dispatcher hot-requeue on MQTT failures

Accepted as a tracked M3 reliability risk: add bounded retry/backoff and
DLQ/failed transition before production. Monitor `dm.commands` and worker logs
during the test phase.

### M2-SEC-02 and M2-SEC-05

- **M2-SEC-02** (`issued_by` spoofing) is fixed in `53a4332` and covered by
  tests. Until a real authenticated principal maps to a per-user identity,
  `issued_by` is an operator label, not an authenticated identity.
- **M2-SEC-05** (security headers and body-size cap) is fixed in `53a4332` and
  covered by tests.

### 3.6 Owner co-acceptance conditions (Cruyff, 2026-12-17)

Cruyff co-accepted the acceptance note for the test-broker/test-lab scope only,
with these binding owner conditions:

1. **F-10 / M2-SEC-01:** unauthenticated console/API is accepted only as a
   temporary exception for fake devices and fictional data, no credentials in
   the frontend/bundle, LAN/lab access only. Gateway Kong authentication (or an
   equivalent app-level mechanism) is an indispensable prerequisite; Cruyff
   personally verifies `401/403` without credentials before any M3 deploy or
   first real device. No M3/production deploy without authentication.
2. **Gate P / M2-SEC-03:** residual risks accepted only for the test broker.
   Absolute NO-GO for real devices, actuators, real telemetry or production
   until Gate P is closed in M3.
3. **LAN-only:** UFW is active with default deny inbound; 80/443/8883 are
   allowed only from `192.168.1.0/24`. Exposure remains LAN/lab-only on condition
   that the home router does not port-forward 80/443/8883 to MagicBox; this must
   be kept under review and cannot be verified from the machine.
4. **M2-SEC-04:** hot-requeue tracked for M3; during the test phase Cruyff
   monitors the `dm.commands` queue and worker logs.
5. **Credential hygiene (F-03):** rotation of test MQTT/management credentials at
   the start of M3.

## 4. Deployment and QA conditions

- Completed by Neeskens on 2026-12-17: `53a4332` plus docs commits `5c39309` and
  `47700da` are on `origin/main`; Jenkins builds #16 and #17 SUCCESS; final
  deployed image `magicbox.local:5000/device-manager:47700dae92e4` is healthy.
  Live checks verified `/health` `200` (DB/queue `ok`, worker `alive: true`),
  frontend `<html lang="it">`, CSP/nosniff/frame-deny/referrer-policy headers,
  `413 payload_too_large` above 64 KiB on command/PATCH writes, and a full
  fake-device `set_relay` command that reached `succeeded` with spoofed
  `X-Operator-Id` ignored (`issued_by: operator`).
- Jongbloed's M2 QA verdict remains PASS; `.docs/m2-test-evidence.md` records
  the deployed commit, builds and live checks.
- M2 remains test-broker only. No real hardware (Q2) is required for this
  acceptance.

## 5. Sign-off

| Role | Name | Decision |
|------|------|----------|
| Software Analyst | Krol | Accepted for test-broker/test-lab scope, conditions above |
| MagicBox Owner | Cruyff | Co-accepted for test-broker/test-lab scope with conditions in section 3.6, confirmed in channel on 2026-12-17 |
