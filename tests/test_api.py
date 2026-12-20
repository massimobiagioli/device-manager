from __future__ import annotations

import copy
import uuid
from datetime import timedelta

from fastapi.testclient import TestClient

from app.config import Settings
from app.descriptor import canonical_json, parse_robotfile_yaml
from app.main import create_app
from app.messaging.worker import IngestWorker
from app.persistence.models import Device, RobotFileVersion
from app.state.service import update_worker_heartbeat
from tests.support import (
    MemoryQueue,
    RecordingPublisher,
    enroll_envelope,
    heartbeat_envelope,
    register_envelope,
)


def _seed_enroll(session_factory, settings, robotfile, clock, hardware_uid="esp32-api-000001"):
    publisher = RecordingPublisher()
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope(hardware_uid, robotfile.canonical))
    queue.drain(worker)
    payload = publisher.published[-1][1]
    return uuid.UUID(payload["device_id"]), payload.get("device_token"), publisher


def _assert_problem(response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["status"] == status
    assert body["code"] == code
    assert body["title"]
    assert body["detail"]
    assert "type" in body


def test_health_reports_database_queue_and_worker(
    session_factory, settings, clock, robotfile
) -> None:
    app = create_app(
        settings,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["checks"]["database"]["status"] == "ok"
        assert body["checks"]["queue"]["status"] == "ok"
        assert body["worker"]["status"] == "unknown"
        assert body["worker"]["alive"] is False

        with session_factory() as session:
            update_worker_heartbeat(session, settings, now=clock.current)
        body = client.get("/health").json()
        assert body["worker"]["alive"] is True
        assert body["worker"]["status"] == "ok"

        clock.advance(31)
        body = client.get("/health").json()
        assert body["worker"]["alive"] is False
        assert body["worker"]["status"] == "stale"


def test_health_returns_503_when_queue_or_database_unavailable(
    session_factory, settings, clock, tmp_path
) -> None:
    app = create_app(
        settings,
        session_factory=session_factory,
        queue_health_check=lambda: (False, "broker down"),
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "unavailable"
        assert body["checks"]["queue"]["status"] == "error"

    broken_settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'missing' / 'nope.db'}",
        run_migrations_on_startup=False,
    )
    app = create_app(
        broken_settings,
        session_factory=None,
        queue_health_check=lambda: (True, "ok"),
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 503
        body = response.json()
        assert body["checks"]["database"]["status"] == "error"


def test_empty_list_and_device_detail_after_enrollment(
    client, settings, session_factory, robotfile, clock
) -> None:
    response = client.get("/api/v1/devices")
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}

    device_id, token, _ = _seed_enroll(session_factory, settings, robotfile, clock)
    response = client.get("/api/v1/devices")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["id"] == str(device_id)
    assert item["hardware_uid"] == "esp32-api-000001"
    assert item["hardware"] == "esp32"
    assert item["firmware_version"] == "1.0.0"
    assert item["status"] == "active"
    assert item["online"] is False
    assert item["descriptor_version"] == 1
    assert item["last_seen_at"] is None
    assert "active_descriptor" not in item
    assert token not in response.text

    response = client.get(f"/api/v1/devices/{device_id}")
    assert response.status_code == 200
    detail = response.json()
    assert detail["id"] == str(device_id)
    assert detail["online"] is False
    assert detail["state"] == "offline"
    assert detail["descriptor_version"] == 1
    assert detail["active_descriptor"]["version"] == 1
    assert detail["active_descriptor"]["content_hash"] == robotfile.content_hash
    assert detail["active_descriptor"]["parsed"]["name"] == "greenhouse-thermostat"
    assert detail["last_command"] is None
    assert token not in response.text

    response = client.get(f"/api/v1/devices/{device_id}/descriptors")
    assert response.status_code == 200
    descriptors = response.json()
    assert descriptors["total"] == 1
    assert descriptors["items"][0]["version"] == 1
    assert descriptors["items"][0]["is_active"] is True
    assert "parsed" not in descriptors["items"][0]

    response = client.get(f"/api/v1/devices/{device_id}/messages")
    assert response.status_code == 200
    messages = response.json()
    assert messages["total"] == 1
    row = messages["items"][0]
    assert row["kind"] == "enroll"
    assert row["outcome"] == "ok"
    assert row["device_id"] == str(device_id)
    assert token not in response.text


def test_descriptor_robotfile_download(client, settings, session_factory, robotfile, clock) -> None:
    device_id, token, _ = _seed_enroll(session_factory, settings, robotfile, clock)
    detail = client.get(f"/api/v1/devices/{device_id}").json()
    descriptor_id = detail["active_descriptor"]["id"]

    response = client.get(f"/api/v1/devices/{device_id}/descriptors/{descriptor_id}/robotfile")
    assert response.status_code == 200
    with session_factory() as session:
        stored = session.get(RobotFileVersion, uuid.UUID(descriptor_id))
        assert stored is not None
        raw = stored.raw_yaml
    assert not raw.lstrip().startswith(("{", "["))
    assert response.headers["content-type"].startswith("application/yaml")
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="greenhouse-thermostat-v1.robot.yaml"'
    )
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert response.text == raw
    assert "greenhouse-thermostat" in response.text
    parsed = parse_robotfile_yaml(response.text)
    assert parsed.name == "greenhouse-thermostat"
    assert parsed.content_hash == robotfile.content_hash
    assert token not in response.text

    missing = uuid.uuid4()
    _assert_problem(
        client.get(f"/api/v1/devices/{device_id}/descriptors/{missing}/robotfile"),
        404,
        "descriptor_not_found",
    )
    _assert_problem(
        client.get(f"/api/v1/devices/{uuid.uuid4()}/descriptors/{descriptor_id}/robotfile"),
        404,
        "device_not_found",
    )


