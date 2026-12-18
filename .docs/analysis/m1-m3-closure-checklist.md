# Device Manager — M1..M3 Closure Checklist

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | Consolidated checklist of what remains to close M1, M2 and M3 |
| Version | 1.2 |
| Date | 2026-12-18 |
| Author | Krol (Software Analyst) |
| Source | implementation plan v1.6, M1/M2/M3 evidence, Suurbier M3 security review, Gate P closure plan, live deployment checks |
| Status | M1 and M2 closed for test-broker/test-lab; M3 implementation/deployment complete; QA/co-acceptance and production blockers below remain open |

## 1. Milestone status summary

| Milestone | Test-broker/test-lab status | Remaining before production / v1 real devices |
|-----------|-----------------------------|----------------------------------------------|
| M1 — foundation, enrollment, state | **Closed**; 142+ tests descendants green, live E2E verified; acceptance recorded | Hardware Q2 decision, Gate P broker isolation, real device test |
| M2 — channels, commands, frontend | **Closed** (test-broker/test-lab) by acceptance note v1.1 and plan v1.6 | Real actuators/telemetry NO-GO until Gate P + production hardening |
| M3 — rollups, dashboards, auth/token, ops, soak | **Implemented and deployed**; application controls verified, zero-login console accepted test-lab only; closure items below | Gate P + M3-SEC-09 zero-login production access control + M3-SEC findings fixes, QA/sign-off, real device validation |

M1 and M2 have no remaining test-lab items. The open checklist is concentrated
in M3 test-lab closure (QA and Cruyff co-acceptance) and production/v1 blockers.
Milestone numbering starts at M1: there is no separate Milestone 0.

Note: the implementation plan lives in `.docs/analysis/implementation-plan.md`
(v1.6); the stale root copy was removed in commit `2184f01` and all README /
AGENTS / analysis references point to the `.docs/analysis/` copy.

## 2. M3 test-lab closure — remaining now

- [x] **Host Grafana overview refresh (owner: Cruyff, support Neeskens).**
  Done 2026-12-17 20:01 UTC: `/opt/magicbox/stacks/observability/grafana-dashboards/overview.json`
  matches the repository (`f8df6cf`/`a23dfd1`); live Grafana checks pass 23/23
  SQL panels (`dm-overview` 11/11, `dm-messages` 6/6, `dm-commands` 6/6)
  against the provisioned datasource/read-only role.
- [x] **Grafana resource reconciliation (owner: Neeskens/Cruyff).** Verified
  live: single provisioned datasource `device-manager-postgres` (uid, health
  200) plus Loki, one folder `Device Manager`, three dashboards (`dm-overview`,
  `dm-messages`, `dm-commands`), no leftover API-created duplicates; read-only
  role write rejected (`ReadOnlySqlTransaction`).
- [ ] **M3 QA verdict (owner: Jongbloed).** Run/report PASS/FAIL per M3 exit
  criteria on the final deployed commit: no HTTP Basic/login challenge, CSRF and
  same-origin checks, health, token missing/invalid/rotation, rate/body limits,
  headers, DLQ/requeue, explicit retry, rollups/retention, 50-device soak,
  dashboards, cleanup; record verdict in M3 evidence.
- [ ] **Cruyff M3 co-acceptance (owner: Cruyff).** Co-sign
  `.docs/analysis/m3-acceptance-note.md` v1.2 for test-broker/test-lab scope
  (Gate P open, NO-GO real devices/production; M3-SEC-01/04/06 fixed and
  deployed; zero-login LAN risk M3-SEC-09 accepted only for trusted test lab;
  remaining time-bound test-lab acceptance for M3-SEC-02/05/07 and residual
  M3-SEC-08; LAN-only condition and router forwarding check).
- [x] **Credential rotation F-03 (owner: Neeskens/Cruyff).** Done 2026-12-17
  by Neeskens: rotated all six test broker/management users (`magicbox`,
  `dm-enroll`, `dm-test-device`, `dm-smoke`, `dm-server`, `dm-worker`);
  updated vault, Portainer stack envs and 0600 local env files; old/wrong
  credentials rejected, new MQTT credentials connect, live fake-device
  enroll/command succeeded, queues have 1 consumer. No secrets in repo/docs/chat.
- [x] **Final evidence and plan alignment (owner: Krol/Michels/Neeskens).**
  Done 2026-12-18: implementation plan moved to
  `.docs/analysis/implementation-plan.md` (v1.6), root copy removed, references
  updated, and M1/M2/M3 checkboxes reconciled (M1 10/10, M2 10/10; only Gate P,
  M3-SEC-08 and final sign-off remain open in M3). M3 evidence records deployed
  hardening and live checks: CSRF missing header 403 / cross-origin 403,
  chunked 70 KB POST 413 and small chunked 200, HTTP Basic absent, `/health`
  200. Jongbloed QA verdict, Cruyff co-acceptance and v1 release note remain
  tracked in their own checklist items.
