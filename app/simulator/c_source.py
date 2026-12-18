"""Small, deterministic C11 bare-metal lexer/validator for the simulator.

This is intentionally a subset checker, not a host compiler: the simulator
accepts C11 bare-metal firmware that uses the minimal ``bsp.h`` API, rejects
Arduino/C++/MicroPython code and produces line/column diagnostics. The virtual
Flash artifact remains simulated until a pinned cross toolchain is approved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ALLOWED_HEADERS = frozenset(
    {
        "stdint.h",
        "stddef.h",
        "stdbool.h",
        "string.h",
        "stdio.h",
        "limits.h",
        "stdarg.h",
    }
)
ALLOWED_BSP_FUNCTIONS = frozenset(
    {
        "bsp_init",
        "bsp_gpio_init",
        "bsp_gpio_write",
        "bsp_gpio_read",
        "bsp_gpio_toggle",
        "bsp_timer_ticks",
        "bsp_timer_delay_ms",
        "bsp_watchdog_kick",
        "bsp_uart_write",
        "bsp_transport_poll_command",
        "bsp_transport_command_ack",
        "bsp_transport_command_result",
        "bsp_telemetry_send",
    }
)
ALLOWED_C_FUNCTIONS = frozenset(
    {
        "memset",
        "memcpy",
        "memmove",
        "memcmp",
        "strlen",
        "strcmp",
        "strncmp",
        "strncpy",
        "snprintf",
        "vsnprintf",
        "strtol",
        "strtoul",
        "isdigit",
        "isalpha",
        "isalnum",
    }
)
FORBIDDEN_ARDUINO_FUNCTIONS = frozenset(
    {
        "setup",
        "loop",
        "pinMode",
        "digitalWrite",
        "digitalRead",
        "analogRead",
        "analogWrite",
        "delay",
        "delayMicroseconds",
        "millis",
        "micros",
        "tone",
        "noTone",
        "attachInterrupt",
    }
)
FORBIDDEN_ARDUINO_IDENTIFIERS = frozenset({"Serial", "String", "Wire", "HardwareSerial"})
FORBIDDEN_CXX_KEYWORDS = frozenset(
    {
        "class",
        "namespace",
        "template",
        "typename",
        "new",
        "delete",
        "try",
        "catch",
        "throw",
        "using",
        "virtual",
        "explicit",
        "operator",
        "public",
        "private",
        "protected",
        "friend",
        "mutable",
        "constexpr",
        "consteval",
        "constinit",
        "decltype",
        "nullptr",
        "noexcept",
        "reinterpret_cast",
        "static_cast",
        "const_cast",
        "dynamic_cast",
    }
)
FORBIDDEN_UNSAFE_FUNCTIONS = frozenset(
    {
        "printf",
        "fprintf",
        "sprintf",
        "vsprintf",
        "puts",
        "gets",
        "scanf",
        "sscanf",
        "strcpy",
        "strcat",
        "system",
        "popen",
        "malloc",
        "calloc",
        "realloc",
        "free",
    }
)
CONTROL_KEYWORDS = frozenset(
    {
        "if",
        "else",
        "for",
        "while",
        "do",
        "switch",
        "case",
        "default",
        "return",
        "sizeof",
        "defined",
        "void",
        "const",
        "static",
        "volatile",
        "struct",
        "enum",
        "union",
        "typedef",
        "extern",
        "inline",
        "register",
        "signed",
        "unsigned",
        "short",
        "long",
        "int",
        "char",
        "float",
        "double",
        "bool",
        "size_t",
        "ssize_t",
        "uint8_t",
        "uint16_t",
        "uint32_t",
        "uint64_t",
        "int8_t",
        "int16_t",
        "int32_t",
        "int64_t",
        "true",
        "false",
        "NULL",
        "goto",
        "break",
        "continue",
        "_Static_assert",
    }
)

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_NUMBER_RE = re.compile(r"(?:0[xX][0-9A-Fa-f]+|[0-9]+(?:\.[0-9]*)?(?:[eE][+-]?[0-9]+)?)[uUlLfF]*")
_PREPROC_DEFINE_RE = re.compile(r"#\s*define\s+([A-Za-z_]\w*)(?!\()\s+(.+)$")
_PREPROC_INCLUDE_RE = re.compile(r'#\s*include\s*[<"]([^>"]+)[>"]')
_PREPROC_FUNC_MACRO_RE = re.compile(r"#\s*define\s+([A-Za-z_]\w*)\(")
_MULTI_PUNCT = (
    "...",
    ">>=",
    "<<=",
    "->",
    "++",
    "--",
    "<<",
    ">>",
    "<=",
    ">=",
    "==",
    "!=",
    "&&",
    "||",
    "+=",
    "-=",
    "*=",
    "/=",
    "%=",
    "&=",
    "|=",
    "^=",
    "::",
)


@dataclass(frozen=True)
class CSourceError(ValueError):
    code: str
    message: str
    line: int = 1
    column: int = 1

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    line: int
    column: int
    raw: str = ""


@dataclass(frozen=True)
class PinUse:
    value: str | int
    line: int
    column: int


@dataclass(frozen=True)
class CSourceInfo:
    tokens: list[Token]
    defines: dict[str, str | int]
    function_names: frozenset[str]
    string_literals: tuple[str, ...]


def _error(code: str, message: str, line: int, column: int) -> CSourceError:
    return CSourceError(code=code, message=message, line=line, column=column)


def _decode_escape(text: str, index: int, line: int, column: int) -> tuple[str, int]:
    """Decode one backslash escape starting at ``text[index] == '\\\\'``."""
    if index + 1 >= len(text):
        raise _error("c_string_invalid", "Sequenza di escape non terminata.", line, column)
    nxt = text[index + 1]
    simple = {
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "\\": "\\",
        '"': '"',
        "'": "'",
        "0": "\0",
        "a": "\a",
        "b": "\b",
        "f": "\f",
        "v": "\v",
        "?": "?",
    }
    if nxt in simple:
        return simple[nxt], index + 2
    if nxt == "x":
        match = re.match(r"[0-9A-Fa-f]{1,2}", text[index + 2 :])
        if not match:
            raise _error(
                "c_string_invalid", "Escape esadecimale non valido nella stringa.", line, column
            )
        return chr(int(match.group(0), 16)), index + 2 + len(match.group(0))
    if nxt in "01234567":
        match = re.match(r"[0-7]{1,3}", text[index + 1 :])
        assert match is not None
        return chr(int(match.group(0), 8)), index + 1 + len(match.group(0))
    raise _error(
        "c_string_invalid",
        f"Sequenza di escape non supportata `\\{nxt}` nella stringa.",
        line,
        column,
    )


def _read_quoted(text: str, start: int, quote: str, line: int, column: int) -> tuple[str, str, int]:
    """Read a C string/char literal starting at ``start``; return value, raw, next index."""
    i = start + 1
    value: list[str] = []
    while i < len(text):
        ch = text[i]
        if ch == quote:
            raw = text[start : i + 1]
            return "".join(value), raw, i + 1
        if ch == "\n":
            raise _error(
                "c_string_invalid",
                "Stringa o carattere C non terminato prima della fine riga.",
                line,
                column,
            )
        if ch == "\\":
            decoded, i = _decode_escape(text, i, line, column)
            value.append(decoded)
            continue
        value.append(ch)
        i += 1
    raise _error("c_string_invalid", "Stringa o carattere C non terminato.", line, column)


def tokenize_c(code: str) -> list[Token]:
    """Tokenize C source, skipping comments and keeping preprocessor lines."""
    tokens: list[Token] = []
    i = 0
    line = 1
    column = 1
    length = len(code)
    while i < length:
        ch = code[i]
        if ch == "\n":
            i += 1
            line += 1
            column = 1
            continue
        if ch in " \t\r\f\v":
            i += 1
            column += 1
            continue
        if ch == "/" and i + 1 < length and code[i + 1] == "/":
            while i < length and code[i] != "\n":
                i += 1
                column += 1
            continue
        if ch == "/" and i + 1 < length and code[i + 1] == "*":
            start_line, start_col = line, column
            i += 2
            column += 2
            closed = False
            while i < length - 1:
                if code[i] == "*" and code[i + 1] == "/":
                    i += 2
                    column += 2
                    closed = True
                    break
                if code[i] == "\n":
                    i += 1
                    line += 1
                    column = 1
                else:
                    i += 1
                    column += 1
            if not closed:
                raise _error(
                    "c_comment_unterminated",
                    "Commento `/* ... */` non chiuso.",
                    start_line,
                    start_col,
                )
            continue
        if ch == "#":
            start_line, start_col = line, column
            start = i
            while i < length:
                if code[i] == "\n":
                    if i > 0 and code[i - 1] == "\\":
                        i += 1
                        line += 1
                        column = 1
                        continue
                    break
                i += 1
                column += 1
            raw = code[start:i].strip()
            tokens.append(Token("PREPROC", raw, start_line, start_col, raw))
            continue
        if ch in ('"', "'"):
            value, raw, next_index = _read_quoted(code, i, ch, line, column)
            tokens.append(Token("STRING" if ch == '"' else "CHAR", value, line, column, raw))
            column += next_index - i
            i = next_index
            continue
        if ch.isalpha() or ch == "_":
            match = _IDENT_RE.match(code, i)
            assert match is not None
            ident = match.group(0)
            tokens.append(Token("IDENT", ident, line, column, ident))
            i = match.end()
            column += len(ident)
            continue
        if ch.isdigit():
            match = _NUMBER_RE.match(code, i)
            assert match is not None
            raw = match.group(0)
            tokens.append(Token("NUMBER", raw, line, column, raw))
            i = match.end()
            column += len(raw)
            continue
        matched = False
        for punct in _MULTI_PUNCT:
            if code.startswith(punct, i):
                tokens.append(Token("PUNCT", punct, line, column, punct))
                i += len(punct)
                column += len(punct)
                matched = True
                break
        if matched:
            continue
        if ord(ch) < 32 and ch not in "\n\r\t":
            raise _error(
                "c_invalid_character",
                "Il firmware contiene caratteri di controllo non validi.",
                line,
                column,
            )
        tokens.append(Token("PUNCT", ch, line, column, ch))
        i += 1
        column += 1
    return tokens


def _strip_preprocessor_lines(text: str) -> str:
    """Remove preprocessor lines so regex checks only inspect C statements."""
    lines = []
    continued = False
    for line in text.splitlines():
        if continued or line.lstrip().startswith("#"):
            continued = line.rstrip().endswith("\\")
            lines.append("")
        else:
            lines.append(line)
    return "\n".join(lines)


def _check_forbidden_languages(code: str, tokens: list[Token]) -> None:
    plain = _strip_preprocessor_lines(code)
    if '"""' in plain or "'''" in plain:
        raise _error(
            "micropython_not_supported",
            "Sintassi MicroPython non supportata: i firmware devono essere C bare-metal "
            '(`static const char ROBOTFILE_YAML[] = "..."`).',
            plain[: plain.find('"""')].count("\n") + 1
            if '"""' in plain
            else plain[: plain.find("'''")].count("\n") + 1,
            1,
        )
    for match in re.finditer(r"(?m)^\s*(?:async\s+)?def\s+[A-Za-z_]\w*\s*\(", plain):
        line = plain[: match.start()].count("\n") + 1
        raise _error(
            "micropython_not_supported",
            "Sintassi MicroPython non supportata: i firmware devono essere C bare-metal.",
            line,
            1,
        )
    for match in re.finditer(
        r"(?m)^\s*(?:import\s+[A-Za-z_]|from\s+[A-Za-z_]\w*\s+import\b)", plain
    ):
        line = plain[: match.start()].count("\n") + 1
        raise _error(
            "micropython_not_supported",
            "Sintassi MicroPython non supportata: i firmware devono essere C bare-metal.",
            line,
            1,
        )
    for idx, token in enumerate(tokens):
        if token.kind != "IDENT":
            continue
        nxt = tokens[idx + 1] if idx + 1 < len(tokens) else None
        if token.value == "def" or token.value == "import":
            raise _error(
                "micropython_not_supported",
                "Sintassi MicroPython non supportata: i firmware devono essere C bare-metal.",
                token.line,
                token.column,
            )
        if token.value == "from" and nxt is not None and nxt.kind == "IDENT":
            after = tokens[idx + 2] if idx + 2 < len(tokens) else None
            if after is not None and after.value == "import":
                raise _error(
                    "micropython_not_supported",
                    "Sintassi MicroPython non supportata: i firmware devono essere C bare-metal.",
                    token.line,
                    token.column,
                )
        if token.value in {"Pin", "print", "machine"} and (
            token.value == "machine" or (nxt is not None and nxt.value == "(")
        ):
            raise _error(
                "micropython_not_supported",
                "Sintassi MicroPython non supportata: i firmware devono essere C bare-metal.",
                token.line,
                token.column,
            )
        if token.value in FORBIDDEN_ARDUINO_IDENTIFIERS and (
            token.value != "Wire"
            or (nxt is not None and nxt.value == "(")
            or token.value in {"Serial", "String", "HardwareSerial"}
        ):
            raise _error(
                "arduino_not_supported",
                f"Identificatore Arduino `{token.value}` non supportato: usa C bare-metal e il "
                "BSP del simulatore, senza Arduino.",
                token.line,
                token.column,
            )
        if token.value in FORBIDDEN_ARDUINO_FUNCTIONS and nxt is not None and nxt.value == "(":
            raise _error(
                "arduino_not_supported",
                f"API Arduino `{token.value}()` non supportata: usa C bare-metal e le funzioni "
                "BSP documentate.",
                token.line,
                token.column,
            )
        if token.value in FORBIDDEN_CXX_KEYWORDS:
            raise _error(
                "cpp_not_supported",
                f"Costrutto C++ `{token.value}` non supportato: usa C11 bare-metal.",
                token.line,
                token.column,
            )
        if token.value == "std" and nxt is not None and nxt.value == "::":
            raise _error(
                "cpp_not_supported",
                "Costrutto C++ `std::` non supportato: usa C11 bare-metal.",
                token.line,
                token.column,
            )
        if token.value == "::":
            raise _error(
                "cpp_not_supported",
                "Operatore C++ `::` non supportato: usa C11 bare-metal.",
                token.line,
                token.column,
            )