def test_descriptor_robotfile_download_normalizes_legacy_json_to_yaml(
    client, settings, session_factory, robotfile, clock
) -> None:
    device_id, token, _ = _seed_enroll(session_factory, settings, robotfile, clock)
    detail = client.get(f"/api/v1/devices/{device_id}").json()
    descriptor_id = detail["active_descriptor"]["id"]
    with session_factory() as session:
        stored = session.get(RobotFileVersion, uuid.UUID(descriptor_id))
        assert stored is not None
        stored.raw_yaml = canonical_json(stored.parsed)
        session.commit()

    response = client.get(f"/api/v1/devices/{device_id}/descriptors/{descriptor_id}/robotfile")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/yaml")
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="greenhouse-thermostat-v1.robot.yaml"'
    )
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert not response.text.lstrip().startswith(("{", "["))
    parsed = parse_robotfile_yaml(response.text)
    assert parsed.name == "greenhouse-thermostat"
    assert parsed.content_hash == robotfile.content_hash
    assert token not in response.text


def test_device_filters_pagination_and_validation(
    client, settings, session_factory, robotfile, clock
) -> None:
    device_1, _, _ = _seed_enroll(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-api-000001"
    )
    device_2, _, _ = _seed_enroll(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-api-000002"
    )
    publisher = RecordingPublisher()
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    queue.enqueue_topic(f"dm/v1/{device_1}/up/heartbeat", heartbeat_envelope(device_1))
    queue.drain(worker)
    with session_factory() as session:
        session.get(Device, device_2).status = "disabled"
        session.commit()

    response = client.get("/api/v1/devices", params={"online": "true"})
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [str(device_1)]

    response = client.get("/api/v1/devices", params={"online": "false"})
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [str(device_2)]

    response = client.get("/api/v1/devices", params={"status": "disabled"})
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [str(device_2)]

    response = client.get("/api/v1/devices", params={"hardware": "rpi_pico"})
    assert response.json()["total"] == 0

    response = client.get("/api/v1/devices", params={"firmware_version": "1.0.0"})
    assert response.json()["total"] == 2

    response = client.get("/api/v1/devices", params={"limit": 1, "offset": 1})
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 2
    assert page["limit"] == 1
    assert page["offset"] == 1
    assert len(page["items"]) == 1

    _assert_problem(client.get("/api/v1/devices", params={"limit": 1000}), 422, "invalid_query")
    _assert_problem(client.get("/api/v1/devices", params={"status": "weird"}), 422, "invalid_query")


