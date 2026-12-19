export const MAX_ROBOTFILE_BYTES = 64 * 1024;
export const ROBOTFILE_SCHEMA_VERSION = '1';

export interface RobotfileYamlError {
  line: number;
  column: number;
  message: string;
}

export type RobotfileValidationResult =
  | { valid: true; document: Record<string, unknown> }
  | ({ valid: false } & RobotfileYamlError);

type YamlMap = Record<string, unknown>;

class YamlFloat {
  raw: string;
  value: number;

  constructor(raw: string, value: number) {
    this.raw = raw;
    this.value = value;
  }
}

interface LogicalLine {
  line: number;
  indent: number;
  content: string;
}

class YamlSyntaxError extends Error {
  line: number;
  column: number;

  constructor(line: number, column: number, message: string) {
    super(message);
    this.line = line;
    this.column = column;
  }
}

class SchemaError extends Error {
  path: string;

  constructor(message: string, path: string) {
    super(message);
    this.path = path;
  }
}

const TOP_LEVEL_KEYS = new Set([
  'robotfile',
  'name',
  'description',
  'hardware',
  'firmware_version',
  'heartbeat_interval_s',
  'channels',
  'commands',
]);
const REQUIRED_TOP_LEVEL_KEYS = [
  'robotfile',
  'name',
  'hardware',
  'firmware_version',
  'heartbeat_interval_s',
  'channels',
  'commands',
];
const CHANNEL_KEYS = new Set(['name', 'direction', 'qos', 'fields']);
const COMMAND_KEYS = new Set(['name', 'description', 'timeout_s', 'params']);
const FIELD_KEYS = new Set([
  'key',
  'type',
  'required',
  'unit',
  'min',
  'max',
  'min_length',
  'max_length',
  'values',
]);
const PARAM_KEYS = new Set([
  'name',
  'type',
  'required',
  'min',
  'max',
  'min_length',
  'max_length',
  'values',
]);
const SCALAR_TYPES = new Set(['string', 'integer', 'number', 'boolean', 'enum']);

const SLUG_RE = /^[a-z0-9][a-z0-9-]{1,62}$/;
const CHANNEL_NAME_RE = /^[a-z][a-z0-9_]{1,31}$/;
const FIELD_NAME_RE = /^[A-Za-z_][A-Za-z0-9_]{0,63}$/;
const HARDWARE_CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$/;
const SEMVER_RE =
  /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/;
function hasControlCharacters(value: string): boolean {
  for (const char of value) {
    const code = char.codePointAt(0) ?? 0;
    if ((code < 32 && code !== 9 && code !== 10 && code !== 13) || code === 127) {
      return true;
    }
  }
  return false;
}

function hasAnyControlCharacter(value: string): boolean {
  for (const char of value) {
    const code = char.codePointAt(0) ?? 0;
    if (code < 32 || code === 127) {
      return true;
    }
  }
  return false;
}

function escapeRemainingControls(value: string): string {
  let result = '';
  for (const char of value) {
    const code = char.codePointAt(0) ?? 0;
    if ((code < 32 && code !== 9 && code !== 10 && code !== 13) || code === 127) {
      result += `\\x${code.toString(16).padStart(2, '0')}`;
    } else {
      result += char;
    }
  }
  return result;
}

function isMapping(value: unknown): value is YamlMap {
  return (
    typeof value === 'object' &&
    value !== null &&
    !Array.isArray(value) &&
    !(value instanceof YamlFloat)
  );
}

function isFloat(value: unknown): value is YamlFloat {
  return value instanceof YamlFloat;
}

function isIntValue(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && Number.isFinite(value);
}

function isNumberValue(value: unknown): boolean {
  if (isFloat(value)) {
    return Number.isFinite(value.value);
  }
  return typeof value === 'number' && Number.isFinite(value);
}

function numericValue(value: unknown): number {
  return isFloat(value) ? value.value : (value as number);
}

function byteLength(text: string): number {
  return new TextEncoder().encode(text).length;
}

function stripBom(text: string): string {
  return text.startsWith('\ufeff') ? text.slice(1) : text;
}

function normalizeLineEndings(text: string): string {
  return stripBom(text).replace(/\r\n?/g, '\n');
}

function stripInlineComment(raw: string): string {
  let quote: '"' | "'" | null = null;
  for (let index = 0; index < raw.length; index += 1) {
    const ch = raw[index];
    if (quote === '"') {
      if (ch === '\\') {
        index += 1;
      } else if (ch === '"') {
        quote = null;
      }
      continue;
    }
    if (quote === "'") {
      if (ch === "'" && raw[index + 1] === "'") {
        index += 1;
      } else if (ch === "'") {
        quote = null;
      }
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      continue;
    }
    if (ch === '#' && (index === 0 || /\s/.test(raw[index - 1]))) {
      return raw.slice(0, index);
    }
  }
  return raw;
}

function parseQuotedDouble(raw: string, line: LogicalLine, column: number): string {
  let result = '';
  let index = 1;
  while (index < raw.length) {
    const ch = raw[index];
    if (ch === '"') {
      if (raw.slice(index + 1).trim() !== '') {
        throw new YamlSyntaxError(
          line.line,
          column + index + 1,
          'Testo non valido dopo la stringa tra virgolette.',
        );
      }
      return result;
    }
    if (ch !== '\\') {
      result += ch;
      index += 1;
      continue;
    }
    index += 1;
    if (index >= raw.length) {
      break;
    }
    const escaped = raw[index];
    const simple: Record<string, string> = {
      '0': '\0',
      a: '\x07',
      b: '\b',
      t: '\t',
      n: '\n',
      v: '\v',
      f: '\f',
      r: '\r',
      e: '\x1b',
      ' ': ' ',
      '"': '"',
      '/': '/',
      '\\': '\\',
      N: '\u0085',
      _: '\u00a0',
      L: '\u2028',
      P: '\u2029',
    };
    if (escaped in simple) {
      result += simple[escaped];
      index += 1;
      continue;
    }
    if (escaped === 'x' || escaped === 'u' || escaped === 'U') {
      const digits = escaped === 'x' ? 2 : escaped === 'u' ? 4 : 8;
      const hex = raw.slice(index + 1, index + 1 + digits);
      if (!new RegExp(`^[0-9a-fA-F]{${digits}}$`).test(hex)) {
        throw new YamlSyntaxError(
          line.line,
          column + index,
          'Sequenza di escape Unicode non valida.',
        );
      }
      const codePoint = Number.parseInt(hex, 16);
      if (!Number.isFinite(codePoint) || codePoint > 0x10ffff) {
        throw new YamlSyntaxError(line.line, column + index, 'Carattere Unicode non valido.');
      }
      result += String.fromCodePoint(codePoint);
      index += 1 + digits;
      continue;
    }
    throw new YamlSyntaxError(
      line.line,
      column + index,
      `Sequenza di escape non valida: \\${escaped}.`,
    );
  }
  throw new YamlSyntaxError(line.line, column, 'Virgolette doppie non chiuse.');
}

