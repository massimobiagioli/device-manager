# Device Manager — Implementation Plan

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | Implementation plan |
| Version | 1.6 |
| Date | 2026-12-18 |
| Author | Krol (Software Analyst) |
| Source | [Functional and technical analysis](functional-technical-analysis.md) |
| Status | Active plan — M1 and M2 closed for test-broker/test-lab; M3 implemented and Krol-accepted for test-lab with production blockers open |

> Change note (v1.1): added the responsive React + TypeScript + Vite frontend
> in `frontend/`, built into the service image and served by FastAPI, as part of
> Milestone 2.
>
> Change note (v1.2): Milestone 2 marked complete for the accepted test-broker/
> test-lab scope only (see `.docs/analysis/m2-acceptance-note.md`); real devices
> and production remain NO-GO until M3 security/Gate P closure.
>
> Change note (v1.3): M3 stories with complete deliverables/evidence marked
> complete (US-01, US-06, US-07, US-08 deferred decision); open M3 items and
> production blockers tracked in `.docs/analysis/m1-m3-closure-checklist.md`.
>
> Change note (v1.4): Grafana provisioning/host refresh verified live (23/23
> panel queries, no duplicate resources) and Loki/Alloy logs verified for API
> and worker, so M3-US-02 and M3-US-03 are marked complete; remaining M3
> closure/sign-off and production blockers stay tracked in the checklist.
>
> Change note (v1.5): moved the plan from the repository root to
> `.docs/analysis/implementation-plan.md` to follow the documentation layout;
> updated README/AGENTS and cross-references. Reconciled the checklist against
> test-lab evidence: M1-US-01..10 now checked (M1 closed for test-lab); M2
> remains complete; M3-US-04, M3-US-05 and M3-US-09 stay open with explicit
> status notes for Gate P, M3-SEC-08 and final sign-offs. Production/real
> devices remain NO-GO.
>
> Change note (v1.6): verified the documentation layout and milestone
> reconciliation after owner review: the plan exists only at
> `.docs/analysis/implementation-plan.md` (no root copy), README/AGENTS and
> cross-references point there, there is no separate Milestone 0, M1 and M2 are
> fully checked, and M3 stays open only for Gate P (M3-US-04), M3-SEC-08
> (M3-US-05) and final sign-off (M3-US-09). Closure checklist and M3 security
> review updated with deployed/live evidence for M3-SEC-01/04/06.

## How to use this plan

- Each milestone is a **checklist of user stories**; tick a story only when all
  its **deliverables** exist and are verified (code, tests, docs and evidence).
- Deliverables are the definition of done for the story. They are proposals for
  file paths; Rep may adjust names inside the repository while keeping the
  substance.
- Requirement references (`FR-xx`) point to section 5 of the functional and
  technical analysis.
- Work is ordered by milestone: finish Milestone 1 before starting Milestone 2.
  If an open question from analysis section 19 blocks a story, resolve it first
  or record the assumption in the story.
- Milestone numbering: **M1 is the first milestone**; this plan has no separate
  Milestone 0.

| Milestone | Status (2026-12-18) |
|-----------|---------------------|
| M1 — foundation, enrollment, state | Complete and accepted for test-broker/test-lab |
| M2 — channels, commands, frontend | Complete and accepted for test-broker/test-lab |
| M3 — dashboards, security, ops | Implemented/deployed and accepted by Krol for test-lab; open items: M3-US-04 (Gate P), M3-US-05 (M3-SEC-08), M3-US-09 (final sign-off). Production NO-GO |

---

## Milestone 1 — Foundation, enrollment and device state

**Goal:** a real device (or fake-device) can enroll over MQTT with a valid
RobotFile, re-register after a firmware change, send heartbeats, appear in the
registry and be read through the API, with every uplink going through a durable
queue.

**Exit criteria:** fake-device enrolls on the test broker and appears in the
API; an invalid RobotFile is rejected without creating a device; a duplicate
message is processed once; online → offline transition is observed; all tests
are green in CI.