- [x] **Live state/cleanup check (owner: Neeskens/QA).** Verified 2026-12-17:
  deployed image `magicbox.local:5000/device-manager:fb5e02d7b5a3` matched
  `fb5e02d`, Jenkins #22 SUCCESS, migration `0003_m3_ops` applied, no
  soak/test state or secrets. Re-verified 2026-12-18 after catalog/live smoke:
  live catalog is the intended fixture set (3 hardware ESP8266/MOCK/RPI_PICO,
  3 firmware ESP826/MOCK01/RPICO1), 2 registry devices (Device test MOCK,
  Banco prova C bare-metal), 1 simulator virtual device, and temporary CRUD
  rows were deleted; bundle `index-CAEaRSed.js`, `/health` 200.

## 3. M3 production/v1 real-device blockers — NO-GO until closed

- [ ] **Gate P broker isolation (owners: Neeskens/Cruyff, verification Suurbier).**
  Implement `gate-p-closure-plan.md`: per-device RabbitMQ/MQTT users and topic
  permissions on own `up/`, `down/`, reply topics; per-hardware-UID enrollment
  identity; remove/rotate shared `dm-enroll`/`dm-test-device`/`dm-smoke` for
  production; provision/revoke procedure in vault/runbook; run the verification
  matrix with two distinct test identities and record PASS evidence; record
  TLS/mTLS decision and test if mTLS is claimed. Real devices/actuators/real
  telemetry remain NO-GO until this passes.
- [x] **M3-SEC-01 CSRF hardening (owner: Rep).** Done and live verified
  2026-12-18 behind Kong (deployed in `08963c8`/`20e24ee`, bundle
  `index-CAEaRSed.js`): same-origin `Origin`/`Sec-Fetch-Site` plus required
  `X-Device-Manager-CSRF` header on unsafe methods are always active; missing
  header -> `403 csrf_validation_failed`, cross-origin -> `403
  cross_origin_rejected`, same-origin write with header -> `200`. Tests cover
  cross-site/missing/wrong header and bodyless mutations. Production origin
  isolation is tracked separately in M3-SEC-02.
- [ ] **M3-SEC-02 origin isolation (owners: Neeskens/Cruyff).** Dedicated
  origin/subdomain or gateway isolation for Device Manager before production, or
  explicitly accepted trusted-origin separation; verify the trusted-origin
  assumption and same-origin app isolation before real devices/production. With
  zero-login active, any same-origin MagicBox app can call the API (no Basic
  credential needed); accepted only while all apps are trusted lab apps.
- [x] **M3-SEC-04 chunked body cap (owner: Rep, optionally Kong).** Done and
  live verified 2026-12-18: ASGI `RequestBodyLimitMiddleware` buffers at most
  64 KiB for declared and chunked requests before replaying; live chunked
  70 KB POST to `/api/v1/ops/dlq/requeue` returns `413 payload_too_large`
  («Request body exceeds the maximum allowed size of 65536 bytes.»), while a
  small chunked POST returns `200 {"requeued":0}`. Automated tests cover
  oversized chunked 413 and small chunked replay.
- [ ] **M3-SEC-05 rate-limit ordering/enrollment (owner: Rep, after Gate P).**
  Partially implemented in `a77b27a`: valid-token verification before charging
  the device bucket, enrollment per-UID/global limits, bounded O(1) bucket
  eviction. App-level ordering/enrollment limits are deployed and covered by
  tests. **Residual M3-SEC-08:** invalid/missing-token uplinks bypass the
  limiter and still write rejected rows for known devices, allowing unbounded
  DB/log growth via broker write access; add a separate bad-token/per-source or
  global limiter before DB persistence with a flood test. Per-device broker ACL
  remains Gate P.
- [x] **M3-SEC-06 operator audit (owner: Rep).** Done at app level and
  deployed in the live image: actor logged for command create/retry,
  disable/enable, token rotation and DLQ requeue (fixed `operator` label or
  trusted gateway header; client `X-Operator-Id` ignored). Single-user fixed
  actor and per-user RBAC remain documented v1 limitations.
- [ ] **M3-SEC-07 Grafana/PostgreSQL TLS (owner: Cruyff/Neeskens).** Keep
  read-only role verified (live `dm_grafana_ro` and 23/23 panels recorded); use
  PostgreSQL TLS (`require`/`verify-full`) if Grafana/PostgreSQL leave the
  host-local network; no secrets in dashboards.
- [ ] **M3-SEC-08 invalid-token flood limit (owner: Rep, production).** New
  finding from post-review verification of `a77b27a`: missing/wrong device
  tokens skip the rate limiter and can still create unbounded rejected message
  rows for a known device; add a bounded bad-token/global limiter charged before
  DB persistence with a regression test. Accepted only in trusted test lab for
  now; fix before real devices/production (see `m3-security-review.md`).
