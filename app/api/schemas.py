"""Pydantic response schemas for the REST API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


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
    code: str
    version: str
    description: str
    active: bool


class FirmwareCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hardware_id: uuid.UUID
    code: str
    version: str
    description: str = ""
    active: bool = True


class FirmwareUpdateRequest(BaseModel):
    """Only description/active are mutable; code, hardware/version are immutable."""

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
    is_virtual: bool
    firmware_code: str | None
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
    simulator_device_id: uuid.UUID | None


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


class SimulatorTemplateItem(BaseModel):
    id: str
    hardware: str
    firmware_version: str
    language: str
    code: str
    description: str
    robotfile_name: str
    hardware_description: str = ""
    firmware_description: str = ""
    firmware_code: str | None = None


class SimulatorTemplateListResponse(BaseModel):
    items: list[SimulatorTemplateItem]
    total: int


class SimulatorCompileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hardware: str
    firmware_version: str
    language: str | None = None
    code: str
    circuit: dict[str, Any] | None = None


class SimulatorDiagnostic(BaseModel):
    line: int
    column: int
    severity: str
    message: str


class SimulatorCompileResponse(BaseModel):
    success: bool
    language: str
    diagnostics: list[SimulatorDiagnostic]
    artifact_id: str | None
    checksum: str | None
    size_bytes: int
    compiler: str
    simulated: bool
    compiled_at: datetime | None


class SimulatorPromoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    hardware_uid: str | None = None
    hardware: str
    firmware_version: str
    language: str | None = None
    code: str
    circuit: dict[str, Any] = Field(default_factory=dict)


class SimulatorFlashRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: str | None = None
    code: str
    circuit: dict[str, Any] | None = None


class SimulatorIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["heartbeat", "channel_data", "command_ack", "command_result"]
    channel: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    command_id: uuid.UUID | None = None
    status: str | None = None
    reason: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


class SimulatorIngestResponse(BaseModel):
    kind: str
    message_id: str
    status: str
    outcome: str
    device_id: str
    command_id: str | None = None
    command_status: str | None = None
    late: bool = False
    error: dict[str, Any] | None = None


class SimulatorDeviceItem(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    name: str
    hardware_uid: str
    hardware: str
    firmware_version: str
    firmware_code: str | None = None
    is_virtual: bool = True
    language: str
    code: str
    circuit: dict[str, Any]
    compiled_checksum: str | None
    compiled_size_bytes: int | None
    flashed_checksum: str | None
    flashed_at: datetime | None
    status: str
    online: bool
    compatible: bool
    last_seen_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SimulatorDeviceListResponse(BaseModel):
    items: list[SimulatorDeviceItem]
    total: int


class SimulatorFlashResponse(BaseModel):
    device: SimulatorDeviceItem
    compile: SimulatorCompileResponse


class SimulatorPlaybookRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str = Field(min_length=1, max_length=80)
    hardware: str = Field(min_length=1, max_length=64)
    firmware_version: str = Field(
        min_length=1,
        max_length=32,
        validation_alias=AliasChoices("firmware_version", "firmwareVersion"),
    )
    language: str = Field(default="c", max_length=16)
    code: str = Field(min_length=1, max_length=50_000)
    components: list[dict[str, Any]] = Field(default_factory=list, max_length=40)
    wires: list[dict[str, Any]] = Field(default_factory=list, max_length=120)
    simulator_device_id: uuid.UUID | None = None


class SimulatorProjectPackageRequest(BaseModel):
    """Simulator project to export as the shared firmware project package."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str = Field(min_length=1, max_length=120)
    hardware: str = Field(min_length=1, max_length=64)
    firmware_version: str = Field(
        min_length=1,
        max_length=32,
        validation_alias=AliasChoices("firmware_version", "firmwareVersion"),
    )
    language: Literal["c"] = "c"
    virtual_device_id: str | None = Field(
        default=None,
        max_length=64,
        validation_alias=AliasChoices("virtual_device_id", "virtualDeviceId"),
    )
    components: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    wires: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    files: dict[str, str] = Field(default_factory=dict, max_length=16)
    robotfile_yaml: str | None = Field(
        default=None,
        max_length=64 * 1024,
        validation_alias=AliasChoices("robotfile_yaml", "robotfileYaml"),
    )


class SimulatorPlaybookResponse(BaseModel):
    playbook_id: str
    project_key: str
    revision: int
    content_hash: str
    robotfile_hash: str | None = None
    generated_at: str
    project_name: str
    hardware: str
    hardware_label: str = ""
    firmware_version: str
    language: str
    difficulty: str = ""
    difficulty_level: int = 1
    estimated_minutes: int = 10
    estimated_time: str = ""
    age_text: str = "10+ anni"
    page_count: int = 0
    kit: list[dict[str, Any]] = Field(default_factory=list)
    kit_count: int
    extra_pieces: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    steps: list[dict[str, Any]] = Field(default_factory=list)
    steps_count: int
    files: dict[str, str] = Field(default_factory=dict)
    html_url: str
    pdf_url: str
    pdf_filename: str
    pdf_available: bool = True
    html_checksum: str
    pdf_checksum: str
    size_bytes: int
    storage: dict[str, str] = Field(default_factory=dict)
    created: bool | None = None