**Status (2026-12-18):** complete and accepted for the test-broker/test-lab scope. Real devices/production remain NO-GO until Gate P closure.

- [x] **M1-US-01 — MQTT broker decision and spike** `(FR-06, NFR-SEC-1)`
  - **Story:** As the team, I want the MQTT entry point validated by a
    time-boxed spike so that implementation starts on a proven path to the queue.
  - **Deliverables:**
    - Spike report `.docs/analysis/mqtt-spike.md` covering the RabbitMQ MQTT
      plugin versus Mosquitto: topic routing into `dm.ingest`, QoS 1, durable
      bindings, persistence across restart, TLS and ACL support.
    - ADR-0005 updated with the chosen option and consequences.
    - Infra notes for the broker listener, TLS certificate and firewall port
      (Neeskens), with no secrets in the repository.
    - Smoke test / documented command showing a test MQTT message landing in
      the `dm.ingest` queue.

- [x] **M1-US-02 — Service skeleton, modules and persistence** `(FR-01, FR-07)`
  - **Story:** As a developer, I want the modular monolith skeleton, settings
    and database migrations so that each feature has a clear home.
  - **Deliverables:**
    - Package layout for the modules: `descriptor`, `registry`, `state`,
      `channels`, `commands`, `stats`, `api`, plus worker and API entry points
      from one image.
    - Environment-based configuration (database, broker, queue names, limits)
      with `.env.example` containing no secrets.
    - Database migrations for `devices`, `device_credentials`, `robotfiles`,
      `messages` and state/command tables as needed by Milestone 1.
    - `/health` checking database and queue connectivity; worker liveness signal.
    - `/health` and startup unit tests, ruff and pytest green in CI.

- [x] **M1-US-03 — RobotFile v1 parser and validator** `(FR-02)`
  - **Story:** As a device developer, I want my RobotFile validated with clear
    errors so that invalid descriptors never enter the registry.
  - **Deliverables:**
    - Parser/validator implementing analysis section 7.3: schema version, SemVer,
      hardware enum, channel/field rules, command rules, size limit, safe YAML
      loading, unknown-key rejection, duplicate-key rejection.
    - Canonical SHA-256 content hash and error object with `code`, `message`,
      `path`.
    - Unit test matrix with one fixture per invalid rule plus the valid example
      (`tests/fixtures/robotfiles/`).
    - Reference example `examples/robotfile.example.yaml` matching the analysis.

- [x] **M1-US-04 — Lazy enrollment over MQTT** `(FR-01, FR-02, FR-12, US-01)`
  - **Story:** As a device, I want to enroll on first boot with `hardware_uid`
    and a RobotFile so that the platform knows me without manual setup.
  - **Deliverables:**
    - Handler for `dm/v1/enroll`: validates envelope and RobotFile, creates
      device, first descriptor, token hash and state in one transaction.
    - Reply on `dm/v1/enroll/{hardware_uid}/reply` with `device_id` and one-time
      token, or `rejected` with error; `already_enrolled` handled without
      issuing a new token.
    - Idempotency by `message_id` (duplicate enroll yields one device).
    - Unit tests for valid, invalid, duplicate and already-enrolled cases; no
      partial rows on rejection; token stored hashed only.
    - Integration test with fake-device enrolling against the test broker.

- [x] **M1-US-05 — Re-registration and descriptor versioning** `(FR-03, US-02)`
  - **Story:** As a device with new firmware, I want to re-register so that the
      server knows my new capabilities while keeping history.
  - **Deliverables:**
    - Handler for `dm/v1/{device_id}/up/register`; stores a new immutable
      `robotfiles` row only when the content hash changes; updates
      `firmware_version` and `active_descriptor_id`.
    - Ack on `dm/v1/{device_id}/down/register-ack` with status and descriptor id.
    - Idempotent behavior when the hash is unchanged; warning logged on firmware
      downgrade.
    - Tests for new descriptor, same hash, downgrade and rejected descriptor.