def _parse_preprocessor(tokens: list[Token]) -> tuple[dict[str, str | int], set[str]]:
    defines: dict[str, str | int] = {}
    macros: set[str] = set()
    for token in tokens:
        if token.kind != "PREPROC":
            continue
        include = _PREPROC_INCLUDE_RE.match(token.value)
        if include:
            header = include.group(1)
            if "arduino" in header.lower():
                raise _error(
                    "arduino_not_supported",
                    f"Header Arduino `{header}` non supportato: usa solo header C standard e "
                    '"bsp.h".',
                    token.line,
                    token.column,
                )
            quoted = '"' in token.value
            if header == "bsp.h" and quoted:
                continue
            if header in ALLOWED_HEADERS and not quoted:
                continue
            raise _error(
                "c_header_not_allowed",
                f'Header `{header}` non ammesso: usa solo header C standard e "bsp.h".',
                token.line,
                token.column,
            )
        func_macro = _PREPROC_FUNC_MACRO_RE.match(token.value)
        if func_macro:
            macros.add(func_macro.group(1))
            continue
        define = _PREPROC_DEFINE_RE.match(token.value)
        if not define:
            continue
        name, raw_value = define.group(1), define.group(2).strip()
        if raw_value.startswith('"'):
            value, _, end = _read_quoted(raw_value, 0, '"', token.line, token.column)
            if raw_value[end:].strip():
                continue
            defines[name] = value
        elif re.fullmatch(r"(?:0[xX][0-9A-Fa-f]+|[0-9]+)[uUlL]*", raw_value):
            defines[name] = _parse_int_literal(raw_value) or 0
    return defines, macros