def test_device_search_matches_name_or_device_code(
    client, settings, session_factory, robotfile, clock
) -> None:
    device_a, _, _ = _seed_enroll(
        session_factory, settings, robotfile, clock, hardware_uid="sim-f1a6f4bcaf27"
    )
    device_b, _, _ = _seed_enroll(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-api-000002"
    )
    with session_factory() as session:
        row_a = session.get(Device, device_a)
        row_b = session.get(Device, device_b)
        assert row_a is not None and row_b is not None
        row_a.name = "Banco prova C bare-metal"
        row_b.name = "Serra 100% reale"
        session.commit()

    def ids(query: str) -> list[str]:
        response = client.get("/api/v1/devices", params={"q": query})
        assert response.status_code == 200, response.text
        return sorted(item["id"] for item in response.json()["items"])

    # Device code, partial and case-insensitive.
    assert ids("F1A6F4") == [str(device_a)]
    assert ids("sim-") == [str(device_a)]
    # Name, partial and case-insensitive.
    assert ids("banco prova") == [str(device_a)]
    assert ids("serra") == [str(device_b)]
    # LIKE wildcards are literal characters, not patterns.
    assert ids("100%") == [str(device_b)]
    assert ids("%") == [str(device_b)]
    assert ids("_") == []
    # Blank search is ignored; no match returns an empty page.
    assert ids("   ") == sorted([str(device_a), str(device_b)])
    assert ids("nessuno") == []
    # Combines with the other filters.
    response = client.get("/api/v1/devices", params={"q": "sim-", "status": "disabled"})
    assert response.json()["total"] == 0

    _assert_problem(client.get("/api/v1/devices", params={"q": "x" * 65}), 422, "invalid_query")


def test_device_sorting_and_validation(client, settings, session_factory, robotfile, clock) -> None:
    device_a, _, _ = _seed_enroll(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-api-000001"
    )
    device_b, _, _ = _seed_enroll(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-api-000002"
    )
    with session_factory() as session:
        row_a = session.get(Device, device_a)
        row_b = session.get(Device, device_b)
        assert row_a is not None and row_b is not None
        row_a.name = "Zeta"
        row_b.name = "Alfa"
        row_a.hardware = "esp32"
        row_b.hardware = "rpi_pico"
        row_a.firmware_version = "1.10.0"
        row_b.firmware_version = "1.2.0"
        row_a.status = "disabled"
        row_a.last_seen_at = clock.current - timedelta(seconds=10)
        row_b.last_seen_at = clock.current
        session.commit()

    def ids(params: dict[str, object]) -> list[str]:
        response = client.get("/api/v1/devices", params=params)
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()["items"]]

    assert ids({"sort": "name", "order": "asc"}) == [str(device_b), str(device_a)]
    assert ids({"sort": "name", "order": "desc"}) == [str(device_a), str(device_b)]
    assert ids({"sort": "hardware", "order": "asc"}) == [str(device_a), str(device_b)]
    assert ids({"sort": "firmware_version", "order": "asc"}) == [str(device_b), str(device_a)]
    assert ids({"sort": "status", "order": "asc"}) == [str(device_a), str(device_b)]
    assert ids({"sort": "status", "order": "desc"}) == [str(device_b), str(device_a)]
    assert ids({"sort": "last_seen_at", "order": "asc"}) == [str(device_a), str(device_b)]
    assert ids({"sort": "last_seen_at", "order": "desc"}) == [str(device_b), str(device_a)]

    page = client.get(
        "/api/v1/devices",
        params={"sort": "name", "order": "desc", "limit": 1, "offset": 0},
    ).json()
    assert page["total"] == 2
    assert [item["id"] for item in page["items"]] == [str(device_a)]

    _assert_problem(
        client.get("/api/v1/devices", params={"sort": "password"}), 422, "invalid_query"
    )
    _assert_problem(
        client.get("/api/v1/devices", params={"sort": "name", "order": "sideways"}),
        422,
        "invalid_query",
    )


