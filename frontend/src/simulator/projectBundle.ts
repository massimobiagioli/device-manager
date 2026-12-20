import {
  normalizeCircuitState,
  syncBoardComponent,
  validateProjectShape,
} from './circuit';
import {
  FILE_DESCRIPTIONS,
  PROJECT_FILE_NAMES,
  composeFirmwareSource,
  normalizeProjectFiles,
  type ProjectFileName,
  type SimulatorFiles,
} from './files';
import {
  buildRobotfileHeader,
  normalizeRobotfileYamlText,
  robotfileYamlFromHeader,
  validateRobotfileYaml,
} from './robotfileYaml';
import type { SimulatorProject } from './types';

export const PROJECT_BUNDLE_FORMAT = 'device-manager-simulator-project';
export const PROJECT_BUNDLE_VERSION = 1;
export const PROJECT_BUNDLE_MANIFEST = 'project.json';
export const PROJECT_BUNDLE_ROBOTFILE_YAML = 'robotfile.yaml';
export const MAX_PROJECT_BUNDLE_BYTES = 2 * 1024 * 1024;
const MAX_BUNDLE_ENTRY_BYTES = 1024 * 1024;
const MAX_BUNDLE_TOTAL_BYTES = 4 * 1024 * 1024;
const MAX_BUNDLE_ENTRIES = 200;

interface BundleProjectMeta {
  name: string;
  hardware: string;
  firmwareVersion: string;
  language: 'c';
  virtualDeviceId: string | null;
  components: unknown[];
  wires: unknown[];
}

interface BundleManifest {
  format: typeof PROJECT_BUNDLE_FORMAT;
  version: typeof PROJECT_BUNDLE_VERSION;
  generator: string;
  project: BundleProjectMeta;
  files: Record<string, string>;
}

/**
 * Where each simulator file lives inside the exported package. Mirrors
 * PROJECT_FILE_PATHS in app/firmware_package.py (the package is built server-side,
 * so the firmware boilerplate download and the simulator export are identical).
 */
export const PROJECT_PACKAGE_LAYOUT: Record<ProjectFileName, string> = {
  'main.c': 'src/main.c',
  'robotfile.h': 'src/robotfile.h',
  'broker_config.h': 'include/broker_config.h',
  'bsp.h': 'include/bsp.h',
  'README.md': 'README.md',
};

export interface ProjectPackageRequest {
  filename: string;
  files: SimulatorFiles;
  payload: {
    name: string;
    hardware: string;
    firmware_version: string;
    language: 'c';
    virtual_device_id: string | null;
    components: unknown[];
    wires: unknown[];
    files: Record<string, string>;
    robotfile_yaml: string;
  };
}

export interface ZipEntry {
  name: string;
  data: Uint8Array;
}

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let index = 0; index < 256; index += 1) {
    let value = index;
    for (let bit = 0; bit < 8; bit += 1) {
      value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1;
    }
    table[index] = value >>> 0;
  }
  return table;
})();

