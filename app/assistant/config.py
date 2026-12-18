"""Dedicated assistant configuration file loader (provider/model settings only)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

DEFAULT_CONFIG_PATH = "config/assistant.yaml"
ALLOWED_PROVIDER = "deepseek"


class AssistantConfigError(ValueError):
    """Raised when the assistant config file is missing or invalid."""

    def __init__(self, detail: str, code: str = "assistant_config_invalid") -> None:
        super().__init__(detail)
        self.detail = detail
        self.code = code


class AssistantConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = ALLOWED_PROVIDER
    model: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:/-]+$")
    base_url: str = Field(min_length=8, max_length=256)
    timeout_seconds: float = Field(default=60.0, ge=5.0, le=300.0)
    max_output_tokens: int = Field(default=4096, ge=256, le=32768)
    max_retries: int = Field(default=2, ge=0, le=5)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)

    @field_validator("provider")
    @classmethod
    def validate_provider(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized != ALLOWED_PROVIDER:
            raise ValueError("provider non supportato: al momento è ammesso solo deepseek")
        return normalized

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        model = value.strip()
        if not model:
            raise ValueError("model non può essere vuoto")
        return model

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        raw = value.strip().rstrip("/")
        parsed = urlsplit(raw)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("base_url deve essere un URL https valido")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("base_url non può contenere credenziali, query o frammenti")
        return raw


def load_assistant_config(path: str | Path | None = None) -> AssistantConfig:
    config_path = Path(path) if path else Path(DEFAULT_CONFIG_PATH)
    try:
        raw_text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise AssistantConfigError(
            f"File di configurazione dell'assistente non leggibile: {config_path.name}.",
            "assistant_config_missing",
        ) from exc
    try:
        raw = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise AssistantConfigError(
            "File di configurazione dell'assistente non valido (YAML).",
            "assistant_config_invalid",
        ) from exc
    if not isinstance(raw, dict):
        raise AssistantConfigError(
            "File di configurazione dell'assistente non valido: atteso un oggetto YAML.",
            "assistant_config_invalid",
        )
    try:
        return AssistantConfig.model_validate(raw)
    except ValidationError as exc:
        # Surface only field errors (never file contents or secrets).
        parts: list[str] = []
        for error in exc.errors():
            location = ".".join(str(item) for item in error.get("loc", ())) or "config"
            message = str(error.get("msg", "valore non valido")).removeprefix("Value error, ")
            parts.append(f"{location}: {message}")
        raise AssistantConfigError(
            "Configurazione assistente non valida: " + "; ".join(parts[:5]) + ".",
            "assistant_config_invalid",
        ) from exc
