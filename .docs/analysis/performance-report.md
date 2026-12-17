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
| NFR-PERF-1 uplink p95 | <= 1 s on LAN | 2.469 ms local SQLite | Local pass; deployed LAN/broker/PostgreSQL latency not measured |
| NFR-PERF-2 command API->device receipt p95 / ack | <= 3 s / <= 5 s | Live test-lab command `set_relay` reached `succeeded` (no latency distribution recorded); local command tests green | Functional pass live; p95 latency still needs measured timing in a later soak/benchmark |
| NFR-PERF-3 throughput | 50 devices @0.2 msg/s avg, 100 msg/s burst | 513.0 msg/s synthetic single device; live test-lab soak 50 devices/450 messages/0 errors in ~19 s (~24 msg/s accepted during that short run) | Synthetic headroom + live 50-device stability pass; short soak is not a sustained 100 msg/s burst proof |
| NFR-PERF-4 dashboards | <= 3 s 30 d, <= 5 s yearly | 6 ms / 87 ms local SQLite from rollups; 23/23 corrected SQL queries pass against datasource | Local and SQL pass; live Grafana panel timing after host refresh pending |
| NFR-REL-1..3 durability/idempotency | no loss/duplicate effects | 1000 messages persisted, duplicate the same message_id -> 1 row; live 50-device soak 450 messages, 0 errors; M1/M2 retry/dedupe tests green | Local + limited live soak pass; broker crash/redelivery soak still a gap |
| NFR-REL-4 poison/DLQ | bounded retries then DLQ | 155 tests incl. retry/DLQ/dispatcher bound; live DLQ GET/requeue and explicit command retry verified | Automated + live test-lab pass |

## Fake-device soak tool

`python -m app.fake_device soak --robotfile ... --device-count 50 --interval 1
--duration 60 --seed 1 --allow-test-broker` enrolls N isolated fake devices and
sends deterministic heartbeats + channel data; it is guarded by the test-broker
check. Automated test covers 2 devices x 2 ticks with deterministic seed and
zero losses/duplicates.

### Live test-lab soak (recorded in `.docs/m3-test-evidence.md`, 2026-12-17)

Deployed stack behind Kong, fake-device `soak --device-count 50 --interval 1
--duration 10 --seed 42`: **50/50 devices enrolled and online, 450 messages
accepted `ok`, 0 errors, ~19 s total**; test records were removed afterwards
(only fixtures `fake-deploy-001` and `fake-m2-rep-001` remained per evidence). This proves short-burst enrollment/ingestion stability
at 50 devices on the test broker/PostgreSQL stack, but it is **not** a
sustained 100 msg/s burst measurement or a latency-distribution run; those NFR
measurements remain honest gaps to record before production.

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
