# M3 test evidence and traceability

Local verification (SQLite + in-memory broker/queue; 2026-12-17):

- **155 Python tests passing**; `ruff check .` and `ruff format --check .` clean.
- **9 frontend tests passing**; `npm run lint`, `npm run typecheck`,
  `VITE_BASE_PATH=/device-manager/ npm run build` green with lockfile/`npm ci`.
- Synthetic benchmark (`.docs/analysis/performance-report.md`): 1000 messages,
  SQLite/in-memory, throughput 455.9 msg/s, p50 1.871 ms / p95 2.977 ms,
  duplicate same `message_id` -> 1 row, rollup queries 6-87 ms on 8760 rows.

| Story | Implementation | Automated evidence |
|-------|----------------|--------------------|
| M3-US-01 rollups/retention | `app/stats/service.py`, worker periodic jobs, migration `0003_m3_ops` | `test_m3_stats.py`: seeded day/month/year sums equal raw counts (2024/2025/2026), idempotent recompute, default 2-hour lookback, rejected excluded, fleet sample counts/DLQ/rejected, hourly fleet rollup aggregation, retention pruning cutoffs; `test_migrations.py` asserts new columns/indexes and idempotent upgrade |
| M3-US-02 Grafana dashboards | `dashboards/*.json`, `dashboards/provisioning/**`, `dashboards/README.md` | `test_m3_soak_dashboards.py`: required panels per dashboard, datasource uid, provisioned datasource password only via env placeholder, folder provider file type, messages long-range queries use `message_rollup_hourly`, overview uses fleet samples/rollups/DLQ/rejected; two fleet aggregation queries fixed for PostgreSQL in `a23dfd1` (infra copy `f8df6cf`) |
| M3-US-03 logs/health/visibility | `/health`, `/health/live`, `/health/ready`, `auth.enabled`, worker heartbeat, structured log events, runbook | `test_m3_security_ops.py`: health endpoints public/ready; `test_worker.py`/M1 tests structured logs; `test_m3_stats.py` rejected/DLQ fields; runbook queries documented |
| M3-US-04 auth/device identity/token rotation | `app/security.py` Basic auth + fail-closed production, token field/auth in registry/channels/commands, rotate-token API, fake-device token, `operations-runbook` | `test_m3_security_ops.py`: 401 on `/`, API, ops, docs without creds and 200 with creds; `/health*` public; production start refusal without password; `issued_by` uses Basic username ignoring `X-Operator-Id`; missing/wrong token rejected `unauthorized`; rotation returns new token once `no-store`, old token invalid, new accepted, tokens absent from logs; `test_envelope.py` updated envelope parsing |
| M3-US-05 guardrails/rate limits | existing size/schema/parser limits, `app/security.py` headers/body cap, `IngestRateLimiter`, bounded prefetch, env docs | `test_m3_security_ops.py`: burst 3 at rate 1/burst 2 drops third (`rate_limited` log, only 2 rows), refill after 1 s accepts; existing oversized/malformed tests; `test_security.py` headers/413 |
| M3-US-06 DLQ/retry | `app/messaging/dlq.py`, `app/api/ops.py`, `retry_command`/API/`retry_of_id`/migration, dispatcher bounded failure, frontend retry button/API test | `test_m3_security_ops.py`: DLQ inspect depth/messages + requeue decrements; explicit retry creates new id with `retry_of_id`, enqueues, 409 for pending, 404 missing; dispatcher fails after 3 bounded attempts (2 nacks, 1 ack, status failed); frontend `api.test.ts` retry POST URL |
| M3-US-07 performance/soak | `app/fake_device/soak.py`, CLI `soak`, `scripts/performance_benchmark.py`, `.docs/analysis/performance-report.md` | `test_m3_soak_dashboards.py`: 2 fake devices, 2 ticks deterministic seed -> 4 heartbeats + 4 channel messages, no rejected/duplicates; benchmark output recorded in report; gaps stated |
| M3-US-08 metrics/alerts | Deferred (Could); ADR-0004 status Accepted for rollups/no Prometheus; documented in M3 notes/runbook | Decision recorded; no Prometheus added; not required for M3 Must |
| M3-US-09 release readiness | README, `.docs/operations-runbook.md`, `.docs/m3-technical-notes.md`, ADR-0008/0009 registry, env docs | Docs complete; deploy/CI/QA/security sign-off pending owners (Neeskens/Cruyff/Suurbier/Jongbloed) |

## M3 exit-criteria status

| Criterion | Status | Evidence |
|-----------|--------|----------|
| Seeded data yields correct dashboard numbers | PASS (automated + live data source); 21/23 live panel queries pass on provisioned Grafana; 2 fleet panels fixed in `a23dfd1`/`f8df6cf` and need the next `stacks` deploy to refresh the host file | `test_m3_stats.py`, `test_m3_soak_dashboards.py`, live Grafana checks below |
| Dashboards provisioned by deploy | PASS: observability deploy provisioned folder `Device Manager`, 3 dashboards and read-only datasource `device-manager-postgres` (health OK) | magicbox `f8df6cf`, `dashboards/`, live checks below |
| TLS + ACL + token + rate/size limits verified | App-layer Basic auth, token enforcement/rotation, rate/size limits PASS automated and live (401/200, old token rejected, new accepted); per-device broker ACL/mTLS (Gate P) remains OPEN | `test_m3_security_ops.py`, `test_security.py`, live checks below |
| Soak at agreed fleet size | PASS live test-lab: 50 fake devices enrolled/online, 450 messages accepted, 0 errors in ~19 s; local synthetic benchmark PASS | live soak below, `.docs/analysis/performance-report.md` |
| Security and QA sign-off recorded | Pending Suurbier security review of M3 changes and Jongbloed M3 QA verdict; Cruyff deploy/Gate P verification pending | not yet recorded |

