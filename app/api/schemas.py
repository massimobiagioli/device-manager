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


class HardwareItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    description: str
    active: bool


class HardwareCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    description: str = ""
    active: bool = True


class HardwareUpdateRequest(BaseModel):
    """Only description/active are mutable; hardware code is immutable."""

    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    active: bool | None = None


class HardwareListResponse(BaseModel):
    items: list[HardwareItem]
    total: int


class FirmwareItem(BaseModel):
    id: uuid.UUID
    hardware_id: uuid.UUID
    hardware_code: str
    version: str
    description: str
    active: bool


class FirmwareCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hardware_id: uuid.UUID
    version: str
    description: str = ""
    active: bool = True


class FirmwareUpdateRequest(BaseModel):
    """Only description/active are mutable; hardware/version are immutable."""

    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    active: bool | None = None


class FirmwareListResponse(BaseModel):
    items: list[FirmwareItem]
    total: int


class DeviceListItem(BaseModel):
    id: uuid.UUID
    hardware_uid: str
    name: str
    hardware: str
    firmware_version: str
    status: str
    compatible: bool = True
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


class CommandDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    device_id: uuid.UUID
    descriptor_id: uuid.UUID | None
    name: str
    params: dict[str, Any]
    status: str
    issued_by: str | None
    issued_at: datetime
    sent_at: datetime | None
    acked_at: datetime | None
    completed_at: datetime | None
    expires_at: datetime
    result: dict[str, Any] | None
    error: str | None
    attempts: int
    dispatch_attempts: int = 0
    late_result: dict[str, Any] | None = None
    late_result_at: datetime | None = None
    retry_of_id: uuid.UUID | None = None


class CommandAccepted(BaseModel):
    command_id: uuid.UUID
    status: str
    expires_at: datetime


class CommandListResponse(BaseModel):
    items: list[CommandDetail]
    total: int
    limit: int
    offset: int


class CommandCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    params: dict[str, Any] = {}


class DevicePatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str


class TokenRotateResponse(BaseModel):
    device_id: uuid.UUID
    device_token: str
    rotated_at: datetime
