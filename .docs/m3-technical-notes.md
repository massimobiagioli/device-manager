# M3 technical notes — dashboards, security and operations hardening

## Scope delivered (code + artifacts)

- **M3-US-01 rollups, fleet samples and retention** — `app/stats/service.py`
  implements idempotent `recompute_message_rollups` (last 2 hours by default,
  configurable start/end for backfill/tests), `record_fleet_sample` (minute
  upsert with `registered/online/offline/disabled/dlq_depth/rejected_count`),
  `recompute_fleet_rollups` and `prune_retention`. Worker loop schedules:
  rollups every `ROLLUP_INTERVAL_S` (300 s), fleet sample every 60 s, retention
  hourly. Defaults: raw messages 30 d, rollups 2 y, minute samples 14 d,
  commands 180 d. Migration `0003_m3_ops` adds `fleet_samples_minute.rejected_count`,
  `commands.retry_of_id`, `commands.dispatch_attempts` and indexes
  `ix_messages_received_at`, `ix_commands_issued_at`, `ix_commands_retry_of`.
- **M3-US-02 Grafana dashboards** — `dashboards/overview.json`,
  `messages.json`, `commands.json` with all analysis section 13 panels;
  `dashboards/provisioning/` datasource (read-only PostgreSQL role, env-only
  password) and folder provider; `dashboards/README.md`. Long-range volume and
  fleet panels query rollups (`message_rollup_hourly`, `fleet_rollup_hourly`,
  `fleet_samples_minute`), never raw `messages` for day/month/year totals.
- **M3-US-03 logs/health/visibility** — `/health/live` (always 200 while process
  responds), `/health/ready` (DB+queue+worker readiness) and `/health` (with
  worker/checks status); JSON logs already carry `message_id`/`command_id` correlation;
  fleet samples expose DLQ depth and rejected count; Loki queries and
  troubleshooting in `.docs/operations-runbook.md`.
- **M3-US-04 broker security and device identity** — single-user console with
  no login and no HTTP Basic path. HTTP Basic is removed and banned (no
  `API_AUTH_*` settings, no `401`/`WWW-Authenticate` challenge); old env values
  are ignored and `ENVIRONMENT=production` starts directly. CSRF/same-origin
  checks remain always active on unsafe methods. `issued_by` is the fixed
  `operator` label (or a trusted gateway-overwritten header for future Kong
  SSO); `X-Operator-Id` is ignored.
  `REQUIRE_DEVICE_TOKEN=true` (default) verifies the per-device bearer token
  (SHA-256 hash, constant-time compare) on register/heartbeat/channel/command
  events; missing/wrong token yields `unauthorized` rejected row without
  updating contact. `POST /api/v1/devices/{id}/rotate-token` returns a new
  token once (`Cache-Control: no-store`), stores only the hash and invalidates
  the old token. Fake-device sends `device_token` on all non-enroll uplinks.
  Per-device MQTT users/mTLS remain infra Gate P (Neeskens/Cruyff/Suurbier).
- **M3-US-05 input guardrails** — existing 16 KiB normal/64 KiB enroll limits,
  safe YAML/JSON caps, 64 KiB API write-body cap and CSP/security headers;
  `IngestRateLimiter` token bucket per device (`INGEST_RATE_LIMIT_PER_SECOND=10`,
  `INGEST_RATE_LIMIT_BURST=20`, configurable) drops excess messages before DB
  with `rate_limited` log; buckets are bounded (`RATE_LIMIT_MAX_BUCKETS`,
  O(1) LRU eviction); enrollment has per-hardware_uid and global limits
  (`ENROLL_*`); device buckets are charged only for token-authenticated
  uplinks so invalid tokens cannot drain a victim bucket. Bounded worker
  prefetch; tests cover oversized/chunked bodies, burst/rate, enrollment floods,
  bucket bounds, malformed envelopes/JSON.
- **M3-US-06 DLQ operations and explicit command retry** —
  `GET /api/v1/ops/dlq` (inspect without removing) and
  `POST /api/v1/ops/dlq/requeue` (reset retry count, republish to `dm.ingest`,
  ack DLQ) with `RabbitDLQStore` and `MemoryDLQStore` tests.
  `POST /api/v1/commands/{id}/retry` creates a new command (`new command_id`,
  `retry_of_id`, audit log `command_retry_created`) only for `failed`/`timeout`,
  validating against the active descriptor/device state; frontend command page
  exposes **Riprova comando** for failed/timeout. `CommandDispatcher` now bounds
  publish failures (`COMMAND_DISPATCH_MAX_ATTEMPTS=3`, backoff 0.5 s) and marks
  the command `failed` instead of infinite hot requeue (M2-SEC-04 mitigated).
