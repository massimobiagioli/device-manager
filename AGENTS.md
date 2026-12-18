# Device Manager — Agent Instructions

Operating manual for the AI-first development of Device Manager, the central
server for MQTT-connected IoT circuits. Read this before writing code. Everything
is in English.

## What this project is

Devices (ESP32 / Raspberry Pi Pico) describe themselves with a YAML **RobotFile**
and enroll lazily over MQTT. The server registers them, keeps their state
current, dispatches messages through a durable queue, exposes a small REST API,
and feeds Grafana dashboards. A **fake-device** exercises the same protocol for
testing. See the analysis for the full picture.

## Read first

- [.docs/CONSTITUTION.md](.docs/CONSTITUTION.md) — purpose, scope (in/out), non-negotiable requirements.
- [.docs/PRINCIPLES.md](.docs/PRINCIPLES.md) — Lean, Agile, XP, DDD, TDD, Security-First, No AI-Slop.
- [.docs/STACK.md](.docs/STACK.md) — the pinned technology stack.
- [.docs/analysis/functional-technical-analysis.md](.docs/analysis/functional-technical-analysis.md) — functional and technical analysis (Krol): domain model, RobotFile v1, MQTT contract, REST API, dashboards, delivery plan.
- [.docs/analysis/implementation-plan.md](.docs/analysis/implementation-plan.md) — 3-milestone implementation plan: checklist of user stories with deliverables.
- [.docs/adr/registry.md](.docs/adr/registry.md) — every Architecture Decision Record.

## Skills and conventions

- `magicbox-dev-guidelines` — MagicBox platform conventions every app follows.
- `magicbox-adr` — how to write an ADR and keep the registry in sync.
- `magicbox-ai-harness` — how this harness (.docs, AGENTS.md, ADRs) is maintained.

## Commands

```bash
uv sync                                        # create .venv from uv.lock
uv run uvicorn app.main:app --reload           # http://127.0.0.1:8000/health, docs at /docs
uv run pytest                                  # tests
uv run ruff check .                            # lint
uv run ruff format --check .                   # format check
docker compose up --build -d                   # container on port 8000 (HEALTHCHECK on /health)
```

## CI/CD (MagicBox)

The Jenkins job is created by `make deploy`; its name is the app name. A push is
picked up within 5 minutes.

| Branch | Stages |
|--------|--------|
| any | Prepare (`ci` image), Lint (ruff), Test (pytest) |
| `main` | + Build, Push (`magicbox.local:5000/<app>:<commit>`), Deploy (Portainer stack), Verify (healthy) |

The app is served at `https://magicbox.local/device-manager` through Kong.
Never use a fixed IP; address MagicBox as `magicbox.local`.

## Golden rules

- English only: code, comments, docs, commit messages.
- No secrets in the repo; credentials live in the Ansible vault and git-ignored
  files, read from environment variables.
- Pin versions; keep the deploy idempotent.
- Record every significant decision as an ADR in `.docs/adr/` and add it to
  `registry.md`.
- Always commit and push every reviewed change to `origin/main` immediately
  after validation; never leave changes only local or uncommitted.

## Who owns what

- **Rep (Lead Dev)**: app code and design, from this harness.
- **Krol (Software Analyst)**: analysis, specs, design/code review.
- **Neeskens (DevOps Master, Owner)**: repo review/commit/push, deploy, Jenkins
  jobs, Portainer, Kong routes, registry; runs the MQTT broker spike.
- **Suurbier (Security)**: threat model and security review.
- **Jongbloed (QA)**: verification after devs say done.
- **Cruyff (machine & installations)**: hardware and installations.
- **Michels (AI Engineer)**: this harness (.docs, AGENTS.md, ADRs).

## ADR system

Decisions live in `.docs/adr/adr-<nnnn>.md` (4-digit sequential, never reused)
with the sections Date, Deciders, Status, Context, Decision, Alternatives,
Consequences. Superseded ADRs stay in place with an updated status. The
[registry](.docs/adr/registry.md) lists them all.
