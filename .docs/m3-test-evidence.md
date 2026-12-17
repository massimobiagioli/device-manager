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
| M3-US-02 Grafana dashboards | `dashboards/*.json`, `dashboards/provisioning/**`, `dashboards/README.md` | `test_m3_soak_dashboards.py`: required panels per dashboard, datasource uid, provisioned datasource password only via env placeholder, folder provider file type, messages long-range queries use `message_rollup_hourly`, overview uses fleet samples/rollups/DLQ/rejected |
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
| Seeded data yields correct dashboard numbers | PASS automated (rollup math + dashboard JSON validation); Grafana live seeded verification pending infra provisioning | `test_m3_stats.py`, `test_m3_soak_dashboards.py` |
| Dashboards provisioned by deploy | Artifacts + provisioning templates ready; wiring/deploy pending Neeskens/Cruyff (Grafana DB read-only role + env from vault) | `dashboards/`, `dashboards/README.md` |
| TLS + ACL + token + rate/size limits verified | App token verification, rotation, rate/size limits, Basic auth fail-closed PASS automated; per-device broker ACL/mTLS (Gate P) + live auth 401/403 verification pending infra/security | `test_m3_security_ops.py`, `test_security.py`, broker infra |
| Soak at agreed fleet size | Local synthetic benchmark + fake soak CLI/tests PASS; deployed 50-device LAN/PostgreSQL/broker soak pending deploy | `.docs/analysis/performance-report.md` |
| Security and QA sign-off recorded | Pending Suurbier security review of M3 changes, Jongbloed QA verdict, Cruyff deploy verification | not yet recorded |

## Open items before v1 release

- Push/CI/deploy of M3 commit by Neeskens; Portainer env must set
  `API_AUTH_PASSWORD` (vault) and `REQUIRE_DEVICE_TOKEN=true`; verify live
  unauthenticated 401 / authenticated 200, token rejection/rotation, DLQ/retry,
  rollups populated, dashboards provisioned.
- Suurbier security review: Basic auth, token enforcement/rotation, rate limit,
  DLQ/retry endpoints, no secrets in dashboards/provisioning, Gate P residual
  (per-device broker ACL/mTLS) acceptance or closure.
- Jongbloed QA PASS/FAIL per M3 exit criteria; update implementation-plan
  statuses per Krol.
- Real devices/actuators/production remain NO-GO until Gate P and owner
  sign-off; M3 test-lab scope only until then.
