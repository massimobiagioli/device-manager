"""Validated RobotFile v1 domain models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class FieldDefinition:
    """A channel field or command parameter definition."""

    key: str
    type: str
    required: bool = False
    unit: str | None = None
    min_value: int | float | None = None
    max_value: int | float | None = None
    min_length: int | None = None
    max_length: int | None = None
    values: tuple[Any, ...] = ()


@dataclass(frozen=True)
class Channel:
    """An uplink channel declared by a device."""

    name: str
    direction: str
    qos: int
    fields: tuple[FieldDefinition, ...]


@dataclass(frozen=True)
class Command:
    """A command declared by a device."""

    name: str
    timeout_s: int
    params: tuple[FieldDefinition, ...]
    description: str | None = None


@dataclass(frozen=True)
class RobotFile:
    """A validated, immutable descriptor version."""

    schema_version: str
    name: str
    hardware: str
    firmware_version: str
    heartbeat_interval_s: int
    channels: tuple[Channel, ...]
    commands: tuple[Command, ...]
    description: str | None = None
    canonical: dict[str, Any] = field(default_factory=dict)
    content_hash: str = ""
    raw_source: str = ""

    def channel(self, name: str) -> Channel | None:
        return next((channel for channel in self.channels if channel.name == name), None)

    def command(self, name: str) -> Command | None:
        return next((command for command in self.commands if command.name == name), None)

    def command_names(self) -> tuple[str, ...]:
        return tuple(command.name for command in self.commands)
