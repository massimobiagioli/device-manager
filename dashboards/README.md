# Device Manager Grafana BI dashboards

All dashboards live in the Grafana namespace/folder **`device-manager`**
(uid `device-manager`) and use the read-only PostgreSQL datasource
`device-manager-postgres` (role `dm_grafana_ro`). The folder is provisioned by
`provisioning/dashboards/device-manager.yaml`; MagicBox mounts the files under
`/var/lib/grafana/dashboards/device-manager`. Timezone defaults to UTC.

| Dashboard | UID | Purpose |
|-----------|-----|---------|
| Global Overview | `dm-overview` | Fleet counts, online/offline, disabled/incompatible, messages and error rate, command success, worker heartbeat, DLQ, traffic/outcome trends, distributions, top devices, recent rejections and device table. |
| Device BI | `dm-device` | Per-device drilldown with a `device` selector: status/online, heartbeat/last-seen age, message and command counts, success rate, p95 latency, profile, traffic/outcome charts, recent messages, command history and errors. |
| Messages | `dm-messages` | Message BI: KPIs, volume by outcome, kind and channel, top topics/devices, rejections and long-range rollup panels (retention 730 days). |
| Commands | `dm-commands` | Command BI: outcomes, success rate, volume, latency p50/p95, failing commands, stale backlog and recent command log. |
| Errors & Health | `dm-errors` | Rejected messages/error codes, error rate, failed commands, DLQ and rejected/minute trends, worker heartbeat, offline/stale devices and failed-command details. |

Dashboard links dropdown (`Device Manager BI`) lets you jump between all five
cruscotti while keeping the time range and template variables.

## Provisioning wiring

1. MagicBox copies `dashboards/provisioning/datasources/device-manager.yaml`
   into Grafana's datasources provisioning directory and sets `DM_DB_HOST`,
   `DM_DB_PORT`, `DM_DB_NAME`, `DM_DB_READER_USER`, `DM_DB_READER_PASSWORD`
   from the vault. The reader role is read-only (`SELECT` only); no credentials
   live in this repository.
2. MagicBox copies `dashboards/*.json` to
   `/opt/magicbox/stacks/observability/grafana-dashboards/` and the dashboard
   provider to `grafana-dashboards-provider/device-manager.yaml`, mounted at
   `/var/lib/grafana/dashboards/device-manager`. The source of truth is
   `roles/stacks/files/observability/dashboards/` in the MagicBox repo
   (`make deploy` refreshes Grafana; UI edits are not persisted).
3. Verify all panels return data (or a clean "No data") with the live
   read-only datasource, and keep everything inside the `device-manager`
   namespace/folder.

The dashboards query raw `messages`/`commands` for recent operational data
(raw message retention 30 days) and `message_rollup_hourly` / `fleet_samples_minute`
for long-range trends; no secrets or credentials are embedded in any JSON.
