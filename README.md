# device-manager

URL: `https://magicbox.local/device-manager`

## AI harness and docs

- [AGENTS.md](AGENTS.md) — operating manual for the team and AI agents.
- [.docs/CONSTITUTION.md](.docs/CONSTITUTION.md) — purpose, scope, non-negotiable requirements.
- [.docs/PRINCIPLES.md](.docs/PRINCIPLES.md) — engineering principles.
- [.docs/STACK.md](.docs/STACK.md) — pinned stack and versions.
- [.docs/analysis/functional-technical-analysis.md](.docs/analysis/functional-technical-analysis.md) — functional and technical analysis.
- [implementation-plan.md](implementation-plan.md) — 3-milestone implementation plan (user stories and deliverables).
- [.docs/adr/registry.md](.docs/adr/registry.md) — Architecture Decision Records.

FastAPI template: Python 3.15, uv-managed `.venv`, `GET /health`, Docker image,
Jenkins CI/CD for MagicBox. New app: `uv run tools/new_app.py <name>` in the
magicbox repository (manual: `manuals/how-to-create-new-app.pdf`).

```bash
uv sync                                        # create .venv from uv.lock
uv run uvicorn app.main:app --reload           # http://127.0.0.1:8000/health, docs at /docs
uv run pytest && uv run ruff check .           # tests + lint
docker compose up --build -d                   # container on port 8000 (HEALTHCHECK on /health)
```

## CI/CD on MagicBox

The Jenkins job is created by `make deploy`; its name is the app name. A push
is picked up within 5 minutes.

| Branch | Stages |
|--------|--------|
| any | Prepare (`ci` image), Lint (ruff), Test (pytest) |
| `main` | + Build (`magicbox.local:5000/<app>:<commit>`), Push (MagicBox registry, credential `registry`), Deploy (Portainer stack `<app>`, image pulled from the registry), Verify (healthy) |

`deploy/stack.yml` publishes `127.0.0.1:${APP_PORT}` (port from the MagicBox
apps registry) to container port 8000; Kong serves it at
`https://magicbox.local/<app>`, with the `/<app>` prefix stripped. Nothing in
`Jenkinsfile` or `deploy/` is app-specific; if the app listens on another
port, change 8000 in `Dockerfile` and `deploy/stack.yml`.
