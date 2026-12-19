from __future__ import annotations

import io
import json

from pydantic import SecretStr
from pypdf import PdfReader
from sqlalchemy import select

from app.persistence.models import SimulatorPlaybook


def _template(client, hardware: str = "esp32", version: str = "1.0.0") -> dict:
    response = client.get("/api/v1/simulator/templates")
    assert response.status_code == 200
    return next(
        item
        for item in response.json()["items"]
        if item["hardware"] == hardware and item["firmware_version"] == version
    )


def _circuit(hardware: str = "esp32") -> dict:
    return {
        "components": [
            {
                "id": "board-1",
                "kind": "board",
                "x": 60,
                "y": 80,
                "rotation": 0,
                "label": hardware,
                "hardware": hardware,
                "properties": {"boardColor": "blue"},
            },
            {
                "id": "breadboard-1",
                "kind": "breadboard",
                "x": 380,
                "y": 100,
                "rotation": 0,
                "label": "Breadboard",
                "properties": {"breadboardColor": "white"},
            },
            {
                "id": "resistor-1",
                "kind": "resistor",
                "x": 760,
                "y": 120,
                "rotation": 0,
                "label": "220 Ω",
                "properties": {"resistanceOhm": 220},
            },
            {
                "id": "led-1",
                "kind": "led",
                "x": 950,
                "y": 100,
                "rotation": 0,
                "label": "LED",
                "properties": {"color": "red"},
            },
            {
                "id": "button-1",
                "kind": "pushbutton",
                "x": 480,
                "y": 340,
                "rotation": 0,
                "label": "Pulsante",
                "pressed": False,
                "properties": {"color": "red", "contactType": "NO"},
            },
        ],
        "wires": [
            {
                "id": "wire-1",
                "from": {"componentId": "board-1", "portId": "D1"},
                "to": {"componentId": "resistor-1", "portId": "p1"},
                "color": "#dc2626",
            },
            {
                "id": "wire-2",
                "from": {"componentId": "resistor-1", "portId": "p2"},
                "to": {"componentId": "led-1", "portId": "a"},
                "color": "#f59e0b",
            },
            {
                "id": "wire-3",
                "from": {"componentId": "led-1", "portId": "k"},
                "to": {"componentId": "board-1", "portId": "GND"},
                "color": "#16a34a",
            },
            {
                "id": "wire-4",
                "from": {"componentId": "button-1", "portId": "p1"},
                "to": {"componentId": "board-1", "portId": "D2"},
                "color": "#0b5cad",
            },
            {
                "id": "wire-5",
                "from": {"componentId": "button-1", "portId": "p2"},
                "to": {"componentId": "board-1", "portId": "GND"},
                "color": "#0b5cad",
            },
            {
                "id": "wire-6",
                "from": {"componentId": "board-1", "portId": "3V3"},
                "to": {"componentId": "resistor-1", "portId": "p1"},
                "color": "#dc2626",
            },
        ],
    }


def _payload_by_client(client, **overrides) -> dict:
    template = _template(client)
    payload = {
        "name": "Serra intelligente",
        "hardware": "esp32",
        "firmware_version": "1.0.0",
        "language": "c",
        "code": template["code"],
        "components": _circuit()["components"],
        "wires": _circuit()["wires"],
    }
    payload.update(overrides)
    return payload


