# ADR Registry

Architecture Decision Records for Device Manager. Numbers are sequential and
never reused; superseded ADRs stay in place with an updated status. Add a new
ADR as `adr-<nnnn>.md` with the sections Date, Deciders, Status, Context,
Decision, Alternatives and Consequences, then list it here and in the root
[AGENTS.md](../../AGENTS.md).

| ADR | Title | Status |
|-----|-------|--------|
| [ADR-0001](adr-0001.md) | FastAPI modular monolith as the service shape | Proposed |
| [ADR-0002](adr-0002.md) | RobotFile v1 and lazy enrollment over MQTT | Proposed |
| [ADR-0003](adr-0003.md) | At-least-once messaging with idempotent handlers | Proposed |
| [ADR-0004](adr-0004.md) | Grafana reads PostgreSQL rollups (no Prometheus in v1) | Proposed |
| [ADR-0005](adr-0005.md) | MQTT broker entry point | Proposed |
