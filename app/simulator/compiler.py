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

LANGUAGES = {"cpp", "python"}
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


def _check_cpp_syntax(code: str) -> list[CompileDiagnostic]:
    diagnostics: list[CompileDiagnostic] = []
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[tuple[str, int, int]] = []
    line = 1
    column = 0
    index = 0
    length = len(code)
    in_string: str | None = None
    in_line_comment = False
    in_block_comment = False
    while index < length:
        char = code[index]
        column += 1
        if char == "\n":
            line += 1
            column = 0
            in_line_comment = False
            index += 1
            continue
        if in_line_comment:
            index += 1
            continue
        if in_block_comment:
            if char == "*" and index + 1 < length and code[index + 1] == "/":
                in_block_comment = False
                index += 2
                continue
            index += 1
            continue
        if in_string:
            if char == "\\":
                index += 2
                continue
            if char == in_string:
                in_string = None
            index += 1
            continue
        if char == "/" and index + 1 < length:
            nxt = code[index + 1]
            if nxt == "/":
                in_line_comment = True
                index += 2
                continue
            if nxt == "*":
                in_block_comment = True
                index += 2
                continue
        if char in ('"', "'"):
            in_string = char
            index += 1
            continue
        if char in "([{":
            stack.append((char, line, column))
        elif char in ")]}":
            if not stack or stack[-1][0] != pairs[char]:
                diagnostics.append(
                    _diagnostic(line, column, f"Parentesi di chiusura `{char}` senza apertura")
                )
            else:
                stack.pop()
        index += 1
    if in_block_comment:
        diagnostics.append(_diagnostic(line, column, "Commento `/*` non chiuso"))
    if in_string:
        diagnostics.append(_diagnostic(line, column, "Stringa non chiusa"))
    for opener, open_line, open_column in reversed(stack):
        diagnostics.append(_diagnostic(open_line, open_column, f"Parentesi `{opener}` non chiusa"))
    if diagnostics:
        return diagnostics
    if not re.search(r"\bvoid\s+setup\s*\(", code):
        diagnostics.append(_diagnostic(1, 1, "Funzione `void setup()` mancante"))
    if not re.search(r"\bvoid\s+loop\s*\(", code):
        diagnostics.append(_diagnostic(1, 1, "Funzione `void loop()` mancante"))
    return diagnostics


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
                    f"Linguaggio firmware non supportato `{language}`. Usa cpp o python.",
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
    diagnostics = (
        _check_python_syntax(code) if resolved_language == "python" else _check_cpp_syntax(code)
    )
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