def test_playbook_generates_dynamic_kit_steps_html_pdf_and_reuses_snapshot(
    client, settings, session_factory, tmp_path
) -> None:
    settings.playbook_storage_dir = str(tmp_path / "playbooks")
    payload = _payload_by_client(client)
    response = client.post("/api/v1/simulator/playbook", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["created"] is True
    assert body["revision"] == 1
    assert body["project_name"] == "Serra intelligente"
    assert body["hardware"] == "esp32"
    assert body["firmware_version"] == "1.0.0"
    assert body["language"] == "c"
    assert len(body["content_hash"]) == 64
    assert body["kit_count"] == 5 + 6
    assert body["steps_count"] >= 10
    assert body["pdf_available"] is True
    assert body["pdf_filename"].startswith("playbook-serra-intelligente-r1")
    kit_items = {item["label"]: item for group in body["kit"] for item in group["items"]}
    assert "Scheda ESP32" in kit_items
    assert "Breadboard 30 × 10" in kit_items
    assert "LED rosso" in kit_items
    assert "Resistore 220 Ω" in kit_items
    assert "Pulsante a pressione" in kit_items
    assert kit_items["Fili jumper"]["quantity"] == 6
    assert "rosso ×2" in kit_items["Fili jumper"]["detail"]
    assert body["extra_pieces"] == []
    assert body["warnings"] == []
    step_titles = [step["title"] for step in body["steps"]]
    assert step_titles[0] == "Prepara il banco di lavoro"
    assert any("Inserisci il LED rosso nella breadboard" in title for title in step_titles)
    assert any("Inserisci il resistore 220 Ω nella breadboard" in title for title in step_titles)
    assert any("Inserisci il pulsante nella breadboard" in title for title in step_titles)
    assert step_titles[-1] == "Controlla tutto il montaggio"
    assert body["steps"][-1]["checks"]

    playbook_id = body["playbook_id"]
    storage_root = tmp_path / "playbooks"
    snapshot_dirs = list((storage_root / "project-serra-intelligente").iterdir())
    assert len(snapshot_dirs) == 1
    snapshot = snapshot_dirs[0]
    assert (snapshot / "manifest.json").is_file()
    assert (snapshot / "playbook.html").is_file()
    assert (snapshot / "playbook.pdf").is_file()
    assert (snapshot / "kit.json").is_file()
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["playbook_id"] == playbook_id
    assert manifest["kit_count"] == 11
    html_text = (snapshot / "playbook.html").read_text(encoding="utf-8")
    assert "<title>Playbook · Serra intelligente — Device Manager</title>" in html_text
    assert "Kit del circuito: 11 pezzi" in html_text
    assert "LED rosso" in html_text
    assert "Passo 1 di" in html_text
    assert "Ho fatto questo passo" in html_text
    assert "Accendi e gioca" in html_text
    assert "ASSEMBLY" not in html_text
    assert "Dove va il pulsante" in html_text
    assert "Dove va il resistore 220 Ω" in html_text
    assert "Dove va il LED rosso" in html_text
    assert "Inserisci il pulsante nella breadboard" in html_text
    assert "NUOVO · Pulsante a pressione" in html_text
    assert "Vista ingrandita" in html_text
    assert "Pulsante momentaneo" not in html_text
    assert "<script" not in html_text.lower()
    assert "http://" not in html_text and "https://" not in html_text
    assert "@media print" in html_text
    pdf_bytes = (snapshot / "playbook.pdf").read_bytes()
    assert pdf_bytes.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == body["page_count"]
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Serra intelligente" in extracted
    assert "Kit del circuito" in extracted
    assert "Accendi e gioca" in extracted
    assert "DOVE VA IL PULSANTE" in extracted.upper()
    assert "Pulsante a pressione" in extracted
    assert "ASSEMBLY" not in extracted

    manifest_resp = client.get(f"/api/v1/simulator/playbook/{playbook_id}")
    assert manifest_resp.status_code == 200
    assert manifest_resp.json()["kit_count"] == 11
    view = client.get(f"/api/v1/simulator/playbook/{playbook_id}/view")
    assert view.status_code == 200
    assert view.headers["content-type"].startswith("text/html")
    assert "style-src 'unsafe-inline'" in view.headers["content-security-policy"]
    assert view.headers["x-content-type-options"] == "nosniff"
    assert "Serra intelligente" in view.text
    pdf = client.get(f"/api/v1/simulator/playbook/{playbook_id}/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert 'filename="playbook-serra-intelligente-r1.pdf"' in pdf.headers["content-disposition"]
    assert pdf.content == pdf_bytes

    reused = client.post("/api/v1/simulator/playbook", json=payload)
    assert reused.status_code == 200
    reused_body = reused.json()
    assert reused_body["created"] is False
    assert reused_body["playbook_id"] == playbook_id
    assert reused_body["revision"] == 1
    assert len(list((storage_root / "project-serra-intelligente").iterdir())) == 1

    changed = _circuit()
    changed["components"][3]["properties"]["color"] = "blue"
    second = client.post(
        "/api/v1/simulator/playbook",
        json=_payload_by_client(client, components=changed["components"], wires=changed["wires"]),
    )
    assert second.status_code == 201, second.text
    second_body = second.json()
    assert second_body["revision"] == 2
    assert second_body["playbook_id"] != playbook_id
    assert second_body["content_hash"] != body["content_hash"]
    second_html = client.get(f"/api/v1/simulator/playbook/{second_body['playbook_id']}/view").text
    assert "LED blu" in second_html
    assert "LED rosso" not in second_html

    missing = client.get("/api/v1/simulator/playbook/00000000-0000-4000-8000-000000000001")
    assert missing.status_code == 404
    assert missing.json()["code"] == "playbook_not_found"
    with session_factory() as session:
        rows = session.scalars(select(SimulatorPlaybook)).all()
        assert len(rows) == 2


def test_playbook_marks_unconnected_widgets_as_extra_and_ignores_steps(
    client, settings, tmp_path
) -> None:
    settings.playbook_storage_dir = str(tmp_path / "playbooks")
    circuit = _circuit()
    circuit["components"].append(
        {
            "id": "button-extra",
            "kind": "pushbutton",
            "x": 700,
            "y": 420,
            "rotation": 0,
            "label": "Pulsante extra",
            "properties": {"color": "green", "contactType": "NC"},
        }
    )
    response = client.post(
        "/api/v1/simulator/playbook",
        json=_payload_by_client(client, components=circuit["components"], wires=circuit["wires"]),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["kit_count"] == 6 + 6
    assert any("Pulsante a pressione (chiuso a riposo)" in label for label in body["extra_pieces"])
    assert body["warnings"] and "extra non collegati" in body["warnings"][0]
    extra_groups = [group for group in body["kit"] if group["id"] == "extra"]
    assert extra_groups and extra_groups[0]["items"][0]["extra"] is True
    html_text = client.get(f"/api/v1/simulator/playbook/{body['playbook_id']}/view").text
    assert "Pezzi extra nel banco" in html_text
    assert "Pulsante a pressione (chiuso a riposo)" in html_text
    # No assembly step was generated for the unconnected widget.
    assert not any("extra" in step["id"] for step in body["steps"])


def test_playbook_rejects_incompatible_projects_and_storage_failures(
    client, settings, session_factory, tmp_path
) -> None:
    settings.playbook_storage_dir = str(tmp_path / "playbooks")
    template = _template(client)
    bad_board = _circuit()
    bad_board["components"][0]["hardware"] = "rpi_pico"
    response = client.post(
        "/api/v1/simulator/playbook",
        json=_payload_by_client(
            client, components=bad_board["components"], wires=bad_board["wires"]
        ),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "playbook_invalid_project"
    assert any("Board `board-1` incompatibile" in err for err in response.json()["errors"])

    robotfile_line = next(
        line
        for line in template["code"].splitlines(keepends=True)
        if line.startswith("static const char ROBOTFILE_YAML")
    )
    missing_rf = template["code"].replace(robotfile_line, "", 1)
    response = client.post(
        "/api/v1/simulator/playbook", json=_payload_by_client(client, code=missing_rf)
    )
    assert response.status_code == 422
    assert any("RobotFile statico mancante" in err for err in response.json()["errors"])

    response = client.post(
        "/api/v1/simulator/playbook",
        json=_payload_by_client(client, language="cpp", code="void setup() {}"),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "playbook_invalid_project"

    response = client.post(
        "/api/v1/simulator/playbook",
        json=_payload_by_client(client, components=[{"id": "bad"}]),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "playbook_invalid_project"

    response = client.post(
        "/api/v1/simulator/playbook",
        json=_payload_by_client(client, hardware="MISSING_BOARD"),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "playbook_invalid_project"

    with session_factory() as session:
        assert session.scalars(select(SimulatorPlaybook)).all() == []

    blocked = tmp_path / "blocked-storage"
    blocked.write_text("not a directory", encoding="utf-8")
    settings.playbook_storage_dir = str(blocked)
    response = client.post("/api/v1/simulator/playbook", json=_payload_by_client(client))
    assert response.status_code == 503
    assert response.json()["code"] == "playbook_storage_unavailable"
    with session_factory() as session:
        assert session.scalars(select(SimulatorPlaybook)).all() == []


def test_playbook_retention_keeps_latest_revisions_and_removes_old_files(
    client, settings, session_factory, tmp_path
) -> None:
    settings.playbook_storage_dir = str(tmp_path / "playbooks")
    settings.playbook_retention_revisions = 2
    project = _circuit()
    ids = []
    for index, color in enumerate(("red", "green", "blue"), start=1):
        project["components"][3]["properties"]["color"] = color
        response = client.post(
            "/api/v1/simulator/playbook",
            json=_payload_by_client(
                client, components=project["components"], wires=project["wires"]
            ),
        )
        assert response.status_code == 201, response.text
        assert response.json()["revision"] == index
        ids.append(response.json()["playbook_id"])
    with session_factory() as session:
        rows = session.scalars(select(SimulatorPlaybook).order_by(SimulatorPlaybook.revision)).all()
        assert [row.revision for row in rows] == [2, 3]
        assert [str(row.id) for row in rows] == ids[1:]
    snapshot_dirs = sorted((tmp_path / "playbooks" / "project-serra-intelligente").iterdir())
    assert len(snapshot_dirs) == 2
    assert client.get(f"/api/v1/simulator/playbook/{ids[0]}/view").status_code == 404


class _FakeS3Client:
    def __init__(self, *, missing_bucket_first: bool = False, fail_put: bool = False) -> None:
        self.objects: dict[str, dict] = {}
        self.buckets_created: list[str] = []
        self.deleted: list[str] = []
        self.missing_bucket_first = missing_bucket_first
        self.fail_put = fail_put

    def put_object(self, *, Bucket, Key, Body, ContentType):
        from botocore.exceptions import ClientError

        if self.fail_put:
            raise RuntimeError("s3 down")
        if self.missing_bucket_first:
            self.missing_bucket_first = False
            raise ClientError(
                {"Error": {"Code": "NoSuchBucket", "Message": "missing"}},
                "PutObject",
            )
        self.objects[Key] = {
            "bucket": Bucket,
            "body": bytes(Body),
            "content_type": ContentType,
        }

    def create_bucket(self, **kwargs):
        self.buckets_created.append(kwargs["Bucket"])

    def delete_object(self, *, Bucket, Key):
        self.deleted.append(f"{Bucket}/{Key}")
        self.objects.pop(Key, None)


def test_playbook_saves_snapshot_to_magicbox_s3_storage_and_serves_it(
    client, settings, session_factory, monkeypatch
) -> None:
    from app.simulator import playbook_store as store_module

    fake = _FakeS3Client()
    monkeypatch.setattr(
        store_module.S3PlaybookStore, "_build_client", lambda self: fake, raising=True
    )
    settings.playbook_storage_backend = "s3"
    settings.playbook_s3_endpoint = "https://magicbox.local:9100"
    settings.playbook_s3_bucket = "device-manager-playbooks"
    settings.playbook_s3_prefix = "device-manager/playbooks"
    settings.playbook_s3_access_key = "test-access"
    settings.playbook_s3_secret_key = SecretStr("test-secret")
    settings.playbook_s3_ca_path = ""

    payload = _payload_by_client(client)
    response = client.post("/api/v1/simulator/playbook", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    content_hash = body["content_hash"]
    expected_path = (
        "s3://device-manager-playbooks/device-manager/playbooks/"
        f"project-serra-intelligente/0001-{content_hash[:12]}"
    )
    assert body["storage"] == {"backend": "s3", "path": expected_path}
    assert fake.buckets_created == []
    expected_keys = {
        f"device-manager/playbooks/project-serra-intelligente/0001-{content_hash[:12]}/{name}"
        for name in ("manifest.json", "kit.json", "playbook.html", "playbook.pdf")
    }
    assert set(fake.objects) == expected_keys
    manifest_key = next(key for key in fake.objects if key.endswith("manifest.json"))
    manifest_object = json.loads(fake.objects[manifest_key]["body"])
    assert manifest_object["storage"] == {"backend": "s3", "path": expected_path}
    assert manifest_object["kit_count"] == body["kit_count"]
    pdf_key = next(key for key in fake.objects if key.endswith("playbook.pdf"))
    assert fake.objects[pdf_key]["body"].startswith(b"%PDF-")
    assert fake.objects[pdf_key]["content_type"] == "application/pdf"
    html_key = next(key for key in fake.objects if key.endswith("playbook.html"))
    assert b"Playbook del circuito" in fake.objects[html_key]["body"]

    with session_factory() as session:
        row = session.scalars(select(SimulatorPlaybook)).one()
        assert row.storage_path == expected_path

    view = client.get(body["html_url"])
    assert view.status_code == 200
    assert "Kit del circuito" in view.text
    pdf = client.get(body["pdf_url"])
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")

    reused = client.post("/api/v1/simulator/playbook", json=payload)
    assert reused.status_code == 200
    assert reused.json()["playbook_id"] == body["playbook_id"]
    assert set(fake.objects) == expected_keys


def test_playbook_s3_creates_bucket_when_missing_and_cleans_failed_uploads(
    client, settings, session_factory, monkeypatch
) -> None:
    from app.simulator import playbook_store as store_module

    fake = _FakeS3Client(missing_bucket_first=True)
    monkeypatch.setattr(
        store_module.S3PlaybookStore, "_build_client", lambda self: fake, raising=True
    )
    settings.playbook_storage_backend = "s3"
    settings.playbook_s3_bucket = "device-manager-playbooks"
    settings.playbook_s3_prefix = "device-manager/playbooks"
    settings.playbook_s3_access_key = "test-access"
    settings.playbook_s3_secret_key = SecretStr("test-secret")
    settings.playbook_s3_ca_path = ""

    created = client.post("/api/v1/simulator/playbook", json=_payload_by_client(client))
    assert created.status_code == 201, created.text
    assert fake.buckets_created == ["device-manager-playbooks"]
    assert len(fake.objects) == 4

    failing = _FakeS3Client(fail_put=True)
    monkeypatch.setattr(
        store_module.S3PlaybookStore, "_build_client", lambda self: failing, raising=True
    )
    project = _circuit()
    project["components"][3]["properties"]["color"] = "green"
    failed = client.post(
        "/api/v1/simulator/playbook",
        json=_payload_by_client(client, components=project["components"], wires=project["wires"]),
    )
    assert failed.status_code == 503
    assert failed.json()["code"] == "playbook_storage_unavailable"
    with session_factory() as session:
        rows = session.scalars(select(SimulatorPlaybook)).all()
        assert len(rows) == 1
        assert rows[0].revision == 1


def test_playbook_s3_requires_credentials_and_https(client, settings, session_factory) -> None:
    settings.playbook_storage_backend = "s3"
    settings.playbook_s3_access_key = ""
    settings.playbook_s3_secret_key = SecretStr("")
    response = client.post("/api/v1/simulator/playbook", json=_payload_by_client(client))
    assert response.status_code == 503
    assert response.json()["code"] == "playbook_storage_unavailable"

    settings.playbook_s3_access_key = "test-access"
    settings.playbook_s3_secret_key = SecretStr("test-secret")
    settings.playbook_s3_endpoint = "http://magicbox.local:9100"
    response = client.post("/api/v1/simulator/playbook", json=_payload_by_client(client))
    assert response.status_code == 503
    with session_factory() as session:
        assert session.scalars(select(SimulatorPlaybook)).all() == []


def test_playbook_mounted_starter_shows_exact_breadboard_holes_zoom_and_pdf(
    client, settings, tmp_path
) -> None:
    from app.simulator.boards import breadboard_ports

    settings.playbook_storage_dir = str(tmp_path / "playbooks")
    _template(client)
    occupied = {
        "C4": ("resistor-1", "p1"),
        "C11": ("resistor-1", "p2"),
        "C14": ("button-1", "p1"),
        "C17": ("button-1", "p2"),
        "C20": ("led-1", "a"),
        "C22": ("led-1", "k"),
    }
    holes = [
        {
            "id": hole,
            "occupant": (
                {"componentId": occupied[hole][0], "portId": occupied[hole][1]}
                if hole in occupied
                else None
            ),
        }
        for hole in breadboard_ports(10, 30)
    ]
    components = [
        {
            "id": "board-1",
            "kind": "board",
            "x": 32,
            "y": 112,
            "rotation": 0,
            "hardware": "esp32",
            "properties": {"boardColor": "blue"},
        },
        {
            "id": "breadboard-1",
            "kind": "breadboard",
            "x": 336,
            "y": 300,
            "rotation": 0,
            "label": "Breadboard",
            "properties": {
                "breadboardColor": "white",
                "rows": 10,
                "columns": 30,
                "orientation": "horizontal",
                "showLabels": True,
            },
            "holes": holes,
        },
        {
            "id": "resistor-1",
            "kind": "resistor",
            "x": 415,
            "y": 366,
            "rotation": 0,
            "properties": {"resistanceOhm": 220},
        },
        {
            "id": "led-1",
            "kind": "led",
            "x": 635,
            "y": 300,
            "rotation": 0,
            "properties": {"color": "red"},
        },
        {
            "id": "button-1",
            "kind": "pushbutton",
            "x": 545,
            "y": 320,
            "rotation": 0,
            "properties": {"color": "red", "contactType": "NO"},
        },
    ]
    wires = [
        {
            "id": "wire-1",
            "from": {"componentId": "board-1", "portId": "3V3"},
            "to": {"componentId": "resistor-1", "portId": "p1"},
            "color": "#dc2626",
        },
        {
            "id": "wire-2",
            "from": {"componentId": "resistor-1", "portId": "p2"},
            "to": {"componentId": "button-1", "portId": "p1"},
            "color": "#f59e0b",
        },
        {
            "id": "wire-3",
            "from": {"componentId": "button-1", "portId": "p2"},
            "to": {"componentId": "led-1", "portId": "a"},
            "color": "#0b5cad",
        },
        {
            "id": "wire-4",
            "from": {"componentId": "led-1", "portId": "k"},
            "to": {"componentId": "breadboard-1", "portId": "T-15"},
            "color": "#16a34a",
        },
        {
            "id": "wire-5",
            "from": {"componentId": "breadboard-1", "portId": "T-1"},
            "to": {"componentId": "board-1", "portId": "GND"},
            "color": "#16a34a",
        },
    ]
    response = client.post(
        "/api/v1/simulator/playbook",
        json=_payload_by_client(client, components=components, wires=wires),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    steps = {step["id"]: step for step in body["steps"]}
    button_step = steps["place-button-1"]
    assert button_step["title"] == "Inserisci il pulsante nella breadboard"
    assert button_step["phase"] == "assembly"
    assert button_step["dove"]["title"] == "Dove va il pulsante"
    assert [entry["hole"] for entry in button_step["dove"]["holes"]] == ["C14", "C17"]
    assert [entry["role"] for entry in button_step["dove"]["holes"]] == ["Piede 1", "Piede 2"]
    assert "C14" in button_step["instruction"]
    assert "C17" in button_step["instruction"]
    assert "colonne 14 e 17" in button_step["instruction"]
    assert button_step["coords"] == [
        "Piede 1 → foro C14",
        "Piede 2 → foro C17",
    ]
    resistor_step = steps["place-resistor-1"]
    assert [entry["hole"] for entry in resistor_step["dove"]["holes"]] == ["C4", "C11"]
    led_step = steps["place-led-1"]
    assert [entry["hole"] for entry in led_step["dove"]["holes"]] == ["C20", "C22"]
    assert [entry["role"] for entry in led_step["dove"]["holes"]] == [
        "Gamba lunga (+)",
        "Gamba corta (−)",
    ]
    wire_steps = [step for step in body["steps"] if step["id"].startswith("wire-")]
    coordinates = [step["coords"][0] for step in wire_steps]
    assert "3V3 → A4" in coordinates
    assert "A11 → A14" in coordinates
    assert "A17 → A20" in coordinates
    assert "A22 → T-15" in coordinates
    assert "T-1 → GND" in coordinates
    for step in wire_steps:
        assert "∞" not in step["instruction"]
        assert "foro" in step["instruction"] or "pin" in step["instruction"]

    html_text = client.get(f"/api/v1/simulator/playbook/{body['playbook_id']}/view").text
    assert "Montaggio" in html_text
    assert "ASSEMBLY" not in html_text
    assert "Preparazione" in html_text
    assert "Controllo finale" in html_text
    assert "Dove va il pulsante" in html_text
    assert "Piede 1 · riga C, colonna 14" in html_text
    assert "Piede 2 · riga C, colonna 17" in html_text
    assert "NUOVO · Pulsante a pressione" in html_text
    assert "Inserisci il pulsante nella breadboard" in html_text
    assert "Il corpo resta sopra la basetta" in html_text
    assert "Pulsante momentaneo" not in html_text
    assert html_text.count('class="scene placement-scene"') == 3
    assert "Giallo = dove infilare" in html_text
    assert "Vista ingrandita" in html_text
    assert "foro C14" in html_text and "foro C17" in html_text
    assert "foro A4" in html_text and "foro A22" in html_text
    expected_aria = (
        'aria-label="Dove va il pulsante: Piede 1 nel foro C14 (riga C, colonna 14), '
        'Piede 2 nel foro C17 (riga C, colonna 17)"'
    )
    assert expected_aria in html_text

    pdf = client.get(f"/api/v1/simulator/playbook/{body['playbook_id']}/pdf")
    assert pdf.status_code == 200
    reader = PdfReader(io.BytesIO(pdf.content))
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "DOVE VA IL PULSANTE" in extracted.upper()
    assert "C14" in extracted and "C17" in extracted
    assert "Pulsante a pressione" in extracted
    assert "ASSEMBLY" not in extracted
    assert "Inserisci il pulsante nella breadboard" in extracted
