from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app


def _make_dist(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        '<!doctype html><div id="root"></div>'
        '<script type="module" src="/device-manager/assets/app-abc123.js"></script>',
        encoding="utf-8",
    )
    (dist / "assets" / "app-abc123.js").write_text("console.log('ok');", encoding="utf-8")
    return dist


def test_static_serving_spa_fallback_cache_headers_and_api_priority(
    settings, session_factory, clock, tmp_path
) -> None:
    dist = _make_dist(tmp_path)
    static_settings = settings.model_copy(update={"frontend_dist_dir": str(dist)})
    app = create_app(
        static_settings,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "root" in root.text
        assert "no-cache" in root.headers["cache-control"]
        assert client.get("/index.html").headers["cache-control"].startswith("no-cache")

        asset = client.get("/assets/app-abc123.js")
        assert asset.status_code == 200
        assert "immutable" in asset.headers["cache-control"]
        assert asset.headers["content-type"].startswith("text/javascript")

        # Client-side deep links receive the SPA shell with HTTP 200.
        for deep_link in (
            "/devices",
            "/devices/11111111-1111-4111-8111-111111111111",
            "/commands/c1a2b3c4-d5e6-4f70-8a9b-0c1d2e3f4a5b",
            "/simulator",
        ):
            response = client.get(deep_link)
            assert response.status_code == 200
            assert "root" in response.text
            assert "no-cache" in response.headers["cache-control"]

        # Missing assets and API paths never return HTML.
        missing_asset = client.get("/assets/missing.js")
        assert missing_asset.status_code == 404
        assert "root" not in missing_asset.text
        missing_api = client.get("/api/v1/not-a-route")
        assert missing_api.status_code == 404
        assert missing_api.headers["content-type"].startswith("application/problem+json")
        assert "root" not in missing_api.text

        # Real API routes win over the SPA mount.
        assert client.get("/health").status_code == 200
        assert client.get("/api/v1/devices").status_code == 200
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/docs").status_code == 200
        assert client.post("/devices", headers={"X-Device-Manager-CSRF": "1"}).status_code == 405


def test_app_without_built_frontend_keeps_api_404_behavior(
    settings, session_factory, clock, tmp_path
) -> None:
    missing = settings.model_copy(update={"frontend_dist_dir": str(tmp_path / "absent")})
    app = create_app(
        missing,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as client:
        response = client.get("/not-a-route")
        assert response.status_code == 404
        assert response.headers["content-type"].startswith("application/problem+json")
