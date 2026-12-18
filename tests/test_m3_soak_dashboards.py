from __future__ import annotations

import json
from pathlib import Path

import yaml

from app.fake_device import FakeDeviceClient
from app.fake_device.soak import run_soak_clients
from app.messaging.worker import IngestWorker
from tests.support import BusPublisher, InMemoryMqttBroker, MemoryDeviceTransport, MemoryQueue

ROOT = Path(__file__).resolve().parents[1]


def test_grafana_dashboards_cover_required_panels_and_use_rollups() -> None:
    expected = {
        "overview.json": (
            "dm-overview",
            [
                "Registered devices",
                "Online devices now",
                "Offline active devices",
                "Disabled / incompatible",
                "Messages (range)",
                "Message error rate",
                "Commands (range)",
                "Command success rate",
                "Rejected messages (range)",
                "Failed commands (range)",
                "Worker heartbeat age",
                "DLQ depth (latest)",
                "Messages over time by outcome",
                "Fleet online trend",
                "Messages by kind",
                "Messages by outcome",
                "Devices by hardware",
                "Devices by firmware",
                "Command outcomes over time",
                "Top devices by messages",
                "Recent rejected messages",
                "Devices status",
            ],
        ),
        "device.json": (
            "dm-device",
            [
                "Device status",
                "Online",
                "Messages (range)",
                "Rejected messages (range)",
                "Commands (range)",
                "Command success rate",
                "Heartbeat age",
                "Last seen age",
                "Command complete p95",
                "Device profile",
                "Messages over time by outcome",
                "Commands over time by status",
                "Messages by kind",
                "Messages by channel",
                "Messages by outcome",
                "Command outcomes",
                "Recent messages",
                "Command history",
                "Rejected messages / errors",
                "Command latency p50/p95",
            ],
        ),
        "messages.json": (
            "dm-messages",
            [
                "Messages (range)",
                "OK messages",
                "Rejected messages",
                "Message error rate",
                "Active devices (range)",
                "Distinct message kinds",
                "Messages over time by outcome",
                "Messages by kind",
                "Messages by channel",
                "Messages by outcome",
                "Top topics",
                "Top devices by volume",
                "Recent rejected messages",
                "Long-range message volume (hourly rollup)",
                "Long-range hourly kind/channel (rollup)",
            ],
        ),
        "commands.json": (
            "dm-commands",
            [
                "Command outcomes (range)",
                "Success rate",
                "Command volume over time",
                "Command latency p50/p95",
                "Top failing commands",
                "Stale pending/sent/acked (>5m)",
                "Recent commands",
            ],
        ),
        "errors.json": (
            "dm-errors",
            [
                "Rejected messages (range)",
                "Message error rate",
                "Failed / timeout commands",
                "Stale pending commands (>5m)",
                "DLQ depth (latest)",
                "Worker heartbeat age",
                "Offline active devices",
                "Offline or stale active devices",
                "Workers reporting",
                "Stale active devices (>10m)",
                "Distinct error codes",
                "Errors by code",
                "Rejected messages by kind",
                "Fleet status trend",
                "DLQ and rejected/minute trend",
                "Recent rejected messages",
                "Worker heartbeats",
                "Command failures by name",
            ],
        ),
    }
    for filename, (uid, required_panels) in expected.items():
        data = json.loads((ROOT / "dashboards" / filename).read_text(encoding="utf-8"))
        assert data["uid"] == uid
        assert data["timezone"] == "utc"
        titles = {panel["title"] for panel in data["panels"]}
        assert set(required_panels) <= titles
        for panel in data["panels"]:
            assert panel["datasource"]["uid"] == "device-manager-postgres"
            assert panel["targets"], panel["title"]
            for target in panel["targets"]:
                assert "rawSql" in target and target["rawSql"].strip()

    device = json.loads((ROOT / "dashboards" / "device.json").read_text(encoding="utf-8"))
    device_vars = {item["name"]: item for item in device["templating"]["list"]}
    assert "device" in device_vars
    assert "FROM devices" in device_vars["device"]["query"]

    messages = json.loads((ROOT / "dashboards" / "messages.json").read_text(encoding="utf-8"))
    for panel in messages["panels"]:
        sql = " ".join(target["rawSql"] for target in panel["targets"])
        if panel["title"] in (
            "Long-range message volume (hourly rollup)",
            "Long-range hourly kind/channel (rollup)",
        ):
            assert "message_rollup_hourly" in sql
            assert "FROM messages" not in sql
    overview = json.loads((ROOT / "dashboards" / "overview.json").read_text(encoding="utf-8"))
    overview_sql = " ".join(
        target["rawSql"] for panel in overview["panels"] for target in panel["targets"]
    )
    assert "fleet_samples_minute" in overview_sql
    assert "dlq_depth" in overview_sql
    errors = json.loads((ROOT / "dashboards" / "errors.json").read_text(encoding="utf-8"))
    errors_sql = " ".join(
        target["rawSql"] for panel in errors["panels"] for target in panel["targets"]
    )
    assert "fleet_samples_minute" in errors_sql
    assert "dlq_depth" in errors_sql
    assert "rejected_count" in errors_sql

    ds_yaml = yaml.safe_load(
        (ROOT / "dashboards" / "provisioning" / "datasources" / "device-manager.yaml").read_text(
            encoding="utf-8"
        )
    )
    ds = ds_yaml["datasources"][0]
    assert ds["uid"] == "device-manager-postgres"
    assert ds["type"] == "postgres"
    assert ds["secureJsonData"]["password"] == "${DM_DB_READER_PASSWORD}"
    dash_yaml = yaml.safe_load(
        (ROOT / "dashboards" / "provisioning" / "dashboards" / "device-manager.yaml").read_text(
            encoding="utf-8"
        )
    )
    provider = dash_yaml["providers"][0]
    assert provider["type"] == "file"
    assert provider["name"] == "device-manager"
    assert provider["folder"] == "device-manager"
    assert provider["folderUid"] == "device-manager"
    assert provider["options"]["path"] == "/var/lib/grafana/dashboards/device-manager"
    for path in [ROOT / "dashboards", ROOT / "dashboards" / "provisioning"]:
        for file in path.rglob("*"):
            if file.is_file():
                text = file.read_text(encoding="utf-8")
                assert "CHANGE_ME" not in text
                assert "secret-password" not in text