def _parse_int_literal(raw: str) -> int | None:
    text = raw.strip().rstrip("uUlL")
    if not text:
        return None
    try:
        if text.startswith(("0x", "0X")):
            return int(text, 16)
        return int(text, 10)
    except ValueError:
        return None


def _balanced_delimiters(tokens: list[Token]) -> None:
    stack: list[Token] = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for token in tokens:
        if token.kind != "PUNCT":
            continue
        if token.value in "([{":
            stack.append(token)
        elif token.value in ")]}":
            if not stack or stack[-1].value != pairs[token.value]:
                raise _error(
                    "c_delimiter_unbalanced",
                    f"Delimitatore `{token.value}` non corrispondente o inatteso.",
                    token.line,
                    token.column,
                )
            stack.pop()
    if stack:
        opener = stack[-1]
        raise _error(
            "c_delimiter_unbalanced",
            f"Delimitatore `{opener.value}` non chiuso.",
            opener.line,
            opener.column,
        )


def _analyze_structure(tokens: list[Token]) -> tuple[set[str], int, int]:
    """Return function names, top-level brace span for main and main body token range."""
    code_tokens = [token for token in tokens if token.kind != "PREPROC"]
    functions: dict[str, tuple[int, int, int]] = {}
    i = 0
    length = len(code_tokens)
    while i < length:
        if code_tokens[i].value == ";":
            i += 1
            continue
        statement_start = i
        depth = 0
        brace_index = None
        semicolon_index = None
        j = i
        while j < length:
            token = code_tokens[j]
            if token.value in "([":
                depth += 1
            elif token.value in ")]":
                depth -= 1
            elif token.value == "{" and depth == 0:
                brace_index = j
                break
            elif token.value == ";" and depth == 0:
                semicolon_index = j
                break
            j += 1
        if semicolon_index is not None:
            if not _valid_top_level_declaration(code_tokens[statement_start:semicolon_index]):
                token = code_tokens[statement_start]
                raise _error(
                    "c_syntax_invalid",
                    "Dichiarazione C non valida o incompleta (manca `;` o tipo).",
                    token.line,
                    token.column,
                )
            i = semicolon_index + 1
            continue
        if brace_index is None:
            token = code_tokens[statement_start]
            raise _error(
                "c_syntax_invalid",
                "Dichiarazione o funzione C incompleta (manca `;` o `{`).",
                token.line,
                token.column,
            )
        header = code_tokens[statement_start:brace_index]
        function_name = _function_name(header)
        if function_name is not None:
            close = _find_matching_brace(code_tokens, brace_index)
            if close is None:
                token = code_tokens[brace_index]
                raise _error(
                    "c_delimiter_unbalanced",
                    "Blocco `{` non chiuso.",
                    token.line,
                    token.column,
                )
            if function_name in functions:
                token = code_tokens[brace_index]
                raise _error(
                    "c_function_duplicate",
                    f"Funzione `{function_name}` definita più di una volta.",
                    token.line,
                    token.column,
                )
            functions[function_name] = (statement_start, brace_index, close)
            i = close + 1
            continue
        # Struct/enum/union definitions or initializer braces at top level.
        close = _find_matching_brace(code_tokens, brace_index)
        if close is None:
            token = code_tokens[brace_index]
            raise _error(
                "c_delimiter_unbalanced",
                "Blocco `{` non chiuso.",
                token.line,
                token.column,
            )
        i = close + 1
    names = set(functions)
    main_range = functions.get("main")
    return names, main_range[1] if main_range else -1, main_range[2] if main_range else -1


