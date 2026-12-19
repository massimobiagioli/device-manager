"""Typed structured-output schemas for the embedded circuit assistant."""

from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

WidgetColor = Literal["red", "green", "blue", "yellow", "white"]
BreadboardColor = Literal["white", "black", "blue"]
BoardColor = Literal["blue", "green", "black"]
ContactType = Literal["NO", "NC"]
ComponentKind = Literal["breadboard", "board", "led", "resistor", "pushbutton", "power"]


class AssistantWidgetProperties(BaseModel):
    model_config = ConfigDict(extra="forbid")

    color: WidgetColor | None = None
    breadboardColor: BreadboardColor | None = None
    resistanceOhm: float | None = Field(default=None, ge=1, le=1_000_000)
    voltage: Literal[3.3, 5] | None = None
    contactType: ContactType | None = None
    boardColor: BoardColor | None = None
    rows: int | None = Field(default=None, ge=2, le=10)
    columns: int | None = Field(default=None, ge=5, le=63)
    orientation: Literal["horizontal", "vertical"] | None = None
    showLabels: bool | None = None


class AssistantHoleOccupant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    componentId: str = Field(min_length=1, max_length=64)
    portId: str = Field(min_length=1, max_length=32)


class AssistantBreadboardHole(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=16)
    area: Literal["terminal", "rail"] | None = None
    row: int | None = Field(default=None, ge=1, le=10)
    column: int | None = Field(default=None, ge=1, le=63)
    rail: Literal["T+", "T-", "B+", "B-"] | None = None
    index: int | None = Field(default=None, ge=1, le=25)
    occupant: AssistantHoleOccupant | None = None


class AssistantComponent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    kind: ComponentKind
    x: float = Field(ge=-10000, le=10000)
    y: float = Field(ge=-10000, le=10000)
    rotation: Literal[0, 90, 180, 270] = 0
    label: str | None = Field(default=None, max_length=32)
    hardware: str | None = Field(default=None, max_length=64)
    pressed: bool = False
    properties: AssistantWidgetProperties = Field(default_factory=AssistantWidgetProperties)
    holes: list[AssistantBreadboardHole] | None = None


class AssistantWireEndpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    componentId: str = Field(min_length=1, max_length=64)
    portId: str = Field(min_length=1, max_length=32)


class AssistantWireBend(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    x: float = Field(ge=-10000, le=10000)
    y: float = Field(ge=-10000, le=10000)


class AssistantWire(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    from_: AssistantWireEndpoint = Field(
        alias="from",
        validation_alias=AliasChoices("from", "from_"),
    )
    to: AssistantWireEndpoint
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    bends: list[AssistantWireBend] = Field(default_factory=list, max_length=4)


class AssistantCircuit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    components: list[AssistantComponent] = Field(min_length=1, max_length=40)
    wires: list[AssistantWire] = Field(default_factory=list, max_length=120)


class AssistantProposal(BaseModel):
    """What the LLM returns: a full proposed project, never applied automatically."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    summary: str = Field(min_length=1, max_length=1500)
    hardware: str = Field(min_length=1, max_length=64)
    firmware_version: str = Field(min_length=1, max_length=32)
    language: Literal["c"]
    code: str = Field(min_length=1, max_length=50_000)
    components: list[AssistantComponent] = Field(min_length=1, max_length=40)
    wires: list[AssistantWire] = Field(default_factory=list, max_length=120)
    notes: list[str] = Field(default_factory=list, max_length=10)


class AssistantProjectInput(BaseModel):
    """Current simulator project sent by the browser for context."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str = Field(min_length=1, max_length=80)
    hardware: str = Field(min_length=1, max_length=64)
    firmwareVersion: str = Field(min_length=1, max_length=32)
    language: Literal["c"]
    code: str = Field(max_length=50_000)
    components: list[AssistantComponent] = Field(default_factory=list, max_length=40)
    wires: list[AssistantWire] = Field(default_factory=list, max_length=120)


class AssistantTemplateInfo(BaseModel):
    hardware: str
    firmware_version: str
    language: str
    description: str = ""
    hardware_description: str = ""
    firmware_description: str = ""


class AssistantCompileSummary(BaseModel):
    success: bool
    language: str
    artifact_id: str | None
    checksum: str | None
    size_bytes: int
    compiler: str
    simulated: bool


class AssistantProjectOutput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    hardware: str
    firmware_version: str
    language: str
    code: str
    circuit: AssistantCircuit


class AssistantProposalResponse(BaseModel):
    provider: str
    model: str
    summary: str
    notes: list[str]
    proposal: AssistantProjectOutput
    compile: AssistantCompileSummary


class AssistantStatusResponse(BaseModel):
    provider: str
    model: str | None = None
    base_url: str | None = None
    ready: bool
    api_key_configured: bool
    knowledge_version: str = "2026-12-18.1"
    error: str | None = None