## M3 deployment and live verification (2026-12-17)

Deployed through Jenkins and Portainer behind Kong at
`https://magicbox.local/device-manager`:

- **Git/CI/CD**: device-manager code `0c45516` plus deploy/CI fixes `eae9736`,
  `c807127`, `a23dfd1` on `origin/main`; Jenkins build #19 FAILURE (CI image
  lacked `dashboards/`, fixed by copying dashboards into the `ci` stage),
  build #20 SUCCESS (`c807127`) and build #21 SUCCESS (`a23dfd1`). Deployed
  image `magicbox.local:5000/device-manager:a23dfd13c698`; app and worker
  healthy; migration `0003_m3_ops` applied (columns `retry_of_id`,
  `dispatch_attempts`, `rejected_count`; indexes present).
- **Portainer environment** (from vault, no secrets in repo/docs):
  `API_AUTH_USERNAME=operator`, `API_AUTH_PASSWORD` (vault key
  `vault_device_manager_api_password`), `REQUIRE_DEVICE_TOKEN=true`, plus M3
  tuning defaults (rate, rollup, retention, dispatch attempts/backoff, DLQ
  requeue limit) wired in `deploy/stack.yml`.
- **Live auth/health**: public `/health` -> 200 with database/queue `ok`,
  worker `alive:true`, `auth.enabled:true`; `/health/live` and `/health/ready`
  -> 200; unauthenticated `/`, `/api/v1/devices`, `/docs`, `/openapi.json`,
  `/api/v1/ops/dlq` -> 401 RFC 7807 with `WWW-Authenticate: Basic realm="Device
  Manager"` and CSP/nosniff/frame-deny/referrer-policy headers; authenticated
  requests -> 200; console still `<html lang="it">`.
- **Device identity/token live flow**: `fake-m3-e2e-001` enrolled and saved its
  device token; authenticated `set_relay` -> 202 -> MQTT -> `succeeded`
  (`issued_by: operator`, result `{"ok": true}`); `POST .../rotate-token` ->
  200, `Cache-Control: no-store`, token returned once; uplink with the old
  token recorded `rejected` (`unauthorized`), uplink with the rotated token
  recorded `ok`.
- **DLQ/retry live**: `GET /api/v1/ops/dlq` -> 200 `{depth:0}`;
  `POST /api/v1/ops/dlq/requeue` -> 200 `{requeued:0}`; a command answered
  `failed` by the fake-device -> `POST /api/v1/commands/{id}/retry` -> 202 new
  `command_id` with `retry_of_id` linking the failed command.
- **Live 50-device soak**: fake-device `soak --device-count 50 --interval 1
  --duration 10 --seed 42` enrolled 50 devices, all visible/online through the
  API, 450 messages recorded `ok`, 0 errors, ~19 s duration. Test records
  (`fake-m3-e2e-001` and 50 soak devices, messages, commands, credentials,
  robotfiles, state, rollups) were removed after verification; only fixtures
  `fake-deploy-001` and `fake-m2-rep-001` remain.
- **Grafana**: read-only PostgreSQL role `dm_grafana_ro` created with
  `SELECT`-only grants and `default_transaction_read_only=on` (write attempt
  denied `ReadOnlySqlTransaction`); password generated and stored only in the
  vault (`vault_device_manager_grafana_reader_password`), no secret in
  repo/dashboards. Observability stack provisioned datasource
  `device-manager-postgres` via `DM_DB_*` env (health 200 `Database Connection
  OK`), folder `Device Manager` and dashboards `dm-overview`, `dm-messages`,
  `dm-commands`. Rollup worker produced `message_rollup_hourly` (6 rows),
  `fleet_samples_minute` (6) and `fleet_rollup_hourly` (1); live Grafana query
  checks passed 21/23 panels. The two fleet panels failed on old host file SQL
  (`GROUP BY 1` without aggregate); fixed in `dashboards/overview.json`
  (`a23dfd1` + magicbox copy `f8df6cf`) and all 23 queries pass through the
  datasource with the corrected SQL. The host copy
  `/opt/magicbox/stacks/observability/grafana-dashboards/overview.json` still
  needs the next `make deploy --tags stacks` to refresh it (root action).
- **Infra repo**: magicbox commit `f8df6cf` adds Grafana datasource/provider/
  dashboard files, env wiring, shared `postgresql_default` network for Grafana,
  vault example and manual/PDF updates; `make check` green. MagicBox runtime
  DataSource is healthy and dashboards are provisioned.

## Open items before v1 release

- Refresh the host Grafana overview file via next `make deploy --tags stacks`
  (root/Cruyff) after `f8df6cf` and confirm the two fleet panels return 200 live.
- Suurbier security review: Basic auth, token enforcement/rotation, rate limit,
  DLQ/retry endpoints, no secrets in dashboards/provisioning, Gate P residual
  (per-device broker ACL/mTLS) acceptance or closure.
- Jongbloed QA PASS/FAIL per M3 exit criteria; update implementation-plan
  statuses per Krol.
- Real devices/actuators/production remain NO-GO until Gate P and owner
  sign-off; M3 test-lab scope only until then.
