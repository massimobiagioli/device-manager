# Device Manager — M1..M3 Closure Checklist

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | Consolidated checklist of what remains to close M1, M2 and M3 |
| Version | 1.0 |
| Date | 2026-12-17 |
| Author | Krol (Software Analyst) |
| Source | implementation plan v1.2, M1/M2/M3 evidence, Suurbier M3 security review, Gate P closure plan, live deployment checks |
| Status | M1 and M2 closed for test-broker/test-lab; M3 implementation/deployment complete, closure checklist open below |

## 1. Milestone status summary

| Milestone | Test-broker/test-lab status | Remaining before production / v1 real devices |
|-----------|-----------------------------|----------------------------------------------|
| M1 — foundation, enrollment, state | **Closed**; 142+ tests descendants green, live E2E verified; acceptance recorded | Hardware Q2 decision, Gate P broker isolation, real device test |
| M2 — channels, commands, frontend | **Closed** (test-broker/test-lab) by acceptance note v1.1 and plan v1.2 | Real actuators/telemetry NO-GO until Gate P + production hardening |
| M3 — rollups, dashboards, auth/token, ops, soak | **Implemented and deployed**; application security verified; test-lab acceptance signed by Krol; closure items below | Gate P + M3-SEC findings fixes, QA/sign-off, real device validation |

M1 and M2 have no remaining test-lab items. The open checklist is concentrated
in M3 test-lab closure and production/v1 blockers.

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
  criteria on the final deployed commit: auth 401/200, health, token
  missing/invalid/rotation, rate/body limits, headers, DLQ/requeue, explicit
  retry, rollups/retention, 50-device soak, dashboards, cleanup; record verdict
  in M3 evidence.
- [ ] **Cruyff M3 co-acceptance (owner: Cruyff).** Co-sign
  `.docs/analysis/m3-acceptance-note.md` v1.0 for test-broker/test-lab scope
  (Gate P open, NO-GO real devices/production, M3-SEC-01/02/04/05/06/07
  accepted time-bound; LAN-only condition and router forwarding check).
- [x] **Credential rotation F-03 (owner: Neeskens/Cruyff).** Done 2026-12-17
  by Neeskens: rotated all six test broker/management users (`magicbox`,
  `dm-enroll`, `dm-test-device`, `dm-smoke`, `dm-server`, `dm-worker`);
  updated vault, Portainer stack envs and 0600 local env files; old/wrong
  credentials rejected, new MQTT credentials connect, live fake-device
  enroll/command succeeded, queues have 1 consumer. No secrets in repo/docs/chat.
- [ ] **Final evidence and plan alignment (owner: Krol/Michels/Neeskens).**
  Progress: Neeskens updated `.docs/m3-test-evidence.md` with deployed commit,
  build, Grafana 23/23, Loki visibility, F-03 outcome and cleanup; pending
  push/Jenkins/deploy and live verification of local hardening `a77b27a`
  (CSRF/chunked/rate-limit/audit), Jongbloed QA verdict, Cruyff co-acceptance,
  final M3-US plan ticks and v1 release note.
- [x] **Live state/cleanup check (owner: Neeskens/QA).** Verified: deployed
  image `magicbox.local:5000/device-manager:fb5e02d7b5a3` matches code commit
  `fb5e02d` on `origin/main`, Jenkins #22 SUCCESS, migration `0003_m3_ops`
  applied, only fixture devices `fake-deploy-001` and `fake-m2-rep-001`
  remain, no soak/test device state or secrets left; docs update committed
  separately without Rep app-code edits.

## 3. M3 production/v1 real-device blockers — NO-GO until closed

- [ ] **Gate P broker isolation (owners: Neeskens/Cruyff, verification Suurbier).**
  Implement `gate-p-closure-plan.md`: per-device RabbitMQ/MQTT users and topic
  permissions on own `up/`, `down/`, reply topics; per-hardware-UID enrollment
  identity; remove/rotate shared `dm-enroll`/`dm-test-device`/`dm-smoke` for
  production; provision/revoke procedure in vault/runbook; run the verification
  matrix with two distinct test identities and record PASS evidence; record
  TLS/mTLS decision and test if mTLS is claimed. Real devices/actuators/real
  telemetry remain NO-GO until this passes.
- [ ] **M3-SEC-01 CSRF hardening (owner: Rep).** Implemented at app level in
  local commit `a77b27a` (same-origin `Origin`/`Sec-Fetch-Site` + required
  `X-Device-Manager-CSRF` header on unsafe methods; console updated; tests for
  cross-site/missing/wrong header/bodyless mutations; 161 Python + 10 frontend
  tests green, ruff clean). Pending push/Jenkins/deploy and live behind-Kong
  verification (authenticated browser/CLI write + cross-origin rejection).
- [ ] **M3-SEC-02 origin isolation (owners: Neeskens/Cruyff).** Dedicated
  origin/subdomain or gateway isolation for Device Manager before production, or
  explicitly accepted trusted-origin separation; test Basic credential scope.
- [ ] **M3-SEC-04 chunked body cap (owner: Rep, optionally Kong).** Implemented
  at app level in `a77b27a` (ASGI `RequestBodyLimitMiddleware` buffers at most
  64 KiB for declared and chunked requests; oversized chunked returns 413;
  small chunked replay tested). Pending push/deploy and live verification.
- [ ] **M3-SEC-05 rate-limit ordering/enrollment (owner: Rep, after Gate P).**
  Partially implemented in `a77b27a`: valid-token verification before charging
  the device bucket, enrollment per-UID/global limits, bounded O(1) bucket
  eviction. **Residual M3-SEC-08:** invalid/missing-token uplinks bypass the
  limiter and still write rejected rows for known devices, allowing unbounded
  DB/log growth via broker write access; add a separate bad-token/per-source or
  global limiter before DB persistence with a flood test. Per-device broker ACL
  remains Gate P.
- [ ] **M3-SEC-06 operator audit (owner: Rep).** Implemented at app level in
  `a77b27a`: actor logged for command create/retry, disable/enable, token
  rotation and DLQ requeue (Basic and gateway-header modes tested). Pending
  push/deploy/live log verification; single shared operator + per-user RBAC
  remains a documented v1 limitation.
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
| M3-US-04 broker security/token identity | Partial — Gate P open | App-layer auth/token/rotation done; per-device broker ACL/mTLS remains Gate P; real/prod NO-GO |
| M3-US-05 guardrails/rate limits | Partial | App limits/rate/body cap verified; streaming body cap and enrollment/bucket ordering fixed locally in `a77b27a` (pending deploy); **M3-SEC-08 invalid-token flood bypass residual** tracked for production |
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
- [x] Updated `.docs/analysis/implementation-plan.md` (v1.5, moved from the
  repository root) per-story checkboxes for stories whose deliverables/evidence
  are complete now; M1-US-01..10 checked, M2 complete, remaining M3 stories
  stay open with explicit Gate P / M3-SEC-08 / final sign-off notes per
  section 4.

No application code, infrastructure, secrets or production scope were changed
by Krol.
