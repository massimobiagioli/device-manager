# ADR Registry

Architecture Decision Records for Device Manager. Numbers are sequential and
never reused; superseded ADRs stay in place with an updated status. Add a new
ADR as `adr-<nnnn>.md` with the sections Date, Deciders, Status, Context,
Decision, Alternatives and Consequences, then list it here and in the root
[AGENTS.md](../../AGENTS.md).

| ADR | Title | Status |
|-----|-------|--------|
| [ADR-0001](adr-0001.md) | FastAPI modular monolith as the service shape | Accepted |
| [ADR-0002](adr-0002.md) | RobotFile v1 and lazy enrollment over MQTT | Accepted |
| [ADR-0003](adr-0003.md) | At-least-once messaging with idempotent handlers | Accepted |
| [ADR-0004](adr-0004.md) | Grafana reads PostgreSQL rollups (no Prometheus in v1) | Accepted |
| [ADR-0005](adr-0005.md) | MQTT broker entry point | Accepted |
| [ADR-0006](adr-0006.md) | Responsive web frontend served by FastAPI | Accepted |
| [ADR-0007](adr-0007.md) | Command dispatch over a durable `dm.commands` queue | Accepted |
| [ADR-0008](adr-0008-m3-auth-device-identity.md) | Console authentication ban (no HTTP Basic) and per-device token verification | Accepted (amended 2026-12-18) |
| [ADR-0009](adr-0009-m3-rollups-retention-jobs.md) | In-process rollup, fleet-sample and retention jobs | Accepted |
