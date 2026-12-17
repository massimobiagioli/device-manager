from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def test_frontend_scaffold_is_react_typescript_vite_with_pinned_versions() -> None:
    package = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))
    scripts = package["scripts"]
    assert {"dev", "build", "lint", "typecheck", "test"} <= set(scripts)
    for section in ("dependencies", "devDependencies"):
        assert package[section]
        for name, version in package[section].items():
            assert isinstance(version, str) and not version.startswith(("^", "~", "*")), (
                f"{name} must be pinned exactly"
            )
    assert "react" in package["dependencies"]
    assert "react-dom" in package["dependencies"]
    assert "typescript" in package["devDependencies"]
    assert "vite" in package["devDependencies"]
    tsconfig = json.loads((FRONTEND / "tsconfig.json").read_text(encoding="utf-8"))
    assert tsconfig["compilerOptions"]["strict"] is True
    vite = (FRONTEND / "vite.config.ts").read_text(encoding="utf-8")
    assert "VITE_BASE_PATH" in vite
    assert "proxy" in vite
    assert "base," in vite
    lock = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))
    assert lock["lockfileVersion"] >= 3
    assert lock["packages"][""]["dependencies"] == package["dependencies"]


def test_frontend_source_covers_console_screens_and_public_env_only() -> None:
    required = [
        FRONTEND / "index.html",
        FRONTEND / "src" / "main.tsx",
        FRONTEND / "src" / "App.tsx",
        FRONTEND / "src" / "api.ts",
        FRONTEND / "src" / "pages" / "DevicesPage.tsx",
        FRONTEND / "src" / "pages" / "DevicePage.tsx",
        FRONTEND / "src" / "pages" / "CommandPage.tsx",
        FRONTEND / "src" / "components" / "CommandForm.tsx",
        FRONTEND / "src" / "styles.css",
        FRONTEND / "src" / "api.test.ts",
        FRONTEND / "src" / "pages" / "DevicesPage.test.tsx",
    ]
    for path in required:
        assert path.is_file(), path
        assert path.stat().st_size > 0
    api = (FRONTEND / "src" / "api.ts").read_text(encoding="utf-8")
    assert "/api/v1/devices" in api
    assert "import.meta.env.BASE_URL" in api
    # Only public VITE_* variables belong in frontend code.
    for path in (FRONTEND / "src").rglob("*"):
        if path.is_file() and path.suffix in {".ts", ".tsx", ".css"}:
            text = path.read_text(encoding="utf-8")
            assert "device_token" not in text
            assert "password" not in text.lower()
            assert "VITE_MQTT" not in text
            assert "VITE_API_KEY" not in text


def test_dockerfile_builds_frontend_and_copies_only_dist_to_runtime() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "AS frontend-build" in dockerfile
    assert "npm ci" in dockerfile
    assert "npm run lint" in dockerfile
    assert "npm run typecheck" in dockerfile
    assert "npm test" in dockerfile
    assert "npm run build" in dockerfile
    assert "COPY --from=frontend-build" in dockerfile
    assert "/app/frontend/dist" in dockerfile
    runtime_stage = dockerfile.split("FROM python:3.15.2-slim-trixie\n", 1)[-1]
    assert "node" not in runtime_stage.lower()
    assert "npm" not in runtime_stage