- [x] **M1-US-06 — Heartbeat and online/offline state** `(FR-04, FR-14, US-03)`
  - **Story:** As an operator, I want online/offline state derived from
    heartbeats so that the fleet view is trustworthy.
  - **Deliverables:**
    - Heartbeat handler on `up/heartbeat` updating `last_seen_at` and
      `last_heartbeat_at`; any valid authenticated message updates last contact.
    - Online threshold `max(2 × heartbeat_interval_s, 60 s)` computed from the
      active descriptor.
    - Offline sweep with configurable interval and transition logs.
    - Unit tests at the threshold boundary; integration test offline → online.

- [x] **M1-US-07 — Durable ingest queue with idempotency, retries and DLQ**
  `(FR-06, NFR-REL-1..4)`
  - **Story:** As an operator, I want uplink messages processed reliably and
    poison messages isolated so that one bad message cannot stall ingestion.
  - **Deliverables:**
    - Worker consumer on `dm.ingest` with manual ack after commit, bounded
      prefetch, retry with backoff and DLQ after 3 attempts.
    - Dedupe unique `(device_id, message_id)`; validation failures acknowledged
      as rejected with logs, never looped.
    - Queue/exchange/binding declarations for ingest and DLQ; short topology note
      in the README or operational doc.
    - Tests: duplicate message processed once; transient failure retried; poison
      message lands in `dm.ingest.dlq`; ack only after DB commit.

- [x] **M1-US-08 — Device read API** `(FR-07, US-01, US-03)`
  - **Story:** As an operator, I want to list and inspect devices, descriptors
    and recent messages so that I can troubleshoot enrollment and state.
  - **Deliverables:**
    - Endpoints: `GET /api/v1/devices` (filters and pagination),
      `GET /api/v1/devices/{id}`, `GET /api/v1/devices/{id}/descriptors`,
      `GET /api/v1/devices/{id}/messages`; RFC 7807 error responses.
    - State fields (`online`, `last_seen_at`, hardware, firmware, descriptor
      version) exposed in list and detail.
    - FastAPI OpenAPI docs available; route and auth follow the MagicBox Kong
      pattern.
    - API tests with a test database.

- [x] **M1-US-09 — Fake-device foundation** `(FR-11, US-07)`
  - **Story:** As QA, I want a fake-device that enrolls, re-registers and sends
    heartbeats so that device lifecycle is testable without hardware.
  - **Deliverables:**
    - Fake-device CLI that reads a RobotFile, enrolls, stores test state in a
      local state file, sends heartbeats and supports re-registration.
    - Guard that refuses a non-test broker without an explicit test flag and
      non-production credentials; no secrets committed.
    - Scenarios `normal` (enroll + run), `offline` (stop heartbeats), and
      `invalid-robotfile`.
    - Integration test in CI: enroll → visible in API → offline transition.

- [x] **M1-US-10 — Milestone 1 acceptance review**
  - **Story:** As the product owner, I want Milestone 1 demonstrated end to end
    so that we can safely build channels and commands on it.
  - **Deliverables:**
    - Passing CI pipeline and deployed service healthy at
      `https://magicbox.local/device-manager/health`.
    - Demo script or test run showing all Milestone 1 exit criteria.
    - Short acceptance note (what works, gaps, decisions) linked in the channel.
    - Updated analysis/ADR status where decisions changed.

---

## Milestone 2 — Channels, commands and end-to-end device control

**Goal:** devices publish validated data on RobotFile channels; the operator can
send declared commands and track their full lifecycle through ack, result and
timeout; the fake-device covers normal and failure scenarios.

**Exit criteria:** channel data is validated and stored; a command completes end
to end through the fake-device; timeout, failure, offline/disabled rejection and
duplicate command execution are verified; the responsive frontend is served by
FastAPI through Kong; end-to-end suite is green in CI.

