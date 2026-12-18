"""Playbook service: validate project, generate HTML/PDF, persist in storage and DB."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import ensure_utc, iso_utc, utcnow
from app.config import Settings
from app.persistence.models import SimulatorDevice, SimulatorPlaybook
from app.simulator.compatibility import validate_project_compatibility
from app.simulator.playbook import (
    build_playbook_content,
    playbook_content_hash,
    render_playbook_html,
    slugify,
)
from app.simulator.playbook_pdf import pdf_checksum, render_playbook_pdf
from app.simulator.templates import template_for_hardware

MAX_MANIFEST_BYTES = 200_000


class PlaybookError(Exception):
    def __init__(
        self,
        status_code: int,
        title: str,
        detail: str,
        code: str,
        *,
        errors: list[str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.code = code
        self.errors = errors or []


@dataclass
class PlaybookOutcome:
    row: SimulatorPlaybook
    created: bool


def _now(now: datetime | None = None) -> datetime:
    current = ensure_utc(now or utcnow())
    assert current is not None
    return current


def _project_key(name: str, simulator_device_id: uuid.UUID | None) -> str:
    if simulator_device_id is not None:
        return f"device-{simulator_device_id}"
    return f"project-{slugify(name)}"


def _storage_snapshot_dir(
    settings: Settings, project_key: str, revision: int, content_hash: str
) -> Path:
    return Path(settings.playbook_storage_dir) / project_key / f"{revision:04d}-{content_hash[:12]}"


def _write_snapshot_files(
    settings: Settings,
    *,
    project_key: str,
    revision: int,
    content_hash: str,
    manifest: dict[str, Any],
    html_text: str,
    pdf_bytes: bytes,
) -> Path:
    root = Path(settings.playbook_storage_dir)
    snapshot_dir = _storage_snapshot_dir(settings, project_key, revision, content_hash)
    temp_dir = root / project_key / f".tmp-{uuid.uuid4().hex}"
    try:
        root.mkdir(parents=True, exist_ok=True)
        temp_dir.mkdir(parents=True, exist_ok=False)
        manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True)
        (temp_dir / "manifest.json").write_text(manifest_text, encoding="utf-8")
        (temp_dir / "kit.json").write_text(
            json.dumps(manifest["kit"], ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        (temp_dir / "playbook.html").write_text(html_text, encoding="utf-8")
        (temp_dir / "playbook.pdf").write_bytes(pdf_bytes)
        if snapshot_dir.exists():
            shutil.rmtree(snapshot_dir)
        os.replace(temp_dir, snapshot_dir)
        return snapshot_dir
    except OSError as exc:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise PlaybookError(
            503,
            "Storage Playbook non disponibile",
            "Impossibile salvare il Playbook nello storage MagicBox. Riprova tra poco.",
            "playbook_storage_unavailable",
        ) from exc


def _cleanup_old_revisions(
    session: Session,
    settings: Settings,
    *,
    project_key: str,
    keep: int,
) -> None:
    rows = list(
        session.scalars(
            select(SimulatorPlaybook)
            .where(SimulatorPlaybook.project_key == project_key)
            .order_by(SimulatorPlaybook.revision.desc())
        ).all()
    )
    for old in rows[keep:]:
        if old.storage_path:
            try:
                path = Path(old.storage_path)
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
            except OSError:
                pass
        session.delete(old)


def create_playbook(
    session: Session,
    settings: Settings,
    *,
    name: str,
    hardware: str,
    firmware_version: str,
    language: str,
    code: str,
    components: list[dict[str, Any]],
    wires: list[dict[str, Any]],
    simulator_device_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> PlaybookOutcome:
    current = _now(now)
    template = template_for_hardware(session, hardware, firmware_version)
    if template is None:
        raise PlaybookError(
            422,
            "Template non disponibile",
            "Hardware o firmware non sono attivi nel catalogo per il Playbook.",
            "playbook_invalid_project",
            errors=["Hardware/firmware non presenti o non attivi nel catalogo."],
        )
    compatibility = validate_project_compatibility(
        hardware=hardware,
        firmware_version=firmware_version,
        language=language or template.language,
        code=code,
        circuit={"components": components, "wires": wires},
        require_circuit=True,
    )
    if not compatibility.valid or compatibility.robotfile is None:
        raise PlaybookError(
            422,
            "Progetto non compatibile",
            "Il circuito non è compatibile con hardware, firmware e RobotFile statico: "
            "correggi gli errori e riprova.",
            "playbook_invalid_project",
            errors=compatibility.errors,
        )
    if simulator_device_id is not None:
        sim_route = session.get(SimulatorDevice, simulator_device_id)
        if sim_route is None:
            raise PlaybookError(
                404,
                "Virtual device non trovato",
                f"Il virtual device {simulator_device_id} non esiste.",
                "playbook_device_not_found",
            )
        if sim_route.hardware != hardware or sim_route.firmware_version != firmware_version:
            raise PlaybookError(
                422,
                "Virtual device non compatibile",
                "Il virtual device selezionato non corrisponde a hardware/firmware del progetto.",
                "playbook_invalid_project",
            )

    project = {
        "name": name.strip(),
        "hardware": hardware,
        "firmware_version": firmware_version,
        "language": language or template.language,
        "code": code,
        "components": components,
        "wires": wires,
    }
    robotfile_hash = compatibility.robotfile.robotfile.content_hash
    content_hash = playbook_content_hash(project, robotfile_hash)
    project_key = _project_key(project["name"], simulator_device_id)
    latest = session.scalar(
        select(SimulatorPlaybook)
        .where(SimulatorPlaybook.project_key == project_key)
        .order_by(SimulatorPlaybook.revision.desc())
        .limit(1)
    )
    if latest is not None and latest.content_hash == content_hash:
        return PlaybookOutcome(row=latest, created=False)

    revision = (latest.revision + 1) if latest is not None else 1
    playbook_id = uuid.uuid4()
    generated_at = iso_utc(current)
    content = build_playbook_content(project)
    manifest: dict[str, Any] = {
        "playbook_id": str(playbook_id),
        "project_key": project_key,
        "simulator_device_id": str(simulator_device_id) if simulator_device_id else None,
        "revision": revision,
        "content_hash": content_hash,
        "robotfile_hash": robotfile_hash,
        "generated_at": generated_at,
        "project_name": project["name"],
        "hardware": hardware,
        "hardware_label": content["hardware_label"],
        "firmware_version": firmware_version,
        "language": project["language"],
        **{
            key: value
            for key, value in content.items()
            if key
            not in {
                "project_name",
                "hardware",
                "hardware_label",
                "firmware_version",
                "language",
            }
        },
        "files": {
            "manifest": "manifest.json",
            "html": "playbook.html",
            "pdf": "playbook.pdf",
            "kit": "kit.json",
        },
        "html_url": f"/api/v1/simulator/playbook/{playbook_id}/view",
        "pdf_url": f"/api/v1/simulator/playbook/{playbook_id}/pdf",
        "pdf_filename": f"playbook-{slugify(project['name'])}-r{revision}.pdf",
        "pdf_available": True,
    }
    html_text = render_playbook_html(manifest, project, playbook_id=str(playbook_id))
    html_bytes = html_text.encode("utf-8")
    pdf_bytes = render_playbook_pdf(manifest, project, playbook_id=str(playbook_id))
    html_hash = hashlib.sha256(html_bytes).hexdigest()
    pdf_hash = pdf_checksum(pdf_bytes)
    total_size = len(html_bytes) + len(pdf_bytes)
    manifest.update(
        {
            "html_checksum": html_hash,
            "pdf_checksum": pdf_hash,
            "size_bytes": total_size,
        }
    )
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")
    if len(manifest_bytes) > MAX_MANIFEST_BYTES:
        raise PlaybookError(
            422,
            "Playbook troppo grande",
            "Il Playbook generato supera il limite di dimensione consentito.",
            "playbook_invalid_project",
        )
    snapshot_dir = _write_snapshot_files(
        settings,
        project_key=project_key,
        revision=revision,
        content_hash=content_hash,
        manifest=manifest,
        html_text=html_text,
        pdf_bytes=pdf_bytes,
    )
    row = SimulatorPlaybook(
        id=playbook_id,
        project_key=project_key,
        simulator_device_id=simulator_device_id,
        revision=revision,
        content_hash=content_hash,
        project_name=project["name"],
        hardware=hardware,
        firmware_version=firmware_version,
        language=project["language"],
        robotfile_hash=robotfile_hash,
        manifest=manifest,
        html_text=html_text,
        html_checksum=html_hash,
        pdf_bytes=pdf_bytes,
        pdf_checksum=pdf_hash,
        size_bytes=total_size,
        storage_path=str(snapshot_dir),
        created_at=current,
    )
    try:
        session.add(row)
        session.flush()
        _cleanup_old_revisions(
            session,
            settings,
            project_key=project_key,
            keep=settings.playbook_retention_revisions,
        )
        session.commit()
    except Exception:
        session.rollback()
        shutil.rmtree(snapshot_dir, ignore_errors=True)
        raise
    session.refresh(row)
    return PlaybookOutcome(row=row, created=True)


def get_playbook(session: Session, playbook_id: uuid.UUID) -> SimulatorPlaybook:
    row = session.get(SimulatorPlaybook, playbook_id)
    if row is None:
        raise PlaybookError(
            404,
            "Playbook non trovato",
            f"Il Playbook {playbook_id} non esiste o è stato rimosso.",
            "playbook_not_found",
        )
    return row


def manifest_for_response(row: SimulatorPlaybook, *, created: bool | None = None) -> dict[str, Any]:
    manifest = dict(row.manifest)
    manifest["playbook_id"] = str(row.id)
    manifest["revision"] = row.revision
    manifest["pdf_available"] = True
    manifest["html_url"] = f"/api/v1/simulator/playbook/{row.id}/view"
    manifest["pdf_url"] = f"/api/v1/simulator/playbook/{row.id}/pdf"
    manifest.setdefault("pdf_filename", f"playbook-{slugify(row.project_name)}-r{row.revision}.pdf")
    if created is not None:
        manifest["created"] = created
    return manifest
