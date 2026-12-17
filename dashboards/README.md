# Device Manager Grafana dashboards

Three provisioned dashboards:

- `overview.json` — fleet counts, online/offline, messages/commands today, fleet trends, registrations, hardware/firmware mix, DLQ/rejected errors.
- `messages.json` — messages per day/month/year, kind/channel split, top devices, rejected messages (rollups used for long ranges; yearly panel needs 2-year rollup retention).
- `commands.json` — outcomes, success rate, volume, ack/complete latency p50/p95, failing commands, backlog.

## Provisioning wiring (Neeskens / infra owner)

1. Copy `dashboards/provisioning/datasources/device-manager.yaml` into Grafana's
   provisioning datasources directory and set `DM_DB_HOST`, `DM_DB_PORT`,
   `DM_DB_NAME`, `DM_DB_READER_USER`, `DM_DB_READER_PASSWORD` in the Grafana
   environment from the vault. Use a read-only PostgreSQL role for dashboards
   (least privilege); no credentials live in this repository.
2. Copy `dashboards/*.json` to `/var/lib/grafana/dashboards/device-manager/`
   and `dashboards/provisioning/dashboards/device-manager.yaml` into Grafana's
   dashboards provisioning directory (or mount the `dashboards/` folder).
3. Restart/reload Grafana and verify panels show "No data" cleanly before the
   first messages, then seeded data yields expected counts (see
   `.docs/m3-test-evidence.md`).

Timezone defaults to UTC (Q7 default); change the dashboard timezone if the
operator prefers local time. Day/month/year panels use `message_rollup_hourly`
and fleet trends use `fleet_samples_minute` or `fleet_rollup_hourly`, never raw
`messages` for 30-day/yearly volume.