def _find_matching_brace(tokens: list[Token], opener_index: int) -> int | None:
    depth = 0
    for index in range(opener_index, len(tokens)):
        value = tokens[index].value
        if value == "{":
            depth += 1
        elif value == "}":
            depth -= 1
            if depth == 0:
                return index
    return None


def _function_name(header: list[Token]) -> str | None:
    if not header or "=" in [token.value for token in header]:
        return None
    depth = 0
    for index, token in enumerate(header):
        if token.value == "(":
            if depth == 0 and index > 0:
                prev = header[index - 1]
                if prev.kind != "IDENT" or prev.value in CONTROL_KEYWORDS:
                    return None
                if (
                    prev.value in FORBIDDEN_CXX_KEYWORDS
                    or prev.value in FORBIDDEN_ARDUINO_FUNCTIONS
                ):
                    return None
                if index < 2:
                    return None
                return prev.value
            depth += 1
        elif token.value == ")":
            depth -= 1
    return None


def _valid_top_level_declaration(tokens: list[Token]) -> bool:
    if not tokens:
        return False
    if tokens[0].value == "typedef":
        return True
    if any(token.value in {"struct", "enum", "union"} for token in tokens):
        return True
    # Preprocessor-only statement should not reach here, but tolerate empty.
    has_type = any(
        token.kind == "IDENT"
        and (
            token.value in CONTROL_KEYWORDS
            or token.value.endswith("_t")
            or token.value in {"bool", "char", "int", "void", "static", "const", "volatile"}
        )
        for token in tokens[:-1]
    )
    return has_type or len(tokens) >= 2


