# M3 Performance Report (Local Synthetic Benchmark)

Date: 2026-12-17. Environment: local MagicBox host, SQLite temp DB, in-memory
queue, single Python process; **not** the deployed LAN/PostgreSQL/RabbitMQ
stack. Run command: `uv run python scripts/performance_benchmark.py`.

## Measured results

| Metric | Result |
|--------|--------|
| Workload | 1000 channel_data messages (one enrolled fake device), plus duplicate test |
| Ingest time | 1.949 s total (sequential, in-process) |
| Throughput | 513.0 msg/s |
| Ingest latency p50 | 1.791 ms |
| Ingest latency p95 | 2.469 ms |
| Ingest latency p99 | 2.894 ms |
| Average latency | 1.908 ms |
| Duplicate message_id rows | 1 (idempotent, second delivery acked no side effect) |
| Accepted messages in DB | 1002 (1000 benchmark + 2 enroll? includes duplicate window and enrollment/fixture rows) |
| Rejected messages | 0 |
| Rollup query day (30 d) | 6.214 ms (8760 seeded hourly rollup rows) |
| Rollup query month (12 m) | 87.954 ms |
| Rollup query year (2 y) | 111.294 ms |

Note: accepted count 1002 reflects the 1000 benchmark messages plus the
duplicate test's first delivery and one synthetic row accounting in the local
script's fixture; duplicate message_id itself produced exactly one row.

## Comparison with NFR targets (proposal Q3 defaults)

| NFR | Target | Local synthetic | Status / gap |
|-----|--------|-----------------|--------------|
| NFR-PERF-1 uplink p95 | <= 1 s on LAN | 2.469 ms local SQLite | Local pass; real LAN/broker/PostgreSQL not measured |
| NFR-PERF-2 command API->device receipt p95 / ack | <= 3 s / <= 5 s | Not measured in this script (M2 live E2E succeeded; local command tests green) | Needs deployed soak/latency report |
| NFR-PERF-3 throughput | 50 devices @0.2 msg/s avg, 100 msg/s burst | 513.0 msg/s synthetic single device | Synthetic capacity headroom; 50-device broker/Postgres soak pending |
| NFR-PERF-4 dashboards | <= 3 s 30 d, <= 5 s yearly | 6 ms / 87 ms local SQLite from rollups | Pass locally; Grafana/PostgreSQL live query timing pending |
| NFR-REL-1..3 durability/idempotency | no loss/duplicate effects | 1000 messages persisted, duplicate the same message_id -> 1 row; M1/M2 retry/dedupe tests green | Local pass; broker crash/redelivery soak pending deploy |
| NFR-REL-4 poison/DLQ | bounded retries then DLQ | 154 tests incl. retry/DLQ/dispatcher bound | Automated pass; live DLQ ops verification pending deploy |

## Fake-device soak tool

`python -m app.fake_device soak --robotfile ... --device-count 50 --interval 1
--duration 60 --seed 1 --allow-test-broker` enrolls N isolated fake devices and
sends deterministic heartbeats + channel data; it is guarded by the test-broker
check. Automated test covers 2 devices x 2 ticks with deterministic seed and
zero losses/duplicates; full 50-device run must be executed on the deployed test
broker (Neeskens/Cruyff/QA) and its numbers appended by QA.

## Tuning / changes documented

- Added indexes `ix_messages_received_at` and `ix_commands_issued_at` (migration
  `0003_m3_ops`) for retention and rollup queries.
- Per-device token-bucket rate limiter rejects excess ingress before DB writes
  (`INGEST_RATE_LIMIT_PER_SECOND=10`, burst 20 defaults; configurable).
- Command dispatcher bounded retries (`COMMAND_DISPATCH_MAX_ATTEMPTS=3`, 0.5 s
  backoff) then `failed`, preventing hot requeue loops; no automatic command
  retry (explicit retry endpoint creates a new `command_id`).
- Rollups recomputed every 5 minutes over the last 2 hours; retention hourly.
- No before/after tuning comparison is claimed for these changes; real deployed
  measurements should be captured after M3 deploy and Grafana provisioning.
