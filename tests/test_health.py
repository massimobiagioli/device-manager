from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_with_startup_migration(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'startup.db'}",
        run_migrations_on_startup=True,
    )
    app = create_app(
        settings,
        queue_health_check=lambda: (True, "ok"),
        run_startup_migrations=True,
    )
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["checks"]["database"]["status"] == "ok"
        assert body["checks"]["queue"]["status"] == "ok"
