# Device Manager — M3 Acceptance Note (Test-Lab Scope)

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | M3 acceptance note and explicit residual-risk decision |
| Version | 1.0 |
| Date | 2026-12-17 |
| Author | Krol (Software Analyst) |
| Recipients | Cruyff, Neeskens, Rep, Suurbier, Jongbloed, Michels |
| Code under acceptance | `0c45516` plus deploy/CI/docs `eae9736`, `c807127`, `a23dfd1`, `fb5e02d` |
| Status | **Krol accepts M3 application scope for test-broker/test-lab only; Cruyff co-acceptance and closure checklist required; NOT production-ready** |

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

Independently checked by Krol on 2026-12-17 against the repository and live
service:

- **Tests/lint:** 155 Python tests green, `ruff check`/`format` clean; 9
  frontend tests green, lint/typecheck green. Evidence:
  [`.docs/m3-test-evidence.md`](../m3-test-evidence.md).
- **Authentication (F-10/M2-SEC-01 closed):** unauthenticated `/`,
  `/api/v1/**`, `/docs`, `/redoc`, `/openapi.json`, `/api/v1/ops/dlq` return
  `401` RFC 7807 with `WWW-Authenticate`; `/health*` remain public; `/health`
  reports `auth.enabled: true`; authenticated requests return `200`.
- **Operator identity:** `issued_by` comes from the Basic principal; spoofed
  `X-Operator-Id` is ignored. Single shared Basic user `operator` is a label,
  not per-user identity (RBAC out of v1).
- **Device token and rotation:** SHA-256 storage, constant-time verification on
  non-enroll uplinks, plaintext returned once at rotation with
  `Cache-Control: no-store`, old token invalidated immediately; tokens absent
  from logs/API/DB.
- **Limits and headers:** CSP/nosniff/frame-deny/referrer/permissions headers
  live; 64 KiB write-body cap rejects declared oversized bodies with `413
  payload_too_large`; per-device ingest rate limit, bounded prefetch, 16 KiB
  normal / 64 KiB enrollment payload limits; bounded command dispatcher retry
  (M2-SEC-04 mitigated).
- **Operations:** authenticated DLQ inspect/requeue (no bodies, capped batch)
  and explicit command retry with `retry_of_id`; structured logs/health/runbook.
- **Deployment/evidence:** Jenkins builds #20–#22 SUCCESS; deployed image
  behind Kong healthy; migration `0003_m3_ops` applied; live smoke, token
  rotation, DLQ/retry and 50-device soak recorded in M3 evidence and summarized
  in the closure checklist.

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

| Finding | Temporary test-lab decision | Production requirement |
|---------|-----------------------------|------------------------|
| M3-SEC-01 (CSRF on bodyless POST with Basic browser cache) | Accepted for trusted LAN test operator; no untrusted web origins used against the console | Same-origin `Origin`/`Sec-Fetch-Site` validation and/or CSRF token/header on unsafe methods, tested |
| M3-SEC-02 (all MagicBox apps share origin) | Accepted while all apps are trusted lab apps and operator uses a dedicated browser context | Dedicated origin/subdomain or gateway isolation before real devices/production |
| M3-SEC-04 (body cap only checks `Content-Length`) | Accepted for lab; declared oversized bodies pass 413, chunked bypass remains known | Streaming/ASGI or Kong body limit including chunked requests, with test |
| M3-SEC-05 (rate limit ordering and enrollment flood) | Accepted for test broker; shared credential attack surface is part of Gate P | Per-device broker ACL + enrollment/per-identity limits |
| M3-SEC-06 (no actor in rotate/disable/DLQ audit logs) | Accepted for single-operator test lab | Principal in audit logs for all mutations; per-user/RBAC later |
| M3-SEC-07 (Grafana PostgreSQL `sslmode: disable` inside Docker network) | Accepted on host-local Docker network; read-only role verified live (`ReadOnlySqlTransaction` on write) | PostgreSQL TLS if separated; keep read-only role verified |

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
5. `.docs/m3-test-evidence.md` and `.docs/analysis/implementation-plan.md` updated with final
   deployed commit/build, QA/security/acceptance outcomes and cleanup status.

## 6. Sign-off

| Role | Name | Decision |
|------|------|----------|
| Software Analyst | Krol | Accepted M3 application scope for test-lab only, conditions in sections 3–5 |
| MagicBox Owner | Cruyff | Co-acceptance required (test-broker/test-lab only; pending/recorded in channel) |
| Security Expert | Suurbier | Application controls verified; not signed for production while Gate P open (per M3 security review) |
