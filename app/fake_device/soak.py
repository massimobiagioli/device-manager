"""Deterministic multi-device fake-device soak scenario."""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.fake_device.client import FakeDeviceClient


@dataclass
class SoakSummary:
    devices: int
    ticks: int
    heartbeats: int
    channel_messages: int
    errors: int

    def as_dict(self) -> dict[str, int]:
        return {
            "devices": self.devices,
            "ticks": self.ticks,
            "heartbeats": self.heartbeats,
            "channel_messages": self.channel_messages,
            "errors": self.errors,
        }


def run_soak_clients(
    clients: Sequence[FakeDeviceClient],
    *,
    interval_s: float = 1.0,
    duration_s: float = 10.0,
    seed: int = 0,
    max_ticks: int | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock_fn: Callable[[], float] = time.monotonic,
) -> SoakSummary:
    """Send deterministic heartbeats/channel data for every enrolled client."""
    started = clock_fn()
    ticks = 0
    heartbeats = 0
    channel_messages = 0
    errors = 0
    while True:
        if duration_s > 0 and clock_fn() - started >= duration_s:
            break
        if max_ticks is not None and ticks >= max_ticks:
            break
        for index, client in enumerate(clients):
            try:
                client.send_heartbeat(uptime_s=ticks * max(1, int(interval_s)))
                heartbeats += 1
                channels = client.robotfile.channels
                if channels:
                    channel = channels[(ticks + index) % len(channels)]
                    rng = random.Random(seed + ticks * 1000 + index)
                    payload = client.generate_channel_payload(channel.name, rng=rng)
                    client.send_channel_data(channel.name, payload)
                    channel_messages += 1
            except Exception:
                errors += 1
        ticks += 1
        if interval_s > 0:
            sleep_fn(interval_s)
    return SoakSummary(
        devices=len(clients),
        ticks=ticks,
        heartbeats=heartbeats,
        channel_messages=channel_messages,
        errors=errors,
    )