**Status (2026-12-18):** complete and accepted for the test-broker/test-lab scope (M2 acceptance note v1.1). Real devices/production remain NO-GO.

- [x] **M2-US-01 — Channel ingestion with descriptor validation**
  `(FR-05, US-04)`
  - **Story:** As a developer, I want device data on declared channels validated
    against the RobotFile so that bad firmware cannot pollute the store.
  - **Deliverables:**
    - Handler for `dm/v1/{device_id}/up/channel/{channel}`: rejects undeclared
      channels and invalid fields (missing required, wrong type, min/max,
      max_length, extra fields).
    - Persists accepted messages with outcome `ok`, rejected ones as `rejected`
      with reason; none count as valid traffic.
    - Updates `last_seen_at` on authenticated messages and rejects payloads over
      the size limit.
    - Tests for valid data on each field type, undeclared channel, missing/wrong
      fields, range violations and oversized payload.

- [x] **M2-US-02 — Channel simulation and lossy test in fake-device**
  `(FR-11, US-07)`
  - **Story:** As QA, I want the fake-device to send channel data and simulate
      losses so that ingestion validation is exercised end to end.
  - **Deliverables:**
    - Fake-device sends simulated values for every uplink channel at a
      configurable interval and supports manual `send <channel> <json>`.
    - Scenarios `lossy` (drop/delay messages) and `duplicate` (same `message_id`
      twice).
    - Integration test verifying valid data stored, invalid payload rejected and
      duplicate processed once.

- [x] **M2-US-03 — Command API with descriptor validation** `(FR-07, FR-09, US-05)`
  - **Story:** As an operator, I want to send a declared command with validated
    parameters so that only safe actions reach a device.
  - **Deliverables:**
    - `POST /api/v1/devices/{id}/commands` validating command name and params
      against the active descriptor; returns 202 with `command_id` and
      `expires_at`; 422 on invalid input, 409 on offline/disabled device.
    - Command persisted as `pending` with descriptor id, issuer and
      `expires_at = issued_at + timeout_s`.
    - `GET /api/v1/commands/{id}` and `GET /api/v1/devices/{id}/commands`;
      RFC 7807 errors.
    - API tests for valid command, unknown command, invalid params, offline
      device and disabled device.

- [x] **M2-US-04 — Command dispatch and lifecycle** `(FR-08, FR-09, US-05)`
  - **Story:** As an operator, I want commands published to the device and their
    outcome tracked so that I know what happened.
  - **Deliverables:**
    - Publisher consuming `dm.commands`, publishing on
      `dm/v1/{device_id}/down/command`, marking the command `sent`.
    - Handlers for `up/command-ack` and `up/command-result` driving the state
      machine: `pending → sent → acked → succeeded|failed`.
    - Command timeout sweep using `expires_at`; late result stored and flagged
      without overwriting the terminal timeout.
    - Tests for every transition, duplicate delivery, publish-after-crash
      assumption and late result.

- [x] **M2-US-05 — Device disable/enable and command guard** `(FR-14, FR-09, US-03)`
  - **Story:** As an operator, I want to disable a device so that it is excluded
    from the fleet and cannot receive commands.
  - **Deliverables:**
    - `PATCH /api/v1/devices/{id}` to disable/enable with validation.
    - Disabled device is never counted online; commands are rejected with 409;
      ingest policy for disabled devices documented and tested.
    - Tests for disable/enable transitions and command rejection.

- [x] **M2-US-06 — Fake-device command handling and failure scenarios**
  `(FR-11, US-05, US-07)`
  - **Story:** As QA, I want the fake-device to execute commands and simulate
    failures so that the command lifecycle can be verified without hardware.
  - **Deliverables:**
    - Command handler that dedupes by `command_id`, sends ack then result, and
      supports configurable delay, failure and silence.
    - Scenarios `command-fail`, `command-timeout`, `lossy`, `offline` and
      `duplicate`; deterministic seed for tests.
    - Integration tests: command success, device rejection, failed result,
      timeout with late result, duplicate command executed once.