- **M3-US-07 performance/soak** — deterministic fake-device `soak` scenario
  (`--device-count`, `--interval`, `--duration`, `--seed`) and
  `scripts/performance_benchmark.py`; results and gaps in
  `.docs/analysis/performance-report.md`.
- **M3-US-08 optional metrics/alerts** — deferred (Could): ADR-0004 remains
  "Grafana reads PostgreSQL rollups (no Prometheus in v1)"; rationale/decision
  recorded, `/metrics` and alert rules are post-v1.
- **Owner feedback / UI-UX directive (2026-12-18)** — HTTP Basic authentication
  is removed from the app and banned for the console; not merely opt-in. No
  `API_AUTH_*` settings, `WWW-Authenticate` challenge or 401 login dialog;
  old Portainer Basic env is ignored. CSRF/same-origin checks are always active
  on every unsafe method (console sends header, CLI must send it). Any future
  operator login must be an in-app SPA login or Kong SSO. Device token
  verification, rotation, rate limits, security headers/body caps and audit
  labels remain; **175 Python tests** and **36 frontend tests** (2026-12-18) and Gate P/SEC-08/02/07
  security items unchanged.
- **Post-review hardening (M3-SEC-01/04/05/06, 2026-12-17)** — CSRF middleware
  (same-origin `Origin`/`Sec-Fetch-Site` + `X-Device-Manager-CSRF` header on
  unsafe methods, now always active; console sends it automatically, CLI
  runbook updated); streaming ASGI body-limit middleware enforces 64 KiB for
  chunked/declared requests; rate-limit ordering and enrollment limits;
  audit actor on command/retry, disable/enable, token-rotation and DLQ-requeue
  logs. These close M3-SEC-01/04/05/06 at app level; Gate P broker isolation
  (M3-SEC-03) remains infra-owned NO-GO for real devices, and M3-SEC-02 origin
  isolation / M3-SEC-07 PostgreSQL TLS remain infra decisions.
- **M3-US-09 v1 release readiness** — operations runbook
  (`.docs/operations-runbook.md`), README/STACK/docs updated; deploy/CI/QA and
  security sign-off remain with Neeskens/Cruyff/Suurbier/Jongbloed.

## Deployment prerequisites (infra owner)

- Portainer app/worker environment must include from vault:
  `REQUIRE_DEVICE_TOKEN=true`; optional M3 tuning vars from `.env.example`.
  No operator login is configured: HTTP Basic is removed and banned; any stale
  `API_AUTH_*` env in Portainer is ignored. CSRF header/Origin checks are always
  active on writes.
- Existing broker topology `dm.commands`, `dm.ingest`, retry/DLQ unchanged;
  DLQ ops uses worker AMQP credentials with read/write on `dm.ingest.dlq` and
  `dm.ingest` (already granted to `dm-worker` on test broker; confirm prod).
- Grafana: provision datasource `device-manager-postgres` with env vars
  (`DM_DB_HOST/PORT/NAME`, `DM_DB_READER_USER/PASSWORD` from vault; read-only
  role), mount/copy `dashboards/*.json` and provider YAML; verify panels against
  seeded data.
- Broker per-device identity/mTLS (Gate P) is not closed by app token
  verification alone; **real devices/actuators/production remain NO-GO** until
  infra ACL/mTLS and security sign-off are recorded.
- Default console has no login prompt and no credentials in the bundle.
  HTTP Basic is banned. If operator auth is needed later, use an in-app SPA
  login or Kong SSO; set `AUTHENTICATED_OPERATOR_HEADER` only if a trusted
  gateway overwrites/strips that identity header.

## Known limitations / deferred

- Default single-user console is unauthenticated on the LAN behind Kong (owner
  decision, sole user); HTTP Basic is removed and banned, and no per-user RBAC
  screens exist in v1. Future operator auth requires SPA login or Kong SSO.
- Per-device broker ACLs/mTLS and token recovery beyond rotate-token remain Gate P.
- `CommandDispatcher` bounded retries have short backoff, no dedicated DLQ for
  command publish failures; failed command is visible/retryable explicitly.
- Prometheus `/metrics` and Grafana alert rules deferred (ADR-0004 / M3-US-08 Could).
- Performance report is local synthetic SQLite/in-memory; full deployed 50-device
  broker/PostgreSQL soak and Grafana query timing require deployment.
