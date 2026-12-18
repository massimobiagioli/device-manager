# syntax=docker/dockerfile:1

# Frontend build stage: compile the React + TypeScript + Vite app to static assets.
# Node is build-only and never present in the runtime image.
FROM node:26.15.0-trixie-slim AS frontend-build
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG VITE_BASE_PATH=/device-manager/
ENV VITE_BASE_PATH=${VITE_BASE_PATH}
RUN npm run lint && npm run typecheck && npm test && npm run build

# Build stage: resolve dependencies from uv.lock into /app/.venv.
FROM python:3.15.2-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project
COPY app ./app
COPY alembic.ini ./alembic.ini
COPY migrations ./migrations
COPY config ./config
COPY templates ./templates

# CI stage (Jenkinsfile): dev dependencies, tests, lint config and the deploy
# script. Never deployed; the runtime stage below does not depend on it.
FROM build AS ci
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project
COPY tests ./tests
COPY examples ./examples
COPY deploy ./deploy
COPY dashboards ./dashboards
COPY frontend ./frontend
COPY Dockerfile ./Dockerfile
ENV PATH="/app/.venv/bin:$PATH"

# Runtime stage: same Python, built frontend static files, no uv or Node.
FROM python:3.15.2-slim-trixie
RUN useradd --system --uid 10001 --no-create-home app
WORKDIR /app
COPY --from=build --chown=app:app /app /app
COPY --from=frontend-build --chown=app:app /frontend/dist /app/frontend/dist
RUN mkdir -p /app/storage/playbooks && chown -R app:app /app/storage
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    FRONTEND_DIST_DIR=/app/frontend/dist \
    PLAYBOOK_STORAGE_DIR=/app/storage/playbooks
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
