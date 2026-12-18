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
  `auth.enabled`); JSON logs already carry `message_id`/`command_id` correlation;
  fleet samples expose DLQ depth and rejected count; Loki queries and
  troubleshooting in `.docs/operations-runbook.md`.
- **M3-US-04 broker security and device identity** — single-user console with
  no login prompt by default (`API_AUTH_ENABLED=false`; any stale
  `API_AUTH_PASSWORD` is ignored and `ENVIRONMENT=production` starts without
  login). HTTP Basic is optional opt-in (`API_AUTH_ENABLED=true` +
  `API_AUTH_USERNAME`/`API_AUTH_PASSWORD`): then it protects console/API/docs/ops
  with `401` + `WWW-Authenticate`, `/health*` stays public, and a password is
  required (fail closed when enabled without password). Authenticated username
  becomes `issued_by`; without auth it falls back to `operator`.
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
- **Owner feedback change (2026-12-18)** — the owner rejected the Basic login
  dialog for the single-user console. Auth is now disabled by default via
  `API_AUTH_ENABLED=false`; existing Portainer env passwords cannot re-enable
  the prompt unless the flag is explicitly set. Device token verification,
  rotation, rate limits, security headers and optional auth/CSRF remain.
  Gate P/SEC-08/02/07 security items are unchanged.
- **Post-review hardening (M3-SEC-01/04/05/06, 2026-12-17)** — CSRF middleware
  (same-origin `Origin`/`Sec-Fetch-Site` + `X-Device-Manager-CSRF` header on
  unsafe methods when app auth or gateway header identity is active; console
  sends it automatically, CLI runbook updated); streaming ASGI body-limit
  middleware enforces 64 KiB for chunked/declared requests; rate-limit ordering
  and enrollment limits; authenticated `actor` in command/retry, disable/enable,
  token-rotation and DLQ-requeue audit logs; non-ASCII Basic credentials return
  401 instead of 500. These close M3-SEC-01/04/05/06 at app level; Gate P broker
  isolation (M3-SEC-03) remains infra-owned NO-GO for real devices, and
  M3-SEC-02 origin isolation / M3-SEC-07 PostgreSQL TLS remain infra decisions.
- **M3-US-09 v1 release readiness** — operations runbook
  (`.docs/operations-runbook.md`), README/STACK/docs updated; deploy/CI/QA and
  security sign-off remain with Neeskens/Cruyff/Suurbier/Jongbloed.

## Deployment prerequisites (infra owner)

- Portainer app/worker environment must include from vault:
  `REQUIRE_DEVICE_TOKEN=true`; optional M3 tuning vars from `.env.example`.
  Operator login is off by default (`API_AUTH_ENABLED=false`); stale
  `API_AUTH_PASSWORD` is ignored. Set `API_AUTH_ENABLED=true` with
  `API_AUTH_USERNAME`/`API_AUTH_PASSWORD` only for opt-in HTTP Basic; when
  enabled without a password the app fails closed at startup.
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
- Default console has no login prompt or credentials in the bundle. Optional
  opt-in Basic auth uses the browser prompt; Kong gateway auth can be layered
  later by Neeskens; set `AUTHENTICATED_OPERATOR_HEADER` only if Kong
  overwrites/strips that header and app Basic auth is disabled.

## Known limitations / deferred

- Default single-user console is unauthenticated on the LAN behind Kong (owner
  decision, sole user). Optional shared operator Basic credential exists for
  opt-in deployments; no per-user RBAC screens (out of scope v1).
- Per-device broker ACLs/mTLS and token recovery beyond rotate-token remain Gate P.
- `CommandDispatcher` bounded retries have short backoff, no dedicated DLQ for
  command publish failures; failed command is visible/retryable explicitly.
- Prometheus `/metrics` and Grafana alert rules deferred (ADR-0004 / M3-US-08 Could).
- Performance report is local synthetic SQLite/in-memory; full deployed 50-device
  broker/PostgreSQL soak and Grafana query timing require deployment.