def _call_arguments(tokens: list[Token]) -> list[list[Token]]:
    if not tokens:
        return []
    groups: list[list[Token]] = []
    current: list[Token] = []
    depth = 0
    for token in tokens:
        if token.value in "([{":
            depth += 1
        elif token.value in ")]}":
            depth -= 1
        if token.value == "," and depth == 0:
            groups.append(current)
            current = []
        else:
            current.append(token)
    if current or tokens:
        groups.append(current)
    return groups


def _iter_calls(tokens: list[Token]) -> list[tuple[str, Token, list[list[Token]]]]:
    calls: list[tuple[str, Token, list[list[Token]]]] = []
    index = 0
    length = len(tokens)
    while index < length:
        token = tokens[index]
        if token.kind == "IDENT" and index + 1 < length and tokens[index + 1].value == "(":
            depth = 0
            end = index + 1
            while end < length:
                if tokens[end].value == "(":
                    depth += 1
                elif tokens[end].value == ")":
                    depth -= 1
                    if depth == 0:
                        break
                end += 1
            args = _call_arguments(tokens[index + 2 : end])
            calls.append((token.value, token, args))
            index += 1
            continue
        index += 1
    return calls


def _check_calls(tokens: list[Token], functions: set[str], macros: set[str]) -> None:
    allowed = (
        ALLOWED_BSP_FUNCTIONS
        | ALLOWED_C_FUNCTIONS
        | functions
        | macros
        | CONTROL_KEYWORDS
        | {"_Alignof", "_Generic"}
    )
    for name, token, _args in _iter_calls(tokens):
        if name in FORBIDDEN_ARDUINO_FUNCTIONS:
            raise _error(
                "arduino_not_supported",
                f"API Arduino `{name}()` non supportata: usa C bare-metal e le funzioni BSP "
                "documentate.",
                token.line,
                token.column,
            )
        if name in FORBIDDEN_UNSAFE_FUNCTIONS:
            raise _error(
                "c_unsafe_function",
                f"Funzione `{name}()` non ammessa nel firmware C bare-metal: niente heap, "
                "printf non sicuri o API Arduino.",
                token.line,
                token.column,
            )
        if name in FORBIDDEN_CXX_KEYWORDS:
            raise _error(
                "cpp_not_supported",
                f"Costrutto C++ `{name}` non supportato: usa C11 bare-metal.",
                token.line,
                token.column,
            )
        if name not in allowed:
            raise _error(
                "c_call_not_allowed",
                f"Chiamata `{name}()` non riconosciuta: usa solo funzioni BSP documentate o "
                "helper definiti nel firmware C.",
                token.line,
                token.column,
            )