def test_fake_device_soak_scenario_is_deterministic_and_lossless(
    tmp_path, settings, session_factory, robotfile, clock
) -> None:
    queue = MemoryQueue(settings, clock)
    broker = InMemoryMqttBroker(queue, worker=None)
    publisher = BusPublisher(broker)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    broker.worker = worker
    transport = MemoryDeviceTransport(broker)
    clients = []
    for index in range(2):
        client = FakeDeviceClient(
            transport,
            robotfile,
            hardware_uid=f"fake-soak-test-{index:03d}",
            state_file=tmp_path / f"soak-{index}.json",
            timeout_s=1.0,
        )
        assert client.enroll()["status"] == "accepted"
        clients.append(client)
    summary = run_soak_clients(
        clients, interval_s=0.0, duration_s=0.0, seed=42, max_ticks=2, sleep_fn=lambda _: None
    )
    assert summary.devices == 2
    assert summary.ticks == 2
    assert summary.heartbeats == 4
    assert summary.channel_messages == 4
    assert summary.errors == 0
    with session_factory() as session:
        from sqlalchemy import func, select

        from app.persistence.models import Message

        total = int(session.scalar(select(func.count()).select_from(Message)) or 0)
        assert total == 2 + 4 + 4
        duplicates = int(
            session.scalar(
                select(func.count()).select_from(Message).where(Message.outcome == "rejected")
            )
            or 0
        )
        assert duplicates == 0
