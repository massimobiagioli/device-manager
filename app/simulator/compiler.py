"""Deterministic virtual firmware compiler for the test-lab circuit simulator.

This is not a cross-compiler for physical hardware: it validates the firmware
source language, reports line/column diagnostics and produces a stable artifact
identity (checksum + size) used by the virtual Flash wizard.
"""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime

from app.clock import ensure_utc, iso_utc, utcnow

LANGUAGES = {"python"}
MAX_FIRMWARE_LENGTH = 50_000
COMPILER_NAME = "device-manager-simc-1"


@dataclass
class CompileDiagnostic:
    line: int
    column: int
    severity: str
    message: str

    def to_dict(self) -> dict[str, object]:
        return {
            "line": self.line,
            "column": self.column,
            "severity": self.severity,
            "message": self.message,
        }


@dataclass
class CompileResult:
    success: bool
    language: str
    diagnostics: list[CompileDiagnostic] = field(default_factory=list)
    artifact_id: str | None = None
    checksum: str | None = None
    size_bytes: int = 0
    compiler: str = COMPILER_NAME
    simulated: bool = True
    compiled_at: datetime | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "success": self.success,
            "language": self.language,
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "artifact_id": self.artifact_id,
            "checksum": self.checksum,
            "size_bytes": self.size_bytes,
            "compiler": self.compiler,
            "simulated": self.simulated,
            "compiled_at": iso_utc(self.compiled_at) if self.compiled_at else None,
        }


def _diagnostic(line: int, column: int, message: str, severity: str = "error") -> CompileDiagnostic:
    return CompileDiagnostic(
        line=max(1, line), column=max(1, column), severity=severity, message=message
    )


def _check_python_syntax(code: str) -> list[CompileDiagnostic]:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        message = exc.msg or "Errore di sintassi Python"
        return [
            _diagnostic(
                int(exc.lineno or 1),
                int(exc.offset or 1),
                f"Errore di sintassi Python: {message}",
            )
        ]
    except ValueError as exc:
        return [_diagnostic(1, 1, f"Errore di sintassi Python: {exc}")]
    if not tree.body:
        return [_diagnostic(1, 1, "Il firmware Python è vuoto")]
    return []


def validate_language(language: str) -> str | None:
    return language if language in LANGUAGES else None


def compile_firmware(
    *,
    hardware: str,
    firmware_version: str,
    language: str,
    code: str,
    now: datetime | None = None,
) -> CompileResult:
    current = ensure_utc(now or utcnow())
    assert current is not None
    resolved_language = validate_language(language)
    if resolved_language is None:
        return CompileResult(
            success=False,
            language=language,
            diagnostics=[
                _diagnostic(
                    1,
                    1,
                    f"Linguaggio firmware non supportato `{language}`. Tutti i progetti "
                    "devono essere MicroPython (`python`).",
                )
            ],
            compiled_at=current,
        )
    encoded = code.encode("utf-8", errors="replace")
    if not code.strip():
        return CompileResult(
            success=False,
            language=resolved_language,
            diagnostics=[_diagnostic(1, 1, "Il codice firmware è vuoto")],
            size_bytes=len(encoded),
            compiled_at=current,
        )
    if len(code) > MAX_FIRMWARE_LENGTH:
        return CompileResult(
            success=False,
            language=resolved_language,
            diagnostics=[
                _diagnostic(
                    1,
                    1,
                    f"Il firmware supera il limite di {MAX_FIRMWARE_LENGTH} caratteri",
                )
            ],
            size_bytes=len(encoded),
            compiled_at=current,
        )
    if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in code):
        return CompileResult(
            success=False,
            language=resolved_language,
            diagnostics=[
                _diagnostic(1, 1, "Il firmware contiene caratteri di controllo non validi")
            ],
            size_bytes=len(encoded),
            compiled_at=current,
        )
    diagnostics = _check_python_syntax(code)
    if any(item.severity == "error" for item in diagnostics):
        return CompileResult(
            success=False,
            language=resolved_language,
            diagnostics=diagnostics,
            size_bytes=len(encoded),
            compiled_at=current,
        )
    digest_input = f"{hardware}\n{firmware_version}\n{resolved_language}\n{code}".encode()
    checksum = hashlib.sha256(digest_input).hexdigest()
    artifact_part = re.sub(r"[^a-z0-9]+", "-", hardware.lower()).strip("-") or "board"
    artifact_id = f"simfw-{artifact_part}-{firmware_version}-{checksum[:12]}"
    return CompileResult(
        success=True,
        language=resolved_language,
        diagnostics=diagnostics,
        artifact_id=artifact_id,
        checksum=checksum,
        size_bytes=len(encoded),
        compiled_at=current,
    )