def _check_main(tokens: list[Token], functions: set[str], start: int, end: int) -> None:
    if "main" not in functions:
        raise _error(
            "c_main_missing",
            "Entry point mancante: il firmware C bare-metal deve definire `int main(void)`.",
            1,
            1,
        )
    # Check main signature and superloop/ISR lifecycle.
    body = tokens[start:end] if start >= 0 and end >= 0 else []
    has_loop = any(token.value in {"for", "while", "do"} for token in body)
    if not has_loop:
        raise _error(
            "c_main_loop_missing",
            "`main` deve avviare init BSP e un superloop (`for (;;)` / `while`) o ISR.",
            body[0].line if body else 1,
            body[0].column if body else 1,
        )


def _collect_string_literals(tokens: list[Token]) -> tuple[str, ...]:
    return tuple(token.value for token in tokens if token.kind == "STRING")


def analyze_c_source(code: str) -> CSourceInfo:
    _check_forbidden_languages(code, [])
    tokens = tokenize_c(code)
    _check_forbidden_languages(code, tokens)
    defines, macros = _parse_preprocessor(tokens)
    _balanced_delimiters(tokens)
    code_tokens = [token for token in tokens if token.kind != "PREPROC"]
    functions, main_start, main_end = _analyze_structure(tokens)
    _check_calls(code_tokens, functions, macros)
    _check_main(code_tokens, functions, main_start, main_end)
    return CSourceInfo(
        tokens=tokens,
        defines=defines,
        function_names=frozenset(functions),
        string_literals=_collect_string_literals(tokens),
    )