function parseQuotedSingle(raw: string, line: LogicalLine, column: number): string {
  let result = '';
  let index = 1;
  while (index < raw.length) {
    const ch = raw[index];
    if (ch === "'") {
      if (raw[index + 1] === "'") {
        result += "'";
        index += 2;
        continue;
      }
      if (raw.slice(index + 1).trim() !== '') {
        throw new YamlSyntaxError(
          line.line,
          column + index + 1,
          'Testo non valido dopo la stringa tra apici.',
        );
      }
      return result;
    }
    result += ch;
    index += 1;
  }
  throw new YamlSyntaxError(line.line, column, 'Apici singoli non chiusi.');
}

function splitFlowItems(inner: string): string[] {
  const items: string[] = [];
  let current = '';
  let quote: '"' | "'" | null = null;
  let depth = 0;
  for (let index = 0; index < inner.length; index += 1) {
    const ch = inner[index];
    if (quote === '"') {
      current += ch;
      if (ch === '\\' && index + 1 < inner.length) {
        current += inner[index + 1];
        index += 1;
      } else if (ch === '"') {
        quote = null;
      }
      continue;
    }
    if (quote === "'") {
      current += ch;
      if (ch === "'" && inner[index + 1] === "'") {
        current += "'";
        index += 1;
      } else if (ch === "'") {
        quote = null;
      }
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      current += ch;
      continue;
    }
    if (ch === '[' || ch === '{') {
      depth += 1;
    } else if (ch === ']' || ch === '}') {
      depth -= 1;
    }
    if (ch === ',' && depth === 0) {
      items.push(current);
      current = '';
    } else {
      current += ch;
    }
  }
  if (quote !== null) {
    throw new Error('Virgolette non chiuse.');
  }
  items.push(current);
  return items;
}

