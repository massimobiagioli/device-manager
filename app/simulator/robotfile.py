"""Static RobotFile extraction from C11 bare-metal project source."""

from __future__ import annotations

from dataclasses import dataclass

from app.descriptor import RobotFileError, parse_robotfile_yaml
from app.descriptor.models import RobotFile
from app.simulator.c_source import CSourceError, Token, tokenize_c

ROBOTFILE_CONSTANT = "ROBOTFILE_YAML"


@dataclass(frozen=True)
class RobotFileExtractionError(ValueError):
    code: str
    message: str
    line: int = 1
    column: int = 1

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True)
class StaticRobotFile:
    source: str
    robotfile: RobotFile
    line: int


def _brace_depth(tokens: list[Token], stop_index: int) -> int:
    depth = 0
    for token in tokens[:stop_index]:
        if token.value == "{":
            depth += 1
        elif token.value == "}":
            depth = max(0, depth - 1)
    return depth


def extract_static_robotfile(code: str) -> StaticRobotFile:
    """Extract exactly one top-level static C literal ``ROBOTFILE_YAML``.

    Required form: ``static const char ROBOTFILE_YAML[] = "...";`` at module
    scope. Rejects missing, dynamic, nested, duplicated, non-YAML/JSON or
    invalid RobotFiles. The returned source is the decoded literal string, so
    templates, preview, enrollment and Flash all use the same descriptor.
    """
    try:
        all_tokens = tokenize_c(code)
    except CSourceError as exc:
        raise RobotFileExtractionError(
            "robotfile_source_invalid",
            f"Impossibile analizzare il sorgente C bare-metal per il RobotFile: {exc.message}",
            line=exc.line,
            column=exc.column,
        ) from exc

    tokens = [token for token in all_tokens if token.kind != "PREPROC"]
    occurrences = [
        index
        for index, token in enumerate(tokens)
        if token.kind == "IDENT" and token.value == ROBOTFILE_CONSTANT
    ]
    if not occurrences:
        raise RobotFileExtractionError(
            "robotfile_missing",
            "RobotFile statico mancante: definisci "
            '`static const char ROBOTFILE_YAML[] = "..."` nel progetto C bare-metal.',
        )
    if len(occurrences) > 1:
        token = tokens[occurrences[1]]
        raise RobotFileExtractionError(
            "robotfile_duplicate",
            "ROBOTFILE_YAML deve essere definito una sola volta nel progetto C bare-metal.",
            line=token.line,
            column=token.column,
        )
    name_index = occurrences[0]
    name_token = tokens[name_index]
    if _brace_depth(tokens, name_index) != 0:
        raise RobotFileExtractionError(
            "robotfile_not_static",
            "ROBOTFILE_YAML deve essere una costante statica a livello di modulo, "
            "non dentro funzioni, blocchi o costrutti.",
            line=name_token.line,
            column=name_token.column,
        )

    start = name_index
    while start > 0 and tokens[start - 1].value not in {";", "}"}:
        start -= 1
    end = name_index
    while end < len(tokens) and tokens[end].value != ";":
        if tokens[end].value == "{":
            break
        end += 1
    if end >= len(tokens) or tokens[end].value != ";":
        raise RobotFileExtractionError(
            "robotfile_not_static",
            "ROBOTFILE_YAML deve essere una dichiarazione statica completa terminata da `;`: "
            '`static const char ROBOTFILE_YAML[] = "..."`;',
            line=name_token.line,
            column=name_token.column,
        )
    declaration = tokens[start : end + 1]
    relative = name_index - start
    prefix = [token.value for token in declaration[:relative]]
    suffix = declaration[relative + 1 :]
    if prefix != ["static", "const", "char"]:
        raise RobotFileExtractionError(
            "robotfile_not_static",
            "ROBOTFILE_YAML deve essere dichiarato esattamente come "
            '`static const char ROBOTFILE_YAML[] = "..."` a livello di modulo.',
            line=name_token.line,
            column=name_token.column,
        )
    if (
        len(suffix) < 5
        or suffix[0].value != "["
        or suffix[1].value != "]"
        or suffix[2].value != "="
    ):
        raise RobotFileExtractionError(
            "robotfile_not_static",
            "ROBOTFILE_YAML deve essere un array `char` inizializzato con una stringa "
            "letterale statica C, senza puntatori, chiamate o espressioni dinamiche.",
            line=name_token.line,
            column=name_token.column,
        )
    initializer = suffix[3:-1]
    if not initializer or any(token.kind != "STRING" for token in initializer):
        raise RobotFileExtractionError(
            "robotfile_not_static",
            "ROBOTFILE_YAML deve essere una stringa letterale statica C, senza variabili, "
            "macro, chiamate o concatenazioni dinamiche.",
            line=name_token.line,
            column=name_token.column,
        )
    source = "".join(token.value for token in initializer)
    if source.lstrip().startswith(("{", "[")):
        raise RobotFileExtractionError(
            "robotfile_not_yaml",
            "Il RobotFile statico deve essere in YAML v1, non JSON.",
            line=name_token.line,
            column=name_token.column,
        )
    try:
        robotfile = parse_robotfile_yaml(source)
    except RobotFileError as exc:
        path = f" ({exc.path})" if getattr(exc, "path", None) else ""
        raise RobotFileExtractionError(
            "robotfile_invalid",
            f"RobotFile statico non valido{path}: {exc.message}",
            line=name_token.line,
            column=name_token.column,
        ) from exc
    return StaticRobotFile(source=source, robotfile=robotfile, line=name_token.line)