- [x] **M2-US-07 — End-to-end acceptance suite** `(FR-06, FR-11, NFR-MAINT-1)`
  - **Story:** As the team, I want one repeatable end-to-end suite so that every
    merge proves the full chain still works.
  - **Deliverables:**
    - Scripted integration suite covering enroll → re-register → channel data →
      command → ack/result, plus failure/timeout paths, against the test broker,
      queue and database.
    - CI job (or documented test command) running the suite; no secrets in
      config.
    - Test report template / README section explaining how to run it locally.
    - QA verification note with PASS/FAIL per Milestone 2 exit criterion.

- [x] **M2-US-08 — Frontend scaffold and FastAPI serving** `(FR-20, US-08)`
  - **Story:** As an operator, I want a React + TypeScript + Vite app in
    `frontend/` served by FastAPI so that the UI ships with the single service
    image and works behind Kong.
  - **Deliverables:**
    - `frontend/` scaffold: React + TypeScript (strict) + Vite with router,
      typed API client, lint/type-check/test scripts and committed lockfile.
    - Vite `base` and router `basename` configurable (`/device-manager/` for the
      MagicBox image, `/` locally via build-time env, e.g. `VITE_BASE_PATH`).
    - Multi-stage Dockerfile: Node build stage runs `npm ci` + `npm run build`;
      runtime image copies `frontend/dist`; Node not present at runtime.
    - FastAPI serves the static build with `StaticFiles(html=True)` and SPA
      fallback after `/api`, `/health`, `/docs`, `/openapi.json`; missing assets
      return 404; no-cache for `index.html`.
    - Vite dev server proxy for `/api`; Jenkins runs frontend lint, type-check,
      tests and production build; tests for static serving and SPA fallback.

- [x] **M2-US-09 — Responsive device and command console** `(FR-21, FR-22, US-08)`
  - **Story:** As an operator, I want to monitor devices and send commands from
    desktop or phone so that I do not need API calls or raw database access.
  - **Deliverables:**
    - Device list with filters (status, hardware, firmware), pagination and
      online/offline/disabled badges; loading, empty and error states.
    - Device detail with state, active descriptor (channels, fields, commands),
      recent messages with channel filter, and command history.
    - Command form generated/validated from the active descriptor with typed
      inputs, field errors, confirmation for actuating commands, and status view
      (`pending → sent → acked → succeeded/failed/timeout`) with explicit retry
      when enabled.
    - Responsive layout from 360 px to desktop, keyboard navigation, labelled
      controls and accessible contrast; same-origin `/api/v1` calls; no secrets
      in the bundle (`VITE_*` is public).
    - Component tests, production build in CI, and a smoke test (manual or e2e)
      through `https://magicbox.local/device-manager/` covering list → detail →
      command and deep-link refresh.

- [x] **M2-US-10 — Milestone 2 acceptance review**
  - **Story:** As the product owner, I want Milestone 2 demonstrated end to end
    so that the platform can control devices safely.
  - **Deliverables:**
    - Deployed service healthy; CI green on main.
    - Demo script showing one command success and one timeout from API to
      fake-device, plus the responsive web UI working through Kong on mobile
      and desktop widths.
    - Acceptance note with residual risks and decisions.

---

## Milestone 3 — Dashboards, security and operations hardening

**Goal:** useful Grafana dashboards with correct day/month/year counts and fleet
state; hardened MQTT access and input guardrails; retention, DLQ operations,
performance evidence and a deployable v1.

**Exit criteria:** seeded data yields correct dashboard numbers; dashboards are
provisioned by deploy; TLS + ACL + token + rate/size limits verified; a soak run
at the agreed fleet size shows no message loss or duplicate effects; security
and QA sign-off recorded.

**Status (2026-12-18):** implementation complete and deployed for the test-lab scope; M3-US-04, M3-US-05 and M3-US-09 remain open for Gate P, M3-SEC-08 and final sign-off; M3-US-08 is deferred by ADR-0004. Production/real devices remain NO-GO.

