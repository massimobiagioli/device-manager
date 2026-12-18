# Device Manager — M3 Acceptance Note (Test-Lab Scope)

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | M3 acceptance note and explicit residual-risk decision |
| Version | 1.2 |
| Date | 2026-12-18 |
| Author | Krol (Software Analyst) |
| Recipients | Cruyff, Neeskens, Rep, Suurbier, Jongbloed, Michels |
| Code under acceptance | `0c45516` base plus hardening/auth-removal and current deployment evidence through `20e24ee`/`d21cc8a` |
| Status | **Krol accepts M3 application scope for test-broker/test-lab only; Cruyff co-acceptance and closure checklist required; NOT production-ready** |

> Addendum (v1.1, 2026-12-18): updated after the owner directive removed HTTP
> Basic from the console and after header/body-cap/audit hardening was deployed
> and verified. The acceptance decision and test-lab-only scope are unchanged;
> M3-SEC-01, M3-SEC-04 and M3-SEC-06 are now fixed and deployed, and the
> remaining production blockers stay tracked in the closure checklist.
>
> Addendum (v1.2, 2026-12-18, Suurbier security audit): records the zero-login
> console/API risk explicitly as M3-SEC-09 and corrects operator-identity
> wording. Krol's test-lab decision and conditions are unchanged; production
> remains NO-GO.

## 1. Decision

Krol accepts the M3 application controls for the **test-broker/test-lab scope
only**, under the conditions in this note and the remaining closure items in
[`m1-m3-closure-checklist.md`](m1-m3-closure-checklist.md). This acceptance does
not close Gate P and does not authorize real devices, actuators, real telemetry
or production.

The acceptance follows Suurbier's M3 security review
([`m3-security-review.md`](m3-security-review.md)) and the Gate P closure plan
([`gate-p-closure-plan.md`](gate-p-closure-plan.md)).

## 2. Verified controls

Checked by Krol on 2026-12-17 against the repository and live service, and
updated on 2026-12-18 with deployed/CI evidence recorded by the team:

- **Tests/lint:** 218 Python tests green, `ruff check`/`format` clean; 113
  frontend tests green, lint/typecheck/build green. Evidence:
  [`.docs/m3-test-evidence.md`](../m3-test-evidence.md) and deployment evidence
  in the closure checklist.
- **Console access / zero-login console:** HTTP Basic is removed and banned per
  owner directive; `/`, `/api/v1/**`, `/docs`, `/redoc`, `/openapi.json` and
  `/api/v1/ops/dlq` return `200` without `WWW-Authenticate` or a login
  challenge; stale Authorization headers are ignored; `/health*` remain public.
  The zero-login console risk remains a production sign-off condition (explicit
  risk acceptance or edge allowlist), not an accepted production control.
- **Operator identity:** fixed single-user label `operator` (or a trusted
  gateway header only if explicitly configured), not per-user identity (RBAC
  out of v1); spoofed `X-Operator-Id` is ignored. M3-SEC-06 actor is logged for
  command create/retry, disable/enable, token rotation and DLQ requeue.
- **Device token and rotation:** SHA-256 storage, constant-time verification on
  non-enroll uplinks, plaintext returned once at rotation with
  `Cache-Control: no-store`, old token invalidated immediately; tokens absent
  from logs/API/DB.
- **Limits and headers:** CSP/nosniff/frame-deny/referrer/permissions headers
  live; 64 KiB write-body cap rejects declared and chunked oversized bodies
  with `413 payload_too_large`; per-device ingest rate limit, bounded prefetch,
  16 KiB normal / 64 KiB enrollment payload limits; bounded command dispatcher
  retry (M2-SEC-04 mitigated). Same-origin `Origin`/`Sec-Fetch-Site` checks and
  the `X-Device-Manager-CSRF` header are always active on unsafe methods
  (missing header or cross-origin writes return `403`).
- **Operations:** DLQ inspect/requeue (no bodies, capped batch) and explicit
  command retry with `retry_of_id`, protected by the same-origin/CSRF checks;
  structured logs/health/runbook.
- **Deployment/evidence:** Jenkins pipeline green and current image behind Kong
  healthy; bundle `index-CAEaRSed.js`, `/health` 200, migrations applied through
  `0011`; live smoke, token rotation, DLQ/retry, CRUD smoke, chunked-body and
  CSRF checks and the 50-device soak are recorded in M3 evidence and the
  closure checklist.

## 3. Gate P remains open (M3-SEC-03)

