"""Pydantic response schemas for the REST API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class DescriptorMetadata(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version: int
    schema_version: str
    hardware: str
    firmware_version: str
    content_hash: str
    created_at: datetime
    is_active: bool = False


class DescriptorDetail(DescriptorMetadata):
    parsed: dict[str, Any]


class CommandSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    status: str
    issued_at: datetime
    expires_at: datetime


class DeviceListItem(BaseModel):
    id: uuid.UUID
    hardware_uid: str
    name: str
    hardware: str
    firmware_version: str
    status: str
    online: bool
    state: str
    last_seen_at: datetime | None
    last_heartbeat_at: datetime | None
    enrolled_at: datetime
    updated_at: datetime
    active_descriptor_id: uuid.UUID | None
    descriptor_version: int | None


class DeviceDetail(DeviceListItem):
    active_descriptor: DescriptorDetail | None
    last_command: CommandSummary | None


class DeviceListResponse(BaseModel):
    items: list[DeviceListItem]
    total: int
    limit: int
    offset: int


class DescriptorListResponse(BaseModel):
    items: list[DescriptorMetadata]
    total: int
    limit: int
    offset: int


class MessageItem(BaseModel):
    id: int
    message_id: uuid.UUID
    device_id: uuid.UUID | None
    kind: str
    channel: str | None
    topic: str | None
    payload: dict[str, Any] | None
    received_at: datetime
    outcome: str
    error: str | None


class MessageListResponse(BaseModel):
    items: list[MessageItem]
    total: int
    limit: int
    offset: int