- [x] **M3-US-01 — Hourly rollups, fleet samples and retention** `(FR-15, US-06)`
  - **Story:** As an operator, I want aggregated message and fleet statistics
    with retention so that day/month/year panels stay fast and accurate.
  - **Deliverables:**
    - Worker jobs computing `message_rollup_hourly` (last 2 hours recomputed
      every 5 minutes, idempotent upsert) and `fleet_samples_minute` /
      `fleet_rollup_hourly`.
    - Retention/pruning job with configurable defaults: raw messages 30 days,
      rollups 2 years, minute samples 14 days, commands 180 days.
    - Migrations/indexes for rollup tables; tests with a seeded dataset proving
      day/month/year sums match raw counts for a known window.

- [x] **M3-US-02 — Grafana dashboards provisioned from the repository**
  `(FR-10, US-06)`
  - **Story:** As an operator, I want Grafana dashboards for fleet, volume and
    command health so that I can see the platform state at a glance.
  - **Deliverables:**
    - Provisioned PostgreSQL datasource configuration (credentials only from
      environment/vault, no secrets in repo).
    - Dashboard JSON in `dashboards/`: `overview`, `messages`, `commands` with
      the panels listed in analysis section 13 (messages per day/month/year,
      online devices and trend, registrations, hardware/firmware mix, command
      outcomes and latency, DLQ/errors).
    - Provisioning wired into the deploy path and documented; queries use
      rollups for ranges over 48 h.
    - Verification with seeded data and screenshots/export evidence in the PR or
      acceptance note.

- [x] **M3-US-03 — Logs, health and operational visibility** `(FR-13, NFR-OBS-1..2)`
  - **Story:** As an operator, I want structured logs and clear health signals
    so that failures are diagnosable.
  - **Deliverables:**
    - JSON logs to stdout with `message_id`/`command_id` correlation; verified in
      Loki through Alloy.
    - Readiness/liveness endpoints reflecting database and queue state; worker
      heartbeat visible.
    - DLQ depth and rejected-message count exposed in fleet samples and on the
      overview dashboard.
    - Log queries and troubleshooting steps documented (README or runbook).

- [ ] **M3-US-04 — Broker security, TLS and device identity** — partial (Gate P open) `(FR-12, NFR-SEC-1..4)`
  - **Story:** As the security owner, I want authenticated, encrypted and
    topic-isolated device access so that one device cannot act for another.
  - **Deliverables:**
    - MQTT TLS listener with the MagicBox CA validated by a TLS test client or a
      real device; anonymous access disabled; ports restricted to the LAN.
    - Broker ACL verified: a device can publish only on its own `up/` topics and
      subscribe only to its own `down/` and reply topics.
    - Device token issued at enrollment, stored hashed, verified on ingest;
      enrollment credential provisioning and rotation documented (vault, no
      secrets in repo).
    - Token rotation / re-enrollment recovery flow implemented and tested.
    - Security checklist signed off by Suurbier; findings resolved or accepted.
  - **Status (2026-12-18):** partial — TLS listener, app-layer token verification/rotation and tests are done; per-device broker ACLs, shared-user removal and the Gate P verification matrix remain open. Production NO-GO.

- [ ] **M3-US-05 — Input guardrails and abuse limits** — partial (M3-SEC-08 open) `(FR-12, NFR-SEC-3)`
  - **Story:** As an operator, I want payload and rate limits so that a
    misbehaving device cannot exhaust the server.
  - **Deliverables:**
    - Enforced limits: 16 KiB normal payload, 64 KiB enroll/register, per-device
      ingest rate limit, bounded queue prefetch; values configurable.
    - Rejections logged and counted; no unbounded queue growth.
    - Tests for oversized payloads, burst rate and malformed JSON.
    - Configuration documented in README/runbook.
  - **Status (2026-12-18):** partial — payload/body limits, per-device rate limit, bounded prefetch and tests are done; the invalid/missing-token flood limiter (M3-SEC-08) remains open before production.