def extract_pin_uses(
    code: str, calls: set[str] | None = None
) -> tuple[list[PinUse], dict[str, str | int]]:
    """Resolve pin arguments of BSP GPIO calls using numeric/string/#define values."""
    tokens = tokenize_c(code)
    info_defines, _macros = _parse_preprocessor(tokens)
    code_tokens = [token for token in tokens if token.kind != "PREPROC"]
    target_calls = calls or {
        "bsp_gpio_init",
        "bsp_gpio_write",
        "bsp_gpio_read",
        "bsp_gpio_toggle",
    }
    uses: list[PinUse] = []
    for name, token, args in _iter_calls(code_tokens):
        if name not in target_calls or not args:
            continue
        arg = args[0]
        value_tokens = [item for item in arg if item.value not in ("(", ")")]
        if len(value_tokens) != 1:
            raise _error(
                "c_pin_not_constant",
                "Il pin usato dal firmware non è una costante verificabile sul pinout "
                f"della board (chiamata `{name}`).",
                token.line,
                token.column,
            )
        value_token = value_tokens[0]
        if value_token.kind == "NUMBER":
            parsed = _parse_int_literal(value_token.value)
            if parsed is None:
                raise _error(
                    "c_pin_not_constant",
                    "Il pin numerico usato dal firmware non è valido.",
                    value_token.line,
                    value_token.column,
                )
            uses.append(PinUse(parsed, value_token.line, value_token.column))
        elif value_token.kind == "STRING":
            uses.append(PinUse(value_token.value, value_token.line, value_token.column))
        elif value_token.kind == "IDENT" and value_token.value in info_defines:
            uses.append(
                PinUse(info_defines[value_token.value], value_token.line, value_token.column)
            )
        else:
            raise _error(
                "c_pin_not_constant",
                "Il pin usato dal firmware non è una costante verificabile sul pinout "
                f"della board (chiamata `{name}`).",
                value_token.line,
                value_token.column,
            )
    return uses, info_defines


def parse_int_literal(raw: str) -> int | None:
    return _parse_int_literal(raw)