function crc32(data: Uint8Array): number {
  let crc = 0xffffffff;
  for (let index = 0; index < data.length; index += 1) {
    crc = CRC_TABLE[(crc ^ data[index]) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function writeU16(target: Uint8Array, offset: number, value: number): void {
  target[offset] = value & 0xff;
  target[offset + 1] = (value >>> 8) & 0xff;
}

function writeU32(target: Uint8Array, offset: number, value: number): void {
  target[offset] = value & 0xff;
  target[offset + 1] = (value >>> 8) & 0xff;
  target[offset + 2] = (value >>> 16) & 0xff;
  target[offset + 3] = (value >>> 24) & 0xff;
}

function readU16(view: DataView, offset: number): number {
  return view.getUint16(offset, true);
}

function readU32(view: DataView, offset: number): number {
  return view.getUint32(offset, true);
}

function concatBytes(parts: Uint8Array[]): Uint8Array {
  const total = parts.reduce((sum, part) => sum + part.length, 0);
  const output = new Uint8Array(total);
  let offset = 0;
  for (const part of parts) {
    output.set(part, offset);
    offset += part.length;
  }
  return output;
}

export function buildStoredZip(entries: ZipEntry[]): Uint8Array {
  const encoder = new TextEncoder();
  const localParts: Uint8Array[] = [];
  const centralParts: Uint8Array[] = [];
  let localOffset = 0;
  const fixedTime = 0;
  const fixedDate = 0x0021; // 1980-01-01, valid minimum DOS date.
  for (const entry of entries) {
    const nameBytes = encoder.encode(entry.name);
    const crc = crc32(entry.data);
    const size = entry.data.length;
    const local = new Uint8Array(30 + nameBytes.length);
    writeU32(local, 0, 0x04034b50);
    writeU16(local, 4, 20);
    writeU16(local, 6, 0x0800);
    writeU16(local, 8, 0);
    writeU16(local, 10, fixedTime);
    writeU16(local, 12, fixedDate);
    writeU32(local, 14, crc);
    writeU32(local, 18, size);
    writeU32(local, 22, size);
    writeU16(local, 26, nameBytes.length);
    writeU16(local, 28, 0);
    local.set(nameBytes, 30);
    localParts.push(local, entry.data);

    const central = new Uint8Array(46 + nameBytes.length);
    writeU32(central, 0, 0x02014b50);
    writeU16(central, 4, 20);
    writeU16(central, 6, 20);
    writeU16(central, 8, 0x0800);
    writeU16(central, 10, 0);
    writeU16(central, 12, fixedTime);
    writeU16(central, 14, fixedDate);
    writeU32(central, 16, crc);
    writeU32(central, 20, size);
    writeU32(central, 24, size);
    writeU16(central, 28, nameBytes.length);
    writeU16(central, 30, 0);
    writeU16(central, 32, 0);
    writeU16(central, 34, 0);
    writeU16(central, 36, 0);
    writeU32(central, 38, 0);
    writeU32(central, 42, localOffset);
    central.set(nameBytes, 46);
    centralParts.push(central);

    localOffset += local.length + size;
  }
  const centralDirectory = concatBytes(centralParts);
  const eocd = new Uint8Array(22);
  writeU32(eocd, 0, 0x06054b50);
  writeU16(eocd, 4, 0);
  writeU16(eocd, 6, 0);
  writeU16(eocd, 8, entries.length);
  writeU16(eocd, 10, entries.length);
  writeU32(eocd, 12, centralDirectory.length);
  writeU32(eocd, 16, localOffset);
  writeU16(eocd, 20, 0);
  return concatBytes([...localParts, centralDirectory, eocd]);
}

async function inflateRaw(data: Uint8Array): Promise<Uint8Array> {
  const Decompression = (globalThis as { DecompressionStream?: unknown }).DecompressionStream;
  if (typeof Decompression !== 'function') {
    throw new Error(
      'Archivio ZIP compresso non supportato dal browser: usa un progetto .json o uno ZIP senza compressione.',
    );
  }
  try {
    const stream = new (Decompression as new (format: string) => DecompressionStream)(
      'deflate-raw',
    );
    const writer = stream.writable.getWriter();
    const writePromise = (async () => {
      await writer.write(data as unknown as BufferSource);
      await writer.close();
    })();
    const reader = stream.readable.getReader();
    const chunks: Uint8Array[] = [];
    for (;;) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      if (value) {
        chunks.push(value);
      }
    }
    await writePromise;
    return concatBytes(chunks);
  } catch {
    throw new Error('Impossibile decomprimere il progetto ZIP.');
  }
}

function normalizeZipName(raw: string): string {
  const slash = raw.replace(/\\/g, '/');
  if (
    slash.startsWith('/') ||
    /^[A-Za-z]:/.test(slash) ||
    slash.includes('\0') ||
    slash.split('/').includes('..')
  ) {
    throw new Error('Archivio progetto non valido: percorso interno non sicuro.');
  }
  return slash.replace(/^\.\//, '');
}

async function readZip(bytes: Uint8Array): Promise<Map<string, Uint8Array>> {
  if (bytes.length > MAX_PROJECT_BUNDLE_BYTES) {
    throw new Error('Il progetto supera il limite di 2 MB.');
  }
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let eocdOffset = -1;
  const start = Math.max(0, bytes.length - 65557);
  for (let offset = bytes.length - 22; offset >= start; offset -= 1) {
    if (readU32(view, offset) === 0x06054b50) {
      eocdOffset = offset;
      break;
    }
  }
  if (eocdOffset < 0) {
    throw new Error('Archivio ZIP non valido: fine archivio non trovata.');
  }
  const count = readU16(view, eocdOffset + 10);
  const directorySize = readU32(view, eocdOffset + 12);
  const directoryOffset = readU32(view, eocdOffset + 16);
  if (count > MAX_BUNDLE_ENTRIES) {
    throw new Error('Archivio progetto non valido: troppi file.');
  }
  if (directoryOffset + directorySize > bytes.length) {
    throw new Error('Archivio ZIP non valido: directory centrale troncata.');
  }
  const decoder = new TextDecoder('utf-8', { fatal: true });
  const entries = new Map<string, Uint8Array>();
  let totalUncompressed = 0;
  let offset = directoryOffset;
  for (let index = 0; index < count; index += 1) {
    if (offset + 46 > bytes.length || readU32(view, offset) !== 0x02014b50) {
      throw new Error('Archivio ZIP non valido: voce di directory non valida.');
    }
    const flags = readU16(view, offset + 8);
    const method = readU16(view, offset + 10);
    const expectedCrc = readU32(view, offset + 16);
    const compressedSize = readU32(view, offset + 20);
    const uncompressedSize = readU32(view, offset + 24);
    const nameLength = readU16(view, offset + 28);
    const extraLength = readU16(view, offset + 30);
    const commentLength = readU16(view, offset + 32);
    const localOffset = readU32(view, offset + 42);
    if (flags & 0x0001) {
      throw new Error('Archivio progetto cifrato non supportato.');
    }
    if (offset + 46 + nameLength + extraLength + commentLength > bytes.length) {
      throw new Error('Archivio ZIP non valido: nome file troncato.');
    }
    const name = normalizeZipName(
      decoder.decode(bytes.subarray(offset + 46, offset + 46 + nameLength)),
    );
    offset += 46 + nameLength + extraLength + commentLength;
    if (!name || name.endsWith('/')) {
      continue;
    }
    if (uncompressedSize > MAX_BUNDLE_ENTRY_BYTES || compressedSize > MAX_BUNDLE_ENTRY_BYTES) {
      throw new Error(`Il file ${name} supera il limite di 1 MB.`);
    }
    totalUncompressed += uncompressedSize;
    if (totalUncompressed > MAX_BUNDLE_TOTAL_BYTES) {
      throw new Error('Il progetto decompresso supera il limite di 4 MB.');
    }
    if (
      localOffset + 30 > bytes.length ||
      readU32(view, localOffset) !== 0x04034b50
    ) {
      throw new Error(`Archivio ZIP non valido: intestazione locale di ${name} mancante.`);
    }
    const localNameLength = readU16(view, localOffset + 26);
    const localExtraLength = readU16(view, localOffset + 28);
    const dataStart = localOffset + 30 + localNameLength + localExtraLength;
    if (dataStart + compressedSize > bytes.length) {
      throw new Error(`Archivio ZIP non valido: dati di ${name} troncati.`);
    }
    const compressed = bytes.subarray(dataStart, dataStart + compressedSize);
    let data: Uint8Array;
    if (method === 0) {
      data = compressed.slice();
    } else if (method === 8) {
      data = await inflateRaw(compressed);
    } else {
      throw new Error(`Compressione ZIP ${method} non supportata per ${name}.`);
    }
    if (data.length !== uncompressedSize) {
      throw new Error(`Archivio ZIP non valido: dimensione di ${name} non corretta.`);
    }
    if (crc32(data) !== expectedCrc) {
      throw new Error(`Archivio ZIP non valido: controllo CRC fallito per ${name}.`);
    }
    entries.set(name, data);
  }
  return entries;
}

function slugifyProjectName(name: string): string {
  return name
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48) || 'progetto-simulatore';
}

export function projectBundleFilename(name: string): string {
  return `progetto-${slugifyProjectName(name || 'progetto-simulatore')}.zip`;
}

export function buildProjectPackageRequest(project: SimulatorProject): ProjectPackageRequest {
  if (!validateProjectShape(project)) {
    throw new Error('Il progetto corrente non è valido e non può essere esportato.');
  }
  const files = normalizeProjectFiles(
    project.files,
    project.code,
    project.hardware,
    project.firmwareVersion,
  );
  const yamlState = robotfileYamlFromHeader(files['robotfile.h'] ?? '');
  if (yamlState.error) {
    throw new Error(
      `RobotFile non valido (riga ${yamlState.error.line}, colonna ${yamlState.error.column}): ${yamlState.error.message}`,
    );
  }
  const name = project.name || 'Progetto simulatore';
  return {
    filename: projectBundleFilename(name),
    files,
    payload: {
      name,
      hardware: project.hardware,
      firmware_version: project.firmwareVersion,
      language: 'c',
      virtual_device_id: project.virtualDeviceId ?? null,
      components: project.components,
      wires: project.wires,
      files: Object.fromEntries(PROJECT_FILE_NAMES.map((file) => [file, files[file] ?? ''])),
      robotfile_yaml: yamlState.yaml.endsWith('\n') ? yamlState.yaml : `${yamlState.yaml}\n`,
    },
  };
}

function describeFile(name: string): ProjectFileName | null {
  return (PROJECT_FILE_NAMES as readonly string[]).includes(name)
    ? (name as ProjectFileName)
    : null;
}

function parseManifest(value: unknown): BundleManifest {
  if (!value || typeof value !== 'object') {
    throw new Error('project.json non valido: atteso un oggetto JSON.');
  }
  const record = value as Record<string, unknown>;
  if (record.format !== PROJECT_BUNDLE_FORMAT) {
    throw new Error('project.json non valido: formato progetto non riconosciuto.');
  }
  if (record.version !== PROJECT_BUNDLE_VERSION) {
    throw new Error(
      `project.json non valido: versione ${String(record.version)} non supportata (attesa ${PROJECT_BUNDLE_VERSION}).`,
    );
  }
  const project = record.project;
  if (!project || typeof project !== 'object') {
    throw new Error('project.json non valido: manca la sezione project.');
  }
  const meta = project as Record<string, unknown>;
  if (meta.language !== 'c') {
    throw new Error('project.json non valido: è supportato solo il firmware C bare-metal.');
  }
  if (typeof meta.name !== 'string' || !meta.name.trim() || meta.name.length > 120) {
    throw new Error('project.json non valido: nome progetto assente o troppo lungo.');
  }
  if (typeof meta.hardware !== 'string' || !meta.hardware.trim()) {
    throw new Error('project.json non valido: hardware mancante.');
  }
  if (typeof meta.firmwareVersion !== 'string' || !meta.firmwareVersion.trim()) {
    throw new Error('project.json non valido: versione firmware mancante.');
  }
  if (!Array.isArray(meta.components) || !Array.isArray(meta.wires)) {
    throw new Error('project.json non valido: circuito mancante.');
  }
  if (
    meta.virtualDeviceId !== undefined &&
    meta.virtualDeviceId !== null &&
    typeof meta.virtualDeviceId !== 'string'
  ) {
    throw new Error('project.json non valido: dispositivo virtuale non valido.');
  }
  const filesRecord = record.files;
  if (!filesRecord || typeof filesRecord !== 'object' || Array.isArray(filesRecord)) {
    throw new Error('project.json non valido: manca la sezione files.');
  }
  const files: Record<string, string> = {};
  for (const key of Object.keys(filesRecord as Record<string, unknown>)) {
    const fileValue = (filesRecord as Record<string, unknown>)[key];
    if (describeFile(key) && typeof fileValue === 'string') {
      files[key] = fileValue;
    }
  }
  return {
    format: PROJECT_BUNDLE_FORMAT,
    version: PROJECT_BUNDLE_VERSION,
    generator:
      typeof record.generator === 'string' ? record.generator : 'Device Manager',
    project: {
      name: meta.name.trim(),
      hardware: meta.hardware.trim(),
      firmwareVersion: meta.firmwareVersion.trim(),
      language: 'c',
      virtualDeviceId:
        typeof meta.virtualDeviceId === 'string' && meta.virtualDeviceId.trim()
          ? meta.virtualDeviceId.trim()
          : null,
      components: meta.components,
      wires: meta.wires,
    },
    files,
  };
}

function decodeUtf8(bytes: Uint8Array, name: string): string {
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  } catch {
    throw new Error(`Il file ${name} non è testo UTF-8 valido.`);
  }
}

export async function importProjectBundle(
  source: ArrayBuffer | Uint8Array,
  currentProject: SimulatorProject,
): Promise<SimulatorProject> {
  const bytes = source instanceof Uint8Array ? source : new Uint8Array(source);
  if (bytes.length === 0) {
    throw new Error('Il file del progetto è vuoto.');
  }
  if (bytes.length > MAX_PROJECT_BUNDLE_BYTES) {
    throw new Error('Il progetto supera il limite di 2 MB.');
  }
  const isZip = bytes.length >= 4 && bytes[0] === 0x50 && bytes[1] === 0x4b;
  let manifest: BundleManifest | null = null;
  let zipEntries: Map<string, Uint8Array> | null = null;
  let rootPrefix = '';
  if (isZip) {
    zipEntries = await readZip(bytes);
    const manifestCandidates = [...zipEntries.keys()]
      .filter(
        (entry) =>
          !entry.startsWith('__MACOSX/') &&
          !entry.split('/').some((part) => part.startsWith('._')) &&
          (entry === PROJECT_BUNDLE_MANIFEST || entry.endsWith(`/${PROJECT_BUNDLE_MANIFEST}`)),
      )
      .sort((a, b) => a.split('/').length - b.split('/').length || a.localeCompare(b));
    if (manifestCandidates.length > 0) {
      const manifestPath = manifestCandidates[0];
      rootPrefix = manifestPath.includes('/')
        ? manifestPath.slice(0, manifestPath.lastIndexOf('/') + 1)
        : '';
      const parsed = JSON.parse(
        decodeUtf8(zipEntries.get(manifestPath) as Uint8Array, manifestPath),
      ) as unknown;
      manifest = parseManifest(parsed);
    }
  } else {
    let parsed: unknown;
    try {
      parsed = JSON.parse(decodeUtf8(bytes, 'progetto'));
    } catch (err) {
      if (err instanceof SyntaxError) {
        throw new Error('Il file non è un progetto ZIP o JSON valido.', { cause: err });
      }
      throw err;
    }
    if (
      parsed &&
      typeof parsed === 'object' &&
      (parsed as Record<string, unknown>).format === PROJECT_BUNDLE_FORMAT
    ) {
      manifest = parseManifest(parsed);
    } else if (parsed && typeof parsed === 'object' && validateProjectShape(parsed)) {
      const raw = parsed as SimulatorProject;
      manifest = {
        format: PROJECT_BUNDLE_FORMAT,
        version: PROJECT_BUNDLE_VERSION,
        generator: 'Device Manager',
        project: {
          name: raw.name,
          hardware: raw.hardware,
          firmwareVersion: raw.firmwareVersion,
          language: 'c',
          virtualDeviceId: raw.virtualDeviceId ?? null,
          components: raw.components,
          wires: raw.wires,
        },
        files:
          raw.files && typeof raw.files === 'object'
            ? Object.fromEntries(
                Object.entries(raw.files).filter(
                  ([key, value]) => describeFile(key) && typeof value === 'string',
                ),
              )
            : {},
      };
    } else {
      throw new Error('Il file JSON non contiene un progetto simulatore valido.');
    }
  }

  const rawBaseFiles: SimulatorFiles =
    manifest?.files && Object.keys(manifest.files).length > 0
      ? (manifest.files as SimulatorFiles)
      : (currentProject.files ?? {});
  const baseCode = manifest
    ? composeFirmwareSource(rawBaseFiles)
    : currentProject.code;
  const baseFiles = normalizeProjectFiles(
    rawBaseFiles,
    baseCode,
    manifest?.project.hardware ?? currentProject.hardware,
    manifest?.project.firmwareVersion ?? currentProject.firmwareVersion,
  );

  const readEntry = (fileName: string): Uint8Array | null => {
    if (!zipEntries) {
      return null;
    }
    const prefixed = `${rootPrefix}${fileName}`;
    return zipEntries.get(prefixed) ?? zipEntries.get(fileName) ?? null;
  };

  const files: Record<string, string> = { ...baseFiles };
  if (zipEntries) {
    for (const name of PROJECT_FILE_NAMES) {
      const entry = readEntry(PROJECT_PACKAGE_LAYOUT[name]) ?? readEntry(name);
      if (entry) {
        files[name] = decodeUtf8(entry, name);
      }
    }
    const yamlEntry = readEntry(PROJECT_BUNDLE_ROBOTFILE_YAML);
    if (yamlEntry) {
      const importedYaml = normalizeRobotfileYamlText(
        decodeUtf8(yamlEntry, PROJECT_BUNDLE_ROBOTFILE_YAML),
      );
      const originalYaml = normalizeRobotfileYamlText(
        robotfileYamlFromHeader(manifest?.files['robotfile.h'] ?? baseFiles['robotfile.h'] ?? '')
          .yaml,
      );
      if (importedYaml !== originalYaml) {
        const validation = validateRobotfileYaml(importedYaml);
        if (!validation.valid) {
          throw new Error(
            `RobotFile YAML non valido (riga ${validation.line}, colonna ${validation.column}): ${validation.message}`,
          );
        }
        files['robotfile.h'] = buildRobotfileHeader(importedYaml);
      }
    }
  }
  if (typeof files['main.c'] !== 'string' || !files['main.c'].trim()) {
    throw new Error('Il progetto importato non contiene main.c.');
  }
  if (typeof files['robotfile.h'] !== 'string' || !files['robotfile.h'].trim()) {
    throw new Error('Il progetto importato non contiene robotfile.h.');
  }
  const yamlHeaderState = robotfileYamlFromHeader(files['robotfile.h']);
  if (yamlHeaderState.error) {
    throw new Error(
      `robotfile.h non valido (riga ${yamlHeaderState.error.line}, colonna ${yamlHeaderState.error.column}): ${yamlHeaderState.error.message}`,
    );
  }
  const meta = manifest?.project ?? {
    name: currentProject.name || 'Progetto simulatore',
    hardware: currentProject.hardware,
    firmwareVersion: currentProject.firmwareVersion,
    language: 'c' as const,
    virtualDeviceId: null,
    components: currentProject.components,
    wires: currentProject.wires,
  };
  let composed = composeFirmwareSource(files as SimulatorFiles);
  const normalizedFiles = normalizeProjectFiles(
    files as SimulatorFiles,
    composed,
    meta.hardware,
    meta.firmwareVersion,
  );
  composed = composeFirmwareSource(normalizedFiles);
  const circuit = syncBoardComponent(
    normalizeCircuitState({
      components: meta.components as SimulatorProject['components'],
      wires: meta.wires as SimulatorProject['wires'],
    }),
    meta.hardware,
  );
  const imported: SimulatorProject = {
    name: meta.name,
    hardware: meta.hardware,
    firmwareVersion: meta.firmwareVersion,
    language: 'c',
    code: composed,
    files: normalizedFiles,
    virtualDeviceId: meta.virtualDeviceId,
    components: circuit.components,
    wires: circuit.wires,
  };
  if (!validateProjectShape(imported)) {
    throw new Error('Il progetto importato non è valido.');
  }
  return imported;
}

export const PROJECT_BUNDLE_FILE_DESCRIPTIONS = {
  ...FILE_DESCRIPTIONS,
  [PROJECT_BUNDLE_ROBOTFILE_YAML]:
    'RobotFile YAML modificabile in VS Code; alla reimportazione rigenera robotfile.h.',
  [PROJECT_BUNDLE_MANIFEST]:
    'Metadati del progetto, circuito e copia dei file per il round-trip.',
} as const;