- [x] **M3-US-06 — DLQ operations and explicit command retry** `(FR-16, NFR-REL-4)`
  - **Story:** As an operator, I want to inspect/requeue dead letters and retry
    a failed command explicitly so that recovery does not need manual database
    edits.
  - **Deliverables:**
    - Documented DLQ inspection and requeue procedure (CLI or endpoint) with
      tests against a test queue.
    - Explicit command retry endpoint/action that creates a new `command_id`
      (never silent auto-retry), with audit trail.
    - Runbook note describing when to requeue versus fix firmware.

- [x] **M3-US-07 — Performance and soak validation** `(NFR-PERF-1..4, NFR-REL-1..3)`
  - **Story:** As the team, I want measured soak results at the target fleet
    size so that we know v1 meets its targets or which limits to set.
  - **Deliverables:**
    - Fake-device soak scenario (`--device-count`, `--interval`, duration) with
      deterministic seed and measurable message counts.
    - Performance report `.docs/analysis/performance-report.md`: latency p95,
      throughput, no message loss, no duplicate effects, dashboard query times
      for 30-day and yearly ranges; gaps against NFR targets stated honestly.
    - Any tuning changes documented (indexes, prefetch, batch size) with
      before/after numbers.

- [x] **M3-US-08 — Optional metrics and alerts** `(FR-17, NFR-OBS-3, Could)` — deferred by ADR-0004
  - **Story:** As an operator, I want metrics and alerts so that offline devices
    and growing DLQs are noticed without staring at dashboards.
  - **Deliverables:**
    - `/metrics` Prometheus endpoint (ingest rate, handler latency, queue lag,
      DLQ depth, command outcomes).
    - Grafana alert rules for device offline beyond threshold and DLQ growth;
      tested with a simulated condition.
    - Decision recorded (ADR update) if Prometheus is added to the stack;
      otherwise state why it is deferred.
  - **Status (2026-12-18):** deferred by ADR-0004 (Could requirement; no Prometheus/alerts in v1).

- [ ] **M3-US-09 — v1 release readiness** — open (final sign-off pending) `(NFR-MAINT-2, all Must FRs)`
  - **Story:** As the product owner, I want a clean, documented v1 deployment so
    that the team can operate it and start onboarding devices.
  - **Deliverables:**
    - Jenkins pipeline green on `main`, container healthy, Kong health check
      returning 200, migrations applied.
    - Operations runbook: onboarding a device, reading dashboards, disabling a
      device, rotating a token, handling DLQ and failed commands.
    - Final ADR registry and analysis status updated; known limitations listed.
    - QA PASS/FAIL verdict and security sign-off; release note in the channel.
  - **Status (2026-12-18):** open — CI/deploy/runbook/docs are present; final QA PASS/FAIL, security sign-off, owner release approval and release note remain pending.

---

## Cross-milestone rules

- **Definition of Done per user story:** implementation merged, unit and
  integration tests passing in CI, docs updated, no secrets, deployed through
  the standard pipeline when it affects runtime, deliverables demonstrated.
- **Traceability:** every story references `FR-xx` / `US-xx` from the analysis;
  if scope changes, update the analysis or record an ADR first.
- **Open questions:** Q1 (broker) is resolved by ADR-0005 (RabbitMQ MQTT
  plugin); Q3 (fleet size) was validated by the 50-device test-lab soak;
  Q4 (per-device enrollment credential) remains open with M3-US-04/Gate P;
  Q5 (UI), Q6 (retention), Q7 (timezone) and Q8 (OTA) are addressed in the
  analysis/ADRs or remain documented v1 limitations. Defaults from analysis
  section 19 apply until decided.
- **Out of scope for this plan:** custom downlink channels beyond commands,
  firmware OTA, native mobile apps, SSR/offline PWA behaviour, multi-tenant
  support and multi-user RBAC screens.
