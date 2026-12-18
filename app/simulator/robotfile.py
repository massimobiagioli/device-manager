"""Static RobotFile extraction from MicroPython project source (AST, no runtime)."""

from __future__ import annotations

import ast
from dataclasses import dataclass

from app.descriptor import RobotFileError, parse_robotfile_yaml
from app.descriptor.models import RobotFile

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


def _target_names(node: ast.Assign | ast.AnnAssign) -> list[str]:
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    names: list[str] = []
    for target in targets:
        if isinstance(target, ast.Name):
            names.append(target.id)
    return names


def extract_static_robotfile(code: str) -> StaticRobotFile:
    """Extract exactly one top-level literal ``ROBOTFILE_YAML`` from a MicroPython file.

    Rejects missing, dynamic, nested, duplicated, non-YAML/JSON or invalid
    RobotFiles. The returned source is the literal string from the project, so
    templates, preview, enrollment and Flash all use the same descriptor.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise RobotFileExtractionError(
            "robotfile_source_invalid",
            f"Impossibile analizzare il sorgente MicroPython per il RobotFile: {exc.msg}",
            line=int(exc.lineno or 1),
            column=int(exc.offset or 1),
        ) from exc

    top_level: list[ast.Assign | ast.AnnAssign] = [
        node
        for node in tree.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        and ROBOTFILE_CONSTANT in _target_names(node)
    ]
    all_assignments: list[ast.Assign | ast.AnnAssign] = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        and ROBOTFILE_CONSTANT in _target_names(node)
    ]
    if not all_assignments:
        raise RobotFileExtractionError(
            "robotfile_missing",
            'RobotFile statico mancante: definisci ROBOTFILE_YAML = """...""" '
            "nel progetto MicroPython.",
        )
    if len(all_assignments) != 1:
        raise RobotFileExtractionError(
            "robotfile_duplicate",
            "ROBOTFILE_YAML deve essere definito una sola volta nel progetto MicroPython.",
            line=all_assignments[1].lineno,
            column=all_assignments[1].col_offset + 1,
        )
    node = all_assignments[0]
    if node not in top_level:
        raise RobotFileExtractionError(
            "robotfile_not_static",
            "ROBOTFILE_YAML deve essere una costante statica a livello di modulo, "
            "non dentro funzioni, classi o blocchi condizionali.",
            line=node.lineno,
            column=node.col_offset + 1,
        )
    value = node.value
    if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
        raise RobotFileExtractionError(
            "robotfile_not_static",
            "ROBOTFILE_YAML deve essere una stringa letterale statica, senza f-string, "
            "concatenazioni, chiamate o letture da file/env/rete.",
            line=node.lineno,
            column=node.col_offset + 1,
        )
    source = value.value
    if source.lstrip().startswith(("{", "[")):
        raise RobotFileExtractionError(
            "robotfile_not_yaml",
            "Il RobotFile statico deve essere in YAML v1, non JSON.",
            line=node.lineno,
            column=node.col_offset + 1,
        )
    try:
        robotfile = parse_robotfile_yaml(source)
    except RobotFileError as exc:
        path = f" ({exc.path})" if getattr(exc, "path", None) else ""
        raise RobotFileExtractionError(
            "robotfile_invalid",
            f"RobotFile statico non valido{path}: {exc.message}",
            line=node.lineno,
            column=node.col_offset + 1,
        ) from exc
    return StaticRobotFile(source=source, robotfile=robotfile, line=node.lineno)
