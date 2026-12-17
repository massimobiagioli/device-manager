# ADR-0009 — In-process rollup, fleet-sample and retention jobs

| Field | Value |
|-------|-------|
| Date | 2026-12-17 |
| Deciders | Rep (Lead Dev), Neeskens (DevOps), Krol (Software Analyst) |
| Status | Accepted |

## Context

M3-US-01 requires hourly message rollups (recomputed over the last 2 hours every
5 minutes), minute fleet samples, hourly fleet rollups and configurable
retention so Grafana day/month/year panels stay fast. The worker already runs
offline, timeout and heartbeat loops; adding Dkron is unnecessary for v1.

## Decision

- The worker process runs idempotent jobs in its loop: `recompute_message_rollups`
  and `recompute_fleet_rollups` every `ROLLUP_INTERVAL_S` (300 s) over a 2-hour
  lookback; `record_fleet_sample` every `FLEET_SAMPLE_INTERVAL_S` (60 s) with
  rejected count and DLQ depth; `prune_retention` every `RETENTION_INTERVAL_S`
  (3600 s).
- Retention defaults: raw messages 30 days, rollups 2 years (730 days), minute
  samples 14 days, commands 180 days; all configurable via environment.
- Rollup tables use their `(bucket, ...)` primary keys and indexes added in
  migration `0003_m3_ops` (`messages.received_at`, `commands.issued_at`).
- Grafana reads PostgreSQL rollups via provisioned datasource/dashboard files in
  `dashboards/` (ADR-0004); Prometheus remains deferred (optional M3-US-08).

## Consequences

- One worker replica owns the jobs in v1; if multiple workers run, jobs are
  idempotent but could overlap. No new scheduler/stack component is required.
- Raw rejected rows are retained by the same 30-day raw retention; fleet samples
  carry `rejected_count` for dashboard error panels.