function parsePlainScalar(raw: string): unknown {
  const text = raw.trim();
  if (text === '' || text === '~' || text === 'null' || text === 'Null' || text === 'NULL') {
    return null;
  }
  if (text === 'true' || text === 'True' || text === 'TRUE') {
    return true;
  }
  if (text === 'false' || text === 'False' || text === 'FALSE') {
    return false;
  }
  if (/^[-+]?(?:0|[1-9][0-9]*)$/.test(text)) {
    return Number(text);
  }
  if (
    /^(?:[-+]?(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?|[-+]?[0-9]+[eE][-+]?[0-9]+)$/.test(
      text,
    )
  ) {
    return new YamlFloat(text, Number(text));
  }
  return text;
}

function parseInlineScalar(raw: string, line: LogicalLine, column: number): unknown {
  const text = stripInlineComment(raw).trim();
  if (text === '') {
    return null;
  }
  if (text.startsWith('&') || text.startsWith('*')) {
    throw new YamlSyntaxError(
      line.line,
      column,
      'Ancore e alias YAML non sono consentiti.',
    );
  }
  if (text.startsWith('"')) {
    return parseQuotedDouble(text, line, column);
  }
  if (text.startsWith("'")) {
    return parseQuotedSingle(text, line, column);
  }
  if (text.startsWith('[')) {
    return parseFlowSequence(text, line, column);
  }
  if (text.startsWith('{')) {
    return parseFlowMapping(text, line, column);
  }
  if (/^[|>]/.test(text)) {
    throw new YamlSyntaxError(
      line.line,
      column,
      'I blocchi di testo YAML (| e >) non sono supportati nell’editor.',
    );
  }
  return parsePlainScalar(text);
}

function parseFlowSequence(text: string, line: LogicalLine, column: number): unknown[] {
  const close = text.lastIndexOf(']');
  if (close < 0 || text.slice(close + 1).trim() !== '') {
    throw new YamlSyntaxError(line.line, column, 'Elenco YAML non chiuso correttamente.');
  }
  const inner = text.slice(1, close).trim();
  if (inner === '') {
    return [];
  }
  try {
    return splitFlowItems(inner).map((item) =>
      parseInlineScalar(item.trim(), line, column + 1),
    );
  } catch (err) {
    if (err instanceof YamlSyntaxError) {
      throw err;
    }
    throw new YamlSyntaxError(line.line, column, (err as Error).message);
  }
}

function parseFlowMapping(text: string, line: LogicalLine, column: number): YamlMap {
  const close = text.lastIndexOf('}');
  if (close < 0 || text.slice(close + 1).trim() !== '') {
    throw new YamlSyntaxError(line.line, column, 'Mappa YAML non chiusa correttamente.');
  }
  const inner = text.slice(1, close).trim();
  const result: YamlMap = {};
  if (inner === '') {
    return result;
  }
  for (const item of splitFlowItems(inner)) {
    const separator = item.indexOf(':');
    if (separator < 0) {
      throw new YamlSyntaxError(
        line.line,
        column,
        'Atteso "chiave: valore" nella mappa YAML.',
      );
    }
    const key = item.slice(0, separator).trim().replace(/^["']|["']$/g, '');
    if (!key) {
      throw new YamlSyntaxError(line.line, column, 'Chiave YAML mancante.');
    }
    if (key in result) {
      throw new YamlSyntaxError(line.line, column, `Chiave duplicata "${key}".`);
    }
    result[key] = parseInlineScalar(item.slice(separator + 1).trim(), line, column);
  }
  return result;
}

function logicalLines(text: string): LogicalLine[] {
  const normalized = normalizeLineEndings(text);
  const rawLines = normalized.split('\n');
  const lines: LogicalLine[] = [];
  rawLines.forEach((raw, index) => {
    const lineNumber = index + 1;
    if (raw.includes('\t')) {
      const tabIndex = raw.indexOf('\t');
      throw new YamlSyntaxError(
        lineNumber,
        tabIndex + 1,
        'Usa spazi (2) per l’indentazione, non tabulazioni.',
      );
    }
    if (raw.trim() === '' || raw.trim().startsWith('#')) {
      return;
    }
    const indent = raw.match(/^ */)?.[0].length ?? 0;
    if (indent % 2 !== 0) {
      throw new YamlSyntaxError(
        lineNumber,
        indent + 1,
        'Indentazione non valida: usa multipli di 2 spazi.',
      );
    }
    lines.push({ line: lineNumber, indent, content: raw.slice(indent) });
  });
  return lines;
}

function isSequenceLine(content: string): boolean {
  return content === '-' || content.startsWith('- ');
}

function isKeyValue(content: string): boolean {
  return /^[A-Za-z0-9_.-]+\s*:(?:\s|$)/.test(content);
}

interface ParseContext {
  lines: LogicalLine[];
}

function parseMappingEntry(
  context: ParseContext,
  content: string,
  line: LogicalLine,
  mapIndent: number,
  target: YamlMap,
  nextIndex: number,
): number {
  const cleaned = stripInlineComment(content);
  const match = cleaned.match(/^([A-Za-z0-9_.-]+)\s*:(?:\s+(.*))?$/);
  if (!match) {
    throw new YamlSyntaxError(
      line.line,
      mapIndent + 1,
      'Atteso "chiave: valore".',
    );
  }
  const key = match[1];
  const rawValue = (match[2] ?? '').trim();
  if (Object.prototype.hasOwnProperty.call(target, key)) {
    throw new YamlSyntaxError(line.line, mapIndent + 1, `Chiave duplicata "${key}".`);
  }
  let index = nextIndex;
  let value: unknown;
  if (rawValue === '') {
    const next = context.lines[index];
    if (next && next.indent > mapIndent) {
      const child = parseBlock(context, index, next.indent);
      value = child.value;
      index = child.next;
    } else if (
      next &&
      next.indent === mapIndent &&
      isSequenceLine(next.content)
    ) {
      const child = parseBlock(context, index, mapIndent);
      value = child.value;
      index = child.next;
    } else {
      value = null;
    }
  } else {
    const valueColumn = line.content.indexOf(rawValue);
    value = parseInlineScalar(rawValue, line, Math.max(mapIndent + 1, valueColumn + 1));
  }
  target[key] = value;
  return index;
}

function parseMapping(
  context: ParseContext,
  startIndex: number,
  indent: number,
  initial?: { content: string; line: LogicalLine; columnIndent: number },
): { value: YamlMap; next: number } {
  const result: YamlMap = {};
  let index = startIndex;
  if (initial) {
    index = parseMappingEntry(
      context,
      initial.content,
      initial.line,
      initial.columnIndent,
      result,
      index,
    );
  }
  while (index < context.lines.length) {
    const line = context.lines[index];
    if (line.indent < indent) {
      break;
    }
    if (line.indent > indent) {
      throw new YamlSyntaxError(
        line.line,
        line.indent + 1,
        'Indentazione non valida.',
      );
    }
    if (isSequenceLine(line.content)) {
      if (initial && line.indent === indent) {
        // The sequence is a sibling of the seeded mapping, handled by caller.
        break;
      }
      throw new YamlSyntaxError(
        line.line,
        line.indent + 1,
        'Voce di elenco inattesa dentro una mappa YAML.',
      );
    }
    index = parseMappingEntry(context, line.content, line, indent, result, index + 1);
  }
  return { value: result, next: index };
}

function parseSequence(
  context: ParseContext,
  startIndex: number,
  indent: number,
): { value: unknown[]; next: number } {
  const result: unknown[] = [];
  let index = startIndex;
  while (index < context.lines.length) {
    const line = context.lines[index];
    if (line.indent < indent) {
      break;
    }
    if (line.indent > indent) {
      throw new YamlSyntaxError(
        line.line,
        line.indent + 1,
        'Indentazione non valida.',
      );
    }
    if (!isSequenceLine(line.content)) {
      break;
    }
    const afterDash = line.content.slice(1);
    const trimmedAfterDash = afterDash.trimStart();
    const spacing = afterDash.length - trimmedAfterDash.length;
    if (trimmedAfterDash === '') {
      index += 1;
      const next = context.lines[index];
      if (next && next.indent > indent) {
        const child = parseBlock(context, index, next.indent);
        result.push(child.value);
        index = child.next;
      } else {
        result.push(null);
      }
      continue;
    }
    if (isKeyValue(trimmedAfterDash)) {
      const mapIndent = indent + 1 + spacing;
      const child = parseMapping(context, index + 1, mapIndent, {
        content: trimmedAfterDash,
        line,
        columnIndent: mapIndent,
      });
      result.push(child.value);
      index = child.next;
      continue;
    }
    result.push(
      parseInlineScalar(
        trimmedAfterDash,
        line,
        indent + 1 + (spacing || 1),
      ),
    );
    index += 1;
  }
  return { value: result, next: index };
}

function parseBlock(
  context: ParseContext,
  startIndex: number,
  indent: number,
): { value: unknown; next: number } {
  const line = context.lines[startIndex];
  if (!line) {
    return { value: null, next: startIndex };
  }
  if (line.indent !== indent) {
    throw new YamlSyntaxError(
      line.line,
      line.indent + 1,
      'Indentazione non valida.',
    );
  }
  if (isSequenceLine(line.content)) {
    return parseSequence(context, startIndex, indent);
  }
  return parseMapping(context, startIndex, indent);
}

function parseYamlDocument(text: string): unknown {
  if (byteLength(text) > MAX_ROBOTFILE_BYTES) {
    throw new YamlSyntaxError(
      1,
      1,
      `RobotFile supera il limite di 64 KiB (${byteLength(text)} byte).`,
    );
  }
  const normalized = normalizeLineEndings(text);
  if (normalized.trimStart().startsWith('{') || normalized.trimStart().startsWith('[')) {
    throw new YamlSyntaxError(1, 1, 'Il RobotFile deve essere in YAML, non in JSON.');
  }
  const lines = logicalLines(normalized);
  if (lines.length === 0) {
    return null;
  }
  if (lines[0].indent !== 0) {
    throw new YamlSyntaxError(
      lines[0].line,
      lines[0].indent + 1,
      'Indentazione non valida.',
    );
  }
  const parsed = parseBlock({ lines }, 0, 0);
  if (parsed.next < lines.length) {
    const unexpected = lines[parsed.next];
    throw new YamlSyntaxError(
      unexpected.line,
      unexpected.indent + 1,
      'Indentazione o contenuto YAML inatteso.',
    );
  }
  return parsed.value;
}

function schemaError(message: string, path: string): never {
  throw new SchemaError(message, path);
}

function joinPath(parent: string, key: string): string {
  return parent ? `${parent}.${key}` : key;
}

function requireMapping(value: unknown, path: string): YamlMap {
  if (!isMapping(value)) {
    schemaError(`\`${path}\` deve essere una mappa YAML.`, path);
  }
  return value;
}

function checkAllowedKeys(mapping: YamlMap, allowed: Set<string>, base: string): void {
  for (const key of Object.keys(mapping)) {
    if (!allowed.has(key)) {
      schemaError(`Campo sconosciuto "${key}" in ${base}.`, joinPath(base, key));
    }
  }
}

function requireKeys(mapping: YamlMap, keys: string[], base: string): void {
  for (const key of keys) {
    if (!Object.prototype.hasOwnProperty.call(mapping, key)) {
      schemaError(`Manca il campo obbligatorio "${key}" in ${base || 'documento'}.`, joinPath(base, key));
    }
  }
}

function checkString(
  value: unknown,
  path: string,
  options: { minLen?: number; maxLen?: number } = {},
): string {
  if (typeof value !== 'string') {
    schemaError(`\`${path}\` deve essere una stringa.`, path);
  }
  if (hasControlCharacters(value)) {
    schemaError(`\`${path}\` contiene caratteri di controllo non validi.`, path);
  }
  if (options.minLen !== undefined && value.length < options.minLen) {
    schemaError(`\`${path}\` deve avere almeno ${options.minLen} caratteri.`, path);
  }
  if (options.maxLen !== undefined && value.length > options.maxLen) {
    schemaError(`\`${path}\` deve avere al massimo ${options.maxLen} caratteri.`, path);
  }
  return value;
}

function checkIntRange(value: unknown, path: string, minimum: number, maximum: number): number {
  if (!isIntValue(value)) {
    schemaError(`\`${path}\` deve essere un intero.`, path);
  }
  if (value < minimum || value > maximum) {
    schemaError(`\`${path}\` deve essere compreso tra ${minimum} e ${maximum}.`, path);
  }
  return value;
}

function validateScalarConstraints(
  mapping: YamlMap,
  base: string,
  keyField: 'key' | 'name',
  allowedKeys: Set<string>,
): YamlMap {
  checkAllowedKeys(mapping, allowedKeys, base);
  requireKeys(mapping, [keyField, 'type'], base);

  const keyPath = joinPath(base, keyField);
  const rawKey = mapping[keyField];
  if (typeof rawKey !== 'string' || !FIELD_NAME_RE.test(rawKey)) {
    schemaError(`\`${keyPath}\` deve corrispondere a ${FIELD_NAME_RE.source}.`, keyPath);
  }
  const typePath = joinPath(base, 'type');
  const fieldType = mapping.type;
  if (typeof fieldType !== 'string' || !SCALAR_TYPES.has(fieldType)) {
    schemaError(
      `\`${typePath}\` deve essere uno tra: boolean, enum, integer, number, string.`,
      typePath,
    );
  }
  const requiredPath = joinPath(base, 'required');
  const required = Object.prototype.hasOwnProperty.call(mapping, 'required')
    ? mapping.required
    : false;
  if (typeof required !== 'boolean') {
    schemaError(`\`${requiredPath}\` deve essere un booleano.`, requiredPath);
  }
  const normalized: YamlMap = {
    [keyField]: rawKey,
    type: fieldType,
    required,
  };

  if (Object.prototype.hasOwnProperty.call(mapping, 'unit')) {
    const unitPath = joinPath(base, 'unit');
    normalized.unit = checkString(mapping.unit, unitPath, { minLen: 1, maxLen: 32 });
  }

  if (fieldType === 'integer' || fieldType === 'number') {
    for (const unsupported of ['min_length', 'max_length', 'values']) {
      if (Object.prototype.hasOwnProperty.call(mapping, unsupported)) {
        const path = joinPath(base, unsupported);
        schemaError(`\`${path}\` non è ammesso per il tipo ${fieldType}.`, path);
      }
    }
    for (const bound of ['min', 'max'] as const) {
      if (Object.prototype.hasOwnProperty.call(mapping, bound)) {
        const path = joinPath(base, bound);
        const value = mapping[bound];
        if (fieldType === 'integer') {
          if (!isIntValue(value)) {
            schemaError(`\`${path}\` deve essere un intero.`, path);
          }
        } else if (!isNumberValue(value)) {
          schemaError(`\`${path}\` deve essere un numero.`, path);
        }
        normalized[bound] = value;
      }
    }
    if (
      Object.prototype.hasOwnProperty.call(normalized, 'min') &&
      Object.prototype.hasOwnProperty.call(normalized, 'max') &&
      numericValue(normalized.min) > numericValue(normalized.max)
    ) {
      const path = joinPath(base, 'max');
      schemaError(`\`${path}\` deve essere maggiore o uguale a \`min\`.`, path);
    }
  } else if (fieldType === 'string') {
    for (const unsupported of ['min', 'max', 'values', 'unit']) {
      if (Object.prototype.hasOwnProperty.call(mapping, unsupported)) {
        const path = joinPath(base, unsupported);
        schemaError(`\`${path}\` non è ammesso per il tipo string.`, path);
      }
    }
    if (Object.prototype.hasOwnProperty.call(mapping, 'min_length')) {
      const path = joinPath(base, 'min_length');
      if (!isIntValue(mapping.min_length) || mapping.min_length < 0) {
        schemaError(`\`${path}\` deve essere un intero non negativo.`, path);
      }
      normalized.min_length = mapping.min_length;
    }
    if (Object.prototype.hasOwnProperty.call(mapping, 'max_length')) {
      const path = joinPath(base, 'max_length');
      if (!isIntValue(mapping.max_length) || mapping.max_length < 1) {
        schemaError(`\`${path}\` deve essere un intero positivo.`, path);
      }
      normalized.max_length = mapping.max_length;
    }
    if (
      Object.prototype.hasOwnProperty.call(normalized, 'min_length') &&
      Object.prototype.hasOwnProperty.call(normalized, 'max_length') &&
      (normalized.min_length as number) > (normalized.max_length as number)
    ) {
      const path = joinPath(base, 'max_length');
      schemaError(`\`${path}\` deve essere maggiore o uguale a \`min_length\`.`, path);
    }
  } else if (fieldType === 'boolean') {
    for (const unsupported of [
      'min',
      'max',
      'min_length',
      'max_length',
      'values',
      'unit',
    ]) {
      if (Object.prototype.hasOwnProperty.call(mapping, unsupported)) {
        const path = joinPath(base, unsupported);
        schemaError(`\`${path}\` non è ammesso per il tipo boolean.`, path);
      }
    }
  } else {
    for (const unsupported of ['min', 'max', 'min_length', 'max_length', 'unit']) {
      if (Object.prototype.hasOwnProperty.call(mapping, unsupported)) {
        const path = joinPath(base, unsupported);
        schemaError(`\`${path}\` non è ammesso per il tipo enum.`, path);
      }
    }
    const valuesPath = joinPath(base, 'values');
    if (!Object.prototype.hasOwnProperty.call(mapping, 'values')) {
      schemaError(`Manca il campo obbligatorio "values" per enum in ${base}.`, valuesPath);
    }
    const values = mapping.values;
    if (!Array.isArray(values) || values.length < 1 || values.length > 64) {
      schemaError(`\`${valuesPath}\` deve essere un elenco con 1–64 elementi.`, valuesPath);
    }
    const normalizedValues: unknown[] = [];
    const seen = new Set<string>();
    values.forEach((value, index) => {
      const itemPath = `${valuesPath}[${index}]`;
      if (typeof value === 'string') {
        if (value.length > 64) {
          schemaError(`\`${itemPath}\` deve avere al massimo 64 caratteri.`, itemPath);
        }
        if (hasControlCharacters(value)) {
          schemaError(`\`${itemPath}\` contiene caratteri di controllo non validi.`, itemPath);
        }
      } else if (typeof value === 'boolean' || isIntValue(value)) {
        // Valid scalar values.
      } else if (isFloat(value)) {
        if (!Number.isFinite(value.value)) {
          schemaError(`\`${itemPath}\` deve essere un numero finito.`, itemPath);
        }
      } else if (typeof value === 'number' && Number.isFinite(value)) {
        // Plain number (the parser wraps floats, but keep this defensive).
      } else {
        schemaError(
          `\`${itemPath}\` deve essere una stringa, un numero o un booleano.`,
          itemPath,
        );
      }
      const dedupe = `${typeof value}:${isFloat(value) ? value.value : String(value)}`;
      if (seen.has(dedupe)) {
        schemaError(`Valore enum duplicato in \`${itemPath}\`.`, itemPath);
      }
      seen.add(dedupe);
      normalizedValues.push(value);
    });
    normalized.values = normalizedValues;
  }
  return normalized;
}

function validateField(mapping: unknown, base: string): YamlMap {
  const obj = requireMapping(mapping, base);
  return validateScalarConstraints(obj, base, 'key', FIELD_KEYS);
}

function validateParam(mapping: unknown, base: string): YamlMap {
  const obj = requireMapping(mapping, base);
  return validateScalarConstraints(obj, base, 'name', PARAM_KEYS);
}

function validateChannels(value: unknown): YamlMap[] {
  const base = 'channels';
  if (!Array.isArray(value) || value.length < 1 || value.length > 16) {
    schemaError('`channels` deve essere un elenco con 1–16 elementi.', base);
  }
  const result: YamlMap[] = [];
  const seenNames = new Set<string>();
  value.forEach((item, index) => {
    const channelPath = `${base}[${index}]`;
    const obj = requireMapping(item, channelPath);
    checkAllowedKeys(obj, CHANNEL_KEYS, channelPath);
    requireKeys(obj, ['name', 'direction', 'qos', 'fields'], channelPath);
    const namePath = joinPath(channelPath, 'name');
    const name = obj.name;
    if (typeof name !== 'string' || !CHANNEL_NAME_RE.test(name)) {
      schemaError(`\`${namePath}\` deve corrispondere a ${CHANNEL_NAME_RE.source}.`, namePath);
    }
    if (seenNames.has(name)) {
      schemaError(`Nome canale duplicato "${name}".`, namePath);
    }
    seenNames.add(name);
    const directionPath = joinPath(channelPath, 'direction');
    if (obj.direction !== 'uplink') {
      schemaError(`\`${directionPath}\` deve essere "uplink" in v1.`, directionPath);
    }
    const qosPath = joinPath(channelPath, 'qos');
    if (!isIntValue(obj.qos) || (obj.qos !== 0 && obj.qos !== 1)) {
      schemaError(`\`${qosPath}\` deve essere 0 o 1.`, qosPath);
    }
    const fieldsPath = joinPath(channelPath, 'fields');
    const fields = obj.fields;
    if (!Array.isArray(fields) || fields.length < 1 || fields.length > 64) {
      schemaError(`\`${fieldsPath}\` deve essere un elenco con 1–64 elementi.`, fieldsPath);
    }
    const normalizedFields: YamlMap[] = [];
    const seenFields = new Set<string>();
    fields.forEach((field, fieldIndex) => {
      const fieldPath = `${fieldsPath}[${fieldIndex}]`;
      const normalizedField = validateField(field, fieldPath);
      const key = normalizedField.key as string;
      if (seenFields.has(key)) {
        const keyPath = joinPath(fieldPath, 'key');
        schemaError(`Chiave campo duplicata "${key}".`, keyPath);
      }
      seenFields.add(key);
      normalizedFields.push(normalizedField);
    });
    result.push({
      name,
      direction: obj.direction,
      qos: obj.qos as number,
      fields: normalizedFields,
    });
  });
  return result;
}

function validateCommands(value: unknown): YamlMap[] {
  const base = 'commands';
  if (!Array.isArray(value) || value.length > 32) {
    schemaError('`commands` deve essere un elenco con 0–32 elementi.', base);
  }
  const result: YamlMap[] = [];
  const seenNames = new Set<string>();
  value.forEach((item, index) => {
    const commandPath = `${base}[${index}]`;
    const obj = requireMapping(item, commandPath);
    checkAllowedKeys(obj, COMMAND_KEYS, commandPath);
    requireKeys(obj, ['name', 'params'], commandPath);
    const namePath = joinPath(commandPath, 'name');
    const name = obj.name;
    if (typeof name !== 'string' || !CHANNEL_NAME_RE.test(name)) {
      schemaError(`\`${namePath}\` deve corrispondere a ${CHANNEL_NAME_RE.source}.`, namePath);
    }
    if (seenNames.has(name)) {
      schemaError(`Nome comando duplicato "${name}".`, namePath);
    }
    seenNames.add(name);
    const normalizedCommand: YamlMap = { name };
    if (Object.prototype.hasOwnProperty.call(obj, 'description')) {
      const descriptionPath = joinPath(commandPath, 'description');
      normalizedCommand.description = checkString(obj.description, descriptionPath, {
        maxLen: 512,
      });
    }
    const timeoutPath = joinPath(commandPath, 'timeout_s');
    const timeoutRaw = Object.prototype.hasOwnProperty.call(obj, 'timeout_s')
      ? obj.timeout_s
      : 10;
    normalizedCommand.timeout_s = checkIntRange(timeoutRaw, timeoutPath, 1, 300);
    const paramsPath = joinPath(commandPath, 'params');
    const params = obj.params;
    if (!Array.isArray(params) || params.length > 64) {
      schemaError(`\`${paramsPath}\` deve essere un elenco con 0–64 elementi.`, paramsPath);
    }
    const normalizedParams: YamlMap[] = [];
    const seenParams = new Set<string>();
    params.forEach((param, paramIndex) => {
      const paramPath = `${paramsPath}[${paramIndex}]`;
      const normalizedParam = validateParam(param, paramPath);
      const key = normalizedParam.name as string;
      if (seenParams.has(key)) {
        const keyPath = joinPath(paramPath, 'name');
        schemaError(`Nome parametro duplicato "${key}".`, keyPath);
      }
      seenParams.add(key);
      normalizedParams.push(normalizedParam);
    });
    normalizedCommand.params = normalizedParams;
    result.push(normalizedCommand);
  });
  return result;
}

function validateDocument(document: unknown): YamlMap {
  if (!isMapping(document)) {
    schemaError('Il RobotFile deve essere una mappa YAML.', '$');
  }
  const doc: YamlMap = { ...document };
  requireKeys(doc, ['robotfile'], '');
  if (typeof doc.robotfile !== 'string') {
    schemaError('`robotfile` deve essere una stringa.', 'robotfile');
  }
  if (doc.robotfile !== ROBOTFILE_SCHEMA_VERSION) {
    schemaError(
      `Versione schema RobotFile non supportata "${doc.robotfile}"; attesa "${ROBOTFILE_SCHEMA_VERSION}".`,
      'robotfile',
    );
  }
  checkAllowedKeys(doc, TOP_LEVEL_KEYS, 'documento');
  requireKeys(doc, REQUIRED_TOP_LEVEL_KEYS, '');

  const name = checkString(doc.name, 'name');
  if (!SLUG_RE.test(name)) {
    schemaError(`\`name\` deve corrispondere a ${SLUG_RE.source}.`, 'name');
  }
  let description: string | undefined;
  if (Object.prototype.hasOwnProperty.call(doc, 'description')) {
    description = checkString(doc.description, 'description', { maxLen: 512 });
  }
  const hardware = doc.hardware;
  if (typeof hardware !== 'string' || !HARDWARE_CODE_RE.test(hardware)) {
    schemaError(
      '`hardware` deve essere un codice hardware (2–64 lettere, cifre, underscore o trattini).',
      'hardware',
    );
  }
  const firmwareVersion = doc.firmware_version;
  if (typeof firmwareVersion !== 'string' || !SEMVER_RE.test(firmwareVersion)) {
    schemaError(
      '`firmware_version` deve essere una versione SemVer MAJOR.MINOR.PATCH.',
      'firmware_version',
    );
  }
  const heartbeat = checkIntRange(doc.heartbeat_interval_s, 'heartbeat_interval_s', 5, 600);
  const channels = validateChannels(doc.channels);
  const commands = validateCommands(doc.commands);

  const normalized: YamlMap = {
    robotfile: ROBOTFILE_SCHEMA_VERSION,
    name,
    hardware,
    firmware_version: firmwareVersion,
    heartbeat_interval_s: heartbeat,
    channels,
    commands,
  };
  if (description !== undefined) {
    normalized.description = description;
  }
  return normalized;
}

function locatePath(text: string, path: string): { line: number; column: number } {
  const segment = path.split('.').pop()?.replace(/\[\d+\]$/, '') ?? '';
  if (!segment) {
    return { line: 1, column: 1 };
  }
  const escaped = segment.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pattern = new RegExp(`^(\\s*(?:-\\s+)?)${escaped}\\s*:`);
  const lines = normalizeLineEndings(text).split('\n');
  for (let index = 0; index < lines.length; index += 1) {
    const match = lines[index].match(pattern);
    if (match) {
      return { line: index + 1, column: match[1].length + 1 };
    }
  }
  return { line: 1, column: 1 };
}

export function validateRobotfileYaml(text: string): RobotfileValidationResult {
  try {
    const parsed = parseYamlDocument(text);
    const document = validateDocument(parsed);
    return { valid: true, document };
  } catch (err) {
    if (err instanceof YamlSyntaxError) {
      return {
        valid: false,
        line: err.line,
        column: err.column,
        message: err.message,
      };
    }
    if (err instanceof SchemaError) {
      const location = locatePath(text, err.path);
      return {
        valid: false,
        line: location.line,
        column: location.column,
        message: err.message,
      };
    }
    const message = err instanceof Error ? err.message : 'Errore YAML sconosciuto.';
    return { valid: false, line: 1, column: 1, message };
  }
}

export function normalizeRobotfileYamlText(text: string): string {
  const lines = normalizeLineEndings(text).split('\n');
  const output: string[] = [];
  for (const raw of lines) {
    const line = raw.replace(/\t/g, '  ').replace(/[ \t]+$/g, '');
    if (!line.trim()) {
      if (output.length > 0 && output[output.length - 1] !== '') {
        output.push('');
      }
      continue;
    }
    const indent = line.match(/^ */)?.[0].length ?? 0;
    const rounded = Math.round(indent / 2) * 2;
    let content = line.trim();
    content = content.replace(/^([A-Za-z0-9_.-]+)\s*:\s*(?=\S)/, '$1: ');
    content = content.replace(
      /^(-\s+)([A-Za-z0-9_.-]+)\s*:\s*(?=\S)/,
      '$1$2: ',
    );
    output.push(`${' '.repeat(rounded)}${content}`);
  }
  while (output.length > 0 && output[0] === '') {
    output.shift();
  }
  while (output.length > 0 && output[output.length - 1] === '') {
    output.pop();
  }
  return `${output.join('\n')}\n`;
}

function needsQuotes(value: string): boolean {
  if (value === '') {
    return true;
  }
  if (/^(?:~|null|Null|NULL|true|True|TRUE|false|False|FALSE)$/.test(value)) {
    return true;
  }
  if (/^[-+]?(?:0|[1-9][0-9]*)$/.test(value)) {
    return true;
  }
  if (
    /^(?:[-+]?(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?|[-+]?[0-9]+[eE][-+]?[0-9]+)$/.test(
      value,
    )
  ) {
    return true;
  }
  if (
    /^[\s\-?:,{}&*!|>'"%@`#]/.test(value) ||
    value.startsWith('[') ||
    /\s$/.test(value)
  ) {
    return true;
  }
  if (/[:\n\r\t#]/.test(value)) {
    return true;
  }
  if (hasAnyControlCharacter(value)) {
    return true;
  }
  return false;
}

function quoteYamlString(value: string): string {
  if (!needsQuotes(value)) {
    return value;
  }
  const escaped = escapeRemainingControls(
    value
      .replace(/\\/g, '\\\\')
      .replace(/"/g, '\\"')
      .replace(/\n/g, '\\n')
      .replace(/\r/g, '\\r')
      .replace(/\t/g, '\\t'),
  );
  return `"${escaped}"`;
}

function renderScalar(value: unknown): string {
  if (value === null || value === undefined) {
    return 'null';
  }
  if (typeof value === 'string') {
    return quoteYamlString(value);
  }
  if (typeof value === 'boolean') {
    return value ? 'true' : 'false';
  }
  if (isFloat(value)) {
    return value.raw;
  }
  if (typeof value === 'number') {
    return Number.isFinite(value) ? String(value) : 'null';
  }
  return quoteYamlString(String(value));
}

function orderedKeys(mapping: YamlMap, preferred: string[]): string[] {
  const keys = Object.keys(mapping);
  const ordered = preferred.filter((key) => keys.includes(key));
  const rest = keys.filter((key) => !preferred.includes(key)).sort();
  return [...ordered, ...rest];
}

const TOP_LEVEL_ORDER = [
  'robotfile',
  'name',
  'description',
  'hardware',
  'firmware_version',
  'heartbeat_interval_s',
  'channels',
  'commands',
];
const CHANNEL_ORDER = ['name', 'direction', 'qos', 'fields'];
const COMMAND_ORDER = ['name', 'description', 'timeout_s', 'params'];
const FIELD_ORDER = [
  'key',
  'type',
  'required',
  'unit',
  'min',
  'max',
  'min_length',
  'max_length',
  'values',
];
const PARAM_ORDER = [
  'name',
  'type',
  'required',
  'min',
  'max',
  'min_length',
  'max_length',
  'values',
];

function keyOrderFor(path: string): string[] {
  if (path === '$') {
    return TOP_LEVEL_ORDER;
  }
  if (/^\$\.channels\[\d+\]$/.test(path)) {
    return CHANNEL_ORDER;
  }
  if (/^\$\.channels\[\d+\]\.fields\[\d+\]$/.test(path)) {
    return FIELD_ORDER;
  }
  if (/^\$\.commands\[\d+\]$/.test(path)) {
    return COMMAND_ORDER;
  }
  return PARAM_ORDER;
}

function renderMappingLines(mapping: YamlMap, indent: number, path: string): string[] {
  const space = ' '.repeat(indent);
  const lines: string[] = [];
  for (const key of orderedKeys(mapping, keyOrderFor(path))) {
    const value = mapping[key];
    const childPath = `${path}.${key}`;
    if (Array.isArray(value)) {
      if (value.length === 0) {
        lines.push(`${space}${key}: []`);
      } else {
        lines.push(`${space}${key}:`);
        lines.push(...renderSequenceLines(value, indent + 2, childPath));
      }
    } else if (isMapping(value)) {
      if (Object.keys(value).length === 0) {
        lines.push(`${space}${key}: {}`);
      } else {
        lines.push(`${space}${key}:`);
        lines.push(...renderMappingLines(value, indent + 2, childPath));
      }
    } else {
      lines.push(`${space}${key}: ${renderScalar(value)}`);
    }
  }
  return lines;
}

function renderSequenceLines(values: unknown[], indent: number, path: string): string[] {
  const space = ' '.repeat(indent);
  const lines: string[] = [];
  values.forEach((item, index) => {
    const itemPath = `${path}[${index}]`;
    if (isMapping(item)) {
      const keys = orderedKeys(item, keyOrderFor(itemPath));
      if (keys.length === 0) {
        lines.push(`${space}- {}`);
        return;
      }
      const childLines = renderMappingLines(item, indent + 2, itemPath);
      lines.push(`${space}- ${childLines[0].slice(indent + 2)}`);
      for (const line of childLines.slice(1)) {
        lines.push(line);
      }
      return;
    }
    if (Array.isArray(item)) {
      if (item.length === 0) {
        lines.push(`${space}- []`);
      } else {
        lines.push(`${space}-`);
        lines.push(...renderSequenceLines(item, indent + 2, itemPath));
      }
      return;
    }
    lines.push(`${space}- ${renderScalar(item)}`);
  });
  return lines;
}

export function serializeRobotfileDocument(document: YamlMap): string {
  return `${renderMappingLines(document, 0, '$').join('\n')}\n`;
}

export function prettyFormatRobotfileYaml(text: string): string {
  const validation = validateRobotfileYaml(text);
  if (validation.valid) {
    return serializeRobotfileDocument(validation.document);
  }
  return normalizeRobotfileYamlText(text);
}

export function formatRobotfileYamlText(text: string): string {
  return normalizeRobotfileYamlText(text);
}

export function escapeCString(text: string): string {
  return text
    .replace(/\\/g, '\\\\')
    .replace(/"/g, '\\"')
    .replace(/\n/g, '\\n')
    .replace(/\r/g, '\\r')
    .replace(/\t/g, '\\t');
}

export function buildRobotfileHeader(yaml: string): string {
  const content = yaml.endsWith('\n') ? yaml : `${yaml}\n`;
  const literal = escapeCString(content);
  return `#ifndef ROBOTFILE_H\n#define ROBOTFILE_H\n\nstatic const char ROBOTFILE_YAML[] = "${literal}";\n\n#endif\n`;
}

function decodeCStringLiteral(literal: string): string {
  let result = '';
  let index = 1;
  while (index < literal.length - 1) {
    const ch = literal[index];
    if (ch !== '\\') {
      result += ch;
      index += 1;
      continue;
    }
    index += 1;
    if (index >= literal.length - 1) {
      throw new Error('Sequenza di escape C non completa.');
    }
    const escaped = literal[index];
    const simple: Record<string, string> = {
      '\\': '\\',
      '"': '"',
      "'": "'",
      '?': '?',
      a: '\x07',
      b: '\b',
      f: '\f',
      n: '\n',
      r: '\r',
      t: '\t',
      v: '\v',
    };
    if (escaped in simple) {
      result += simple[escaped];
      index += 1;
      continue;
    }
    if (escaped === 'x') {
      const match = literal.slice(index + 1).match(/^[0-9a-fA-F]{1,2}/);
      if (!match) {
        throw new Error('Sequenza hex C non valida.');
      }
      result += String.fromCharCode(Number.parseInt(match[0], 16));
      index += 1 + match[0].length;
      continue;
    }
    if (/[0-7]/.test(escaped)) {
      const match = literal.slice(index).match(/^[0-7]{1,3}/);
      const octal = match ? match[0] : escaped;
      result += String.fromCharCode(Number.parseInt(octal, 8));
      index += octal.length;
      continue;
    }
    result += escaped;
    index += 1;
  }
  return result;
}

export function extractRobotfileYaml(header: string): string | null {
  const re =
    /static\s+const\s+char\s+ROBOTFILE_YAML\s*\[\s*\]\s*=\s*((?:"(?:[^"\\]|\\.)*"\s*)+);/s;
  const match = header.match(re);
  if (!match) {
    return null;
  }
  const literals = match[1].match(/"(?:[^"\\]|\\.)*"/gs) ?? [];
  return literals.map(decodeCStringLiteral).join('');
}

export function robotfileYamlFromHeader(header: string): {
  yaml: string;
  error: RobotfileYamlError | null;
} {
  const extracted = extractRobotfileYaml(header);
  if (extracted === null) {
    return {
      yaml: '',
      error: {
        line: 1,
        column: 1,
        message:
          'RobotFile statico mancante in robotfile.h: atteso `static const char ROBOTFILE_YAML[] = "..."`.',
      },
    };
  }
  const validation = validateRobotfileYaml(extracted);
  if (validation.valid) {
    return {
      yaml: serializeRobotfileDocument(validation.document),
      error: null,
    };
  }
  return {
    yaml: normalizeRobotfileYamlText(extracted),
    error: {
      line: validation.line,
      column: validation.column,
      message: validation.message,
    },
  };
}

export function robotfileErrorText(error: RobotfileYamlError): string {
  const message = error.message.endsWith('.') ? error.message : `${error.message}.`;
  return `YAML non valido · riga ${error.line}, colonna ${error.column}: ${message} robotfile.h resta all’ultima versione valida.`;
}
