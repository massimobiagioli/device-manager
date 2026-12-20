"""One firmware project package for "Scarica Boilerplate" and "Esporta progetto"."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from app.firmware_package import (
    PROJECT_FILE_PATHS,
    PackageProject,
    build_project_package,
    default_project_files,
)
from app.simulator.robotfile import extract_static_robotfile
from app.simulator.templates import firmware_code

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "frontend" / "src" / "simulator" / "__fixtures__" / "default-project.json"
FILES_TS = ROOT / "frontend" / "src" / "simulator" / "files.ts"


def _ts_template_literal(name: str) -> str:
    source = FILES_TS.read_text(encoding="utf-8")
    match = re.search(rf"export const {name} = `(.*?)`;", source, re.DOTALL)
    assert match, f"{name} not found in files.ts"
    return match.group(1)


def _entries(archive_bytes: bytes) -> tuple[str, dict[str, str]]:
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        names = archive.namelist()
        root = names[0].split("/", 1)[0]
        assert all(name.startswith(f"{root}/") for name in names)
        return root, {name[len(root) + 1 :]: archive.read(name).decode("utf-8") for name in names}


def _catalog_template(client) -> dict:
    response = client.get("/api/v1/simulator/templates")
    assert response.status_code == 200, response.text
    return next(item for item in response.json()["items"] if item.get("firmware_code"))


def _export_payload(template: dict, **overrides) -> dict:
    files = default_project_files(template["hardware"], template["firmware_version"])
    payload = {
        "name": "Serra intelligente",
        "hardware": template["hardware"],
        "firmware_version": template["firmware_version"],
        "language": "c",
        "virtual_device_id": None,
        "components": [{"id": "board-1", "kind": "board", "hardware": template["hardware"]}],
        "wires": [],
        "files": {
            **files,
            "main.c": files["main.c"] + "\n/* edited in the simulator */\n",
        },
        "robotfile_yaml": "",
    }
    payload.update(overrides)
    return payload


def test_default_project_files_match_the_simulator_fixture() -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert (
        firmware_code(fixture["hardware"], fixture["firmwareVersion"]) == (fixture["templateCode"])
    ), "Regenerate frontend/src/simulator/__fixtures__/default-project.json"
    assert (
        default_project_files(fixture["hardware"], fixture["firmwareVersion"]) == (fixture["files"])
    )


def test_canonical_headers_match_the_simulator() -> None:
    files = default_project_files("ESP8266", "1.0.0")
    assert files["bsp.h"] == _ts_template_literal("BSP_HEADER")
    assert "BROKER_CONFIG_HEADER" in FILES_TS.read_text(encoding="utf-8")
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert files["broker_config.h"] == fixture["files"]["broker_config.h"]


def test_boilerplate_and_export_ship_the_same_package(client) -> None:
    template = _catalog_template(client)
    catalog = client.get("/api/v1/firmware").json()["items"]
    firmware = next(
        row
        for row in catalog
        if row["code"] == template["firmware_code"]
        and row["version"] == template["firmware_version"]
    )
    boilerplate = client.get(f"/api/v1/firmware/{firmware['id']}/boilerplate")
    assert boilerplate.status_code == 200, boilerplate.text

    exported = client.post("/api/v1/simulator/project-package", json=_export_payload(template))
    assert exported.status_code == 200, exported.text
    assert exported.headers["content-type"].startswith("application/zip")
    assert exported.headers["content-disposition"] == (
        'attachment; filename="progetto-serra-intelligente.zip"'
    )
    assert exported.headers["cache-control"] == "no-store"

    _, boilerplate_files = _entries(boilerplate.content)
    root, export_files = _entries(exported.content)
    assert root == "progetto-serra-intelligente"
    assert sorted(boilerplate_files) == sorted(export_files)
    for harness in ("AGENTS.md", "Makefile", ".docs/project-package.md", ".vscode/tasks.json"):
        assert harness in export_files
    # Harness and BSP are identical; only the project files differ.
    for relative in (
        "AGENTS.md",
        "Makefile",
        "src/bsp.c",
        "include/bsp.h",
        ".docs/toolchains.md",
        ".vscode/tasks.json",
    ):
        assert export_files[relative] == boilerplate_files[relative], relative
    assert "/* edited in the simulator */" in export_files["src/main.c"]
    assert "/* edited in the simulator */" not in boilerplate_files["src/main.c"]

    manifest = json.loads(export_files["project.json"])
    assert manifest["source"] == "simulator"
    assert manifest["project"]["name"] == "Serra intelligente"
    assert manifest["project"]["components"][0]["id"] == "board-1"
    assert manifest["layout"] == PROJECT_FILE_PATHS
    assert manifest["files"]["main.c"] == export_files["src/main.c"]
    assert "{{" not in "\n".join(export_files.values())


HARNESS_SKILLS = ("firmware-enroll-flow", "robotfile-static-embed")
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)


def _harness_entries() -> dict[str, str]:
    project = PackageProject(
        name="Harness check",
        hardware="MOCK",
        firmware_version="1.0.0",
        firmware_code="MOCK01",
    )
    _, entries = _entries(build_project_package(project, root="harness", source="boilerplate"))
    return entries


def test_harness_skills_use_the_agent_skill_layout() -> None:
    entries = _harness_entries()
    skill_files = sorted(name for name in entries if name.startswith(".agents/"))
    assert skill_files == [f".agents/skills/{name}/SKILL.md" for name in HARNESS_SKILLS]
    for name in HARNESS_SKILLS:
        text = entries[f".agents/skills/{name}/SKILL.md"]
        match = FRONTMATTER_RE.match(text)
        assert match, f"{name}: SKILL.md must start with YAML front matter"
        fields = dict(line.split(":", 1) for line in match.group(1).splitlines() if ":" in line)
        assert fields["name"].strip() == name
        assert len(fields["description"].strip()) > 40
        assert f".agents/skills/{name}/SKILL.md" in entries["AGENTS.md"]


def test_agents_md_explains_the_hidden_harness_folders() -> None:
    agents = _harness_entries()["AGENTS.md"]
    for folder in (".docs/", ".agents/", ".vscode/"):
        assert folder in agents
    assert "Cmd+Shift+." in agents
    assert "ls -a" in agents


def test_export_keeps_editor_yaml_and_rejects_invalid_projects(client) -> None:
    template = _catalog_template(client)
    files = default_project_files(template["hardware"], template["firmware_version"])
    extracted = extract_static_robotfile(files["robotfile.h"])
    editor_yaml = "# formatted in the simulator\n" + extracted.source
    exported = client.post(
        "/api/v1/simulator/project-package",
        json=_export_payload(template, robotfile_yaml=editor_yaml),
    )
    assert exported.status_code == 200, exported.text
    _, entries = _entries(exported.content)
    assert entries["robotfile.yaml"].startswith("# formatted in the simulator\n")

    stale = client.post(
        "/api/v1/simulator/project-package",
        json=_export_payload(template, robotfile_yaml="robotfile: '1'\nname: other\n"),
    )
    assert stale.status_code == 200
    _, entries = _entries(stale.content)
    assert "name: other" not in entries["robotfile.yaml"]

    broken = _export_payload(template)
    broken["files"]["robotfile.h"] = "/* no static RobotFile */\n"
    invalid = client.post("/api/v1/simulator/project-package", json=broken)
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "project_robotfile_invalid"

    unknown = client.post(
        "/api/v1/simulator/project-package",
        json=_export_payload(template, hardware="NOT_A_BOARD"),
    )
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "project_template_unavailable"

    extra = client.post(
        "/api/v1/simulator/project-package",
        json={**_export_payload(template), "unexpected": True},
    )
    assert extra.status_code == 422


def test_export_requires_the_csrf_header(client) -> None:
    template = _catalog_template(client)
    response = client.post(
        "/api/v1/simulator/project-package",
        json=_export_payload(template),
        headers={"X-Device-Manager-CSRF": ""},
    )
    assert response.status_code == 403


@pytest.mark.skipif(
    shutil.which("cc") is None or shutil.which("make") is None,
    reason="needs a host C compiler (cc) and make",
)
@pytest.mark.parametrize("hardware", ["MOCK", "ESP8266", "RPI_PICO"])
def test_package_builds_and_runs_on_the_host_with_make(tmp_path, hardware) -> None:
    project = PackageProject(
        name="Host build",
        hardware=hardware,
        firmware_version="1.0.0",
        firmware_code="HOST01",
    )
    archive = build_project_package(project, root="pkg", source="boilerplate")
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        bundle.extractall(tmp_path)
    workdir = tmp_path / "pkg"
    flashed = subprocess.run(
        [
            "make",
            "flash",
            "HW=MOCK",
            "CFLAGS=-std=c11 -Os -Wall -Wextra -Werror -Wno-unused-const-variable",
        ],
        cwd=workdir,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert flashed.returncode == 0, flashed.stdout + flashed.stderr
    assert (workdir / "out" / "MOCK" / "firmware").exists()