def test_message_filters_and_problem_responses(
    client, settings, session_factory, robotfile, clock
) -> None:
    device_id, _, _ = _seed_enroll(session_factory, settings, robotfile, clock)
    clock.advance(5)
    publisher = RecordingPublisher()
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    queue.enqueue_topic(f"dm/v1/{device_id}/up/heartbeat", heartbeat_envelope(device_id))
    queue.drain(worker)

    response = client.get(f"/api/v1/devices/{device_id}/messages", params={"kind": "heartbeat"})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["kind"] == "heartbeat"

    response = client.get(f"/api/v1/devices/{device_id}/messages", params={"outcome": "rejected"})
    assert response.json()["total"] == 0

    response = client.get(
        f"/api/v1/devices/{device_id}/messages",
        params={"from": "2026-12-17T12:00:00Z", "to": "2026-12-17T12:00:01Z"},
    )
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["kind"] == "enroll"

    _assert_problem(
        client.get(f"/api/v1/devices/{device_id}/messages", params={"from": "yesterday"}),
        422,
        "invalid_query",
    )

    missing = uuid.uuid4()
    _assert_problem(client.get(f"/api/v1/devices/{missing}"), 404, "device_not_found")
    _assert_problem(client.get(f"/api/v1/devices/{missing}/descriptors"), 404, "device_not_found")
    _assert_problem(client.get(f"/api/v1/devices/{missing}/messages"), 404, "device_not_found")
    _assert_problem(client.get("/api/v1/devices/not-a-uuid"), 422, "invalid_request")
    _assert_problem(client.get("/not-a-route"), 404, "http_404")


def test_register_changes_active_descriptor_exposed_by_api(
    client, settings, session_factory, robotfile, clock
) -> None:
    device_id, _, _ = _seed_enroll(session_factory, settings, robotfile, clock)
    updated = copy.deepcopy(robotfile.canonical)
    updated["firmware_version"] = "1.1.0"
    updated["heartbeat_interval_s"] = 45
    publisher = RecordingPublisher()
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/register",
        register_envelope(device_id, updated),
    )
    queue.drain(worker)

    detail = client.get(f"/api/v1/devices/{device_id}").json()
    assert detail["firmware_version"] == "1.1.0"
    assert detail["descriptor_version"] == 2
    assert detail["active_descriptor"]["version"] == 2
    assert detail["active_descriptor"]["parsed"]["heartbeat_interval_s"] == 45

    descriptors = client.get(f"/api/v1/devices/{device_id}/descriptors").json()
    assert descriptors["total"] == 2
    assert [item["version"] for item in descriptors["items"]] == [2, 1]
    assert descriptors["items"][0]["is_active"] is True
    assert descriptors["items"][1]["is_active"] is False


def test_openapi_docs_are_available(client) -> None:
    assert client.get("/docs").status_code == 200
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/api/v1/devices" in paths
    assert "/api/v1/devices/{device_id}" in paths
    assert "/api/v1/devices/{device_id}/descriptors" in paths
    assert "/api/v1/devices/{device_id}/messages" in paths
    assert "/health" in paths


def test_invalid_filter_enums_return_problem_422(client) -> None:
    for query in (
        {"hardware": "arduino"},
        {"firmware_version": ""},
        {"status": "broken"},
    ):
        _assert_problem(client.get("/api/v1/devices", params=query), 422, "invalid_query")


def test_invalid_message_filter_enums_return_problem_422(
    client, settings, session_factory, robotfile, clock
) -> None:
    device_id, _, _ = _seed_enroll(session_factory, settings, robotfile, clock)
    for query in (
        {"kind": "bogus"},
        {"outcome": "maybe"},
        {"channel": "Bad-Channel"},
    ):
        _assert_problem(
            client.get(f"/api/v1/devices/{device_id}/messages", params=query),
            422,
            "invalid_query",
        )