Shared MQTT credentials `dm-enroll` and `dm-test-device`, broad test topic ACLs
and server-authentication-only TLS remain open. App-layer token verification
does not prevent enrollment-reply token theft, downlink disclosure or topic
flooding by a holder of those credentials.

**NO-GO for real devices, real actuators, real telemetry or production** until
the verification matrix in `gate-p-closure-plan.md` PASSes (per-device MQTT
identity/topic ACLs, per-hardware-UID enrollment identity, removal/rotation of
shared test users, TLS/mTLS decision). This acceptance covers only the fake
devices and isolated test broker/lab.

## 4. Temporary acceptance of M3 application findings

Accepted **only** for the trusted single-operator LAN test lab, time-bound until
the first real device or production exposure. Fixes remain tracked for closure
before production:

| Finding | Test-lab decision / current status | Production requirement |
|---------|----------------------------------|------------------------|
| M3-SEC-01 (CSRF on unsafe writes) | **Fixed and deployed:** same-origin `Origin`/`Sec-Fetch-Site` plus required `X-Device-Manager-CSRF` header always active; missing header 403 and cross-origin 403 verified live; tests cover cross-site/missing/wrong header and bodyless mutations | Keep regression tests and verify after origin/gateway changes |
| M3-SEC-02 (all MagicBox apps share origin) | Accepted while all apps are trusted lab apps | Dedicated origin/subdomain or gateway isolation before real devices/production |
| M3-SEC-04 (body cap only checks `Content-Length`) | **Fixed and deployed:** ASGI body-limit middleware buffers at most 64 KiB for declared and chunked requests; live chunked 70 KB POST returns 413, small chunked POST returns 200 | Keep regression tests and verify gateway limits if Kong adds one |
| M3-SEC-05 (rate limit ordering and enrollment flood) | Partially mitigated and deployed; residual **M3-SEC-08** invalid/missing-token flood can still write rejected rows before DB persistence; accepted only for trusted test lab | Per-device broker ACL (Gate P) + bounded bad-token/global limiter before DB persistence with flood test |
| M3-SEC-06 (no actor in rotate/disable/DLQ audit logs) | **Fixed and deployed:** actor logged for command create/retry, disable/enable, token rotation and DLQ requeue (fixed `operator` label or trusted gateway header; `X-Operator-Id` ignored) | Per-user/RBAC identity later; single-user fixed-actor limitation remains documented |
| M3-SEC-07 (Grafana PostgreSQL `sslmode: disable` inside Docker network) | Accepted on host-local Docker network; read-only role verified live (`ReadOnlySqlTransaction` on write) | PostgreSQL TLS if separated; keep read-only role verified |
| M3-SEC-09 (zero-login console/API) | **Accepted test-lab only:** HTTP Basic removed/banned; app has no operator auth; LAN-only trusted single-user lab; CSRF/Origin are browser cross-site controls, not authentication | Edge allowlist/VPN/reverse-proxy auth or Kong SSO, or in-app SPA login (never Basic), or explicit owner production risk acceptance before real devices/production |

This note does not accept any risk for real devices, actuators, real telemetry
or production.

## 5. Conditions to record M3 test-lab closure

Krol's acceptance becomes M3 closure only when the checklist records:

1. Cruyff co-acceptance of this M3 test-lab scope and its conditions.
2. Host Grafana `overview.json` refreshed via root `make deploy --tags stacks`;
   23/23 panel queries verified against the provisioned datasource/read-only
   role; duplicate API-created Grafana resources reconciled.
3. Jongbloed M3 QA PASS/FAIL verdict recorded against the deployed commit.
4. F-03 test MQTT/management credential rotation performed at M3 start or
   explicitly tracked with an owner and date; no production credential reuse.
5. `.docs/m3-test-evidence.md` and `.docs/analysis/implementation-plan.md`
   updated with final deployed commit/build, QA/security/acceptance outcomes and
   cleanup status.
6. Cruyff co-acceptance explicitly records M3-SEC-09 zero-login risk for the
   trusted single-user LAN test lab, with no real devices or production until
   edge access control or an explicit production decision is made.

## 6. Sign-off

| Role | Name | Decision |
|------|------|----------|
| Software Analyst | Krol | Accepted M3 application scope v1.1 for test-lab only, conditions in sections 3–5 |
| MagicBox Owner | Cruyff | Co-acceptance required (test-broker/test-lab only; pending/recorded in channel) |
| Security Expert | Suurbier | Application controls verified for test-lab only; not signed for production while Gate P and M3-SEC-09 zero-login production access control, M3-SEC-02, M3-SEC-08 and M3-SEC-07 remain open (see M3 security review v2.0) |