- [ ] **M3-SEC-09 zero-login console/API access control (owners: Neeskens/Cruyff,
  verification Suurbier).** HTTP Basic removed/banned by owner directive; the
  app has no operator authentication and `/api/v1/**` is reachable without
  credentials (CSRF header/Origin checks are browser cross-site controls, not
  authentication). Accepted only for trusted single-user LAN test lab; before
  real devices/production add edge access control (IP/MAC allowlist, VPN,
  reverse-proxy auth or Kong SSO) or in-app SPA login (never Basic), or record
  explicit owner production risk acceptance; verify live.
- [ ] **Hardware/real-device validation (owner: Cruyff/QA).** Resolve Q2
  (Pico W/module/real hardware presence); validate real TLS/MQTT client with
  per-device credentials and token verification; confirm Q4/Q9 closure.
- [ ] **Final v1 release docs/sign-off (owners: Krol/Suurbier/Cruyff).** Update
  final analysis Q status, ADR registry/status, operations runbook per-device
  onboarding/credential rotation, known limitations; Suurbier production
  security sign-off, QA verdict and owner release approval.

## 4. Per-story M3 status (for plan update after closure)

| Story | Status now | Note |
|-------|------------|------|
| M3-US-01 rollups/retention | Done | 155 tests, live rollups populated |
| M3-US-02 Grafana dashboards | Done | Provisioning reconciled; host refreshed; 23/23 live SQL queries pass; datasource health 200; no duplicates |
| M3-US-03 logs/health/visibility | Done (evidence) | Health/readiness, runbook/tests and Loki/Alloy live logs for API and worker verified |
| M3-US-04 broker security/token identity | Partial — Gate P open | Device token verification/rotation done; console is zero-login (M3-SEC-09 production blocker); per-device broker ACL/mTLS remains Gate P; real/prod NO-GO |
| M3-US-05 guardrails/rate limits | Partial | App limits/rate/body cap deployed and live verified (chunked 413, small chunked 200); enrollment/bucket ordering tested and deployed; **M3-SEC-08 invalid-token flood bypass residual** tracked for production |
| M3-US-06 DLQ/retry | Done | Automated + live DLQ/requeue and explicit retry verified |
| M3-US-07 performance/soak | Done (test-lab) | Live 50-device soak 450 messages/0 errors; local benchmark; deployed LAN latency/dashboard timing gaps documented |
| M3-US-08 metrics/alerts | Deferred by decision | Could requirement; ADR-0004 records no Prometheus/alerts for v1 |
| M3-US-09 v1 release readiness | Open until closure items above | CI/deploy/runbook/docs present; QA/security/owner sign-off and release note pending |

## 5. What Krol implemented in this checklist update

- [x] Added this consolidated M1..M3 closure checklist.
- [x] Added `.docs/analysis/m3-acceptance-note.md` v1.0 recording Krol's
  test-lab-scope acceptance and conditions; Cruyff co-signature tracked above.
- [x] Updated `.docs/analysis/performance-report.md` with the deployed 50-device
  soak numbers and honest remaining NFR measurement gaps.
- [x] Updated `.docs/analysis/implementation-plan.md` (moved from the
  repository root in v1.5; current v1.6) per-story checkboxes for stories whose
  deliverables/evidence are complete now; M1-US-01..10 checked, M2 complete,
  remaining M3 stories stay open with explicit Gate P / M3-SEC-08 / final
  sign-off notes per section 4.

No application code, infrastructure, secrets or production scope were changed
by Krol.

## 6. Verification and reconciliation (Rep, 2026-12-18; security audit added by Suurbier)

- [x] Plan location verified on `origin/main`: only
  `.docs/analysis/implementation-plan.md` exists (v1.6); no root
  `implementation-plan.md`; README, AGENTS and analysis references updated.
- [x] Milestones reconciled: there is no separate M0; M1 10/10 and M2 10/10 are
  checked; M3 has 6/9 checked and exactly 3 open stories with reasons (Gate P,
  M3-SEC-08, final sign-off).
- [x] Deployed hardening verified live: CSRF missing header 403 and cross-origin
  403, chunked 70 KB POST 413, small chunked POST 200, no HTTP Basic challenge,
  `/health` 200; M3-SEC-01/04/06 marked done above, while Gate P, M3-SEC-02,
  M3-SEC-05 residual M3-SEC-08, M3-SEC-07 TLS, QA/co-acceptance and final release
  sign-off remain genuinely open.
- [x] Live catalog/device cleanup re-checked: 3 hardware, 3 firmware, 2 registry
  devices, no temporary CRUD rows; bundle `index-CAEaRSed.js`.
- [x] Security review audit (Suurbier, 2026-12-18): verified live zero-login
  (`/health` 200, `/api/v1/devices` 200 without `WWW-Authenticate`, stale Basic
  header ignored), CSRF missing-header 403, cross-origin 403 and chunked 70 KB
  413; 22 targeted security tests green on current `origin/main`; rewrote
  `m3-security-review.md` v2.0 for the zero-login posture and added open
  production blocker M3-SEC-09.
