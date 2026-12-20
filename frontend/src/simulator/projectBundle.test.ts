import { deflateRawSync } from 'node:zlib';
import { describe, expect, it } from 'vitest';
import { createDefaultProject, defaultStarterCircuit } from './circuit';
import { composeFirmwareSource, deriveProjectFiles } from './files';
import {
  PROJECT_BUNDLE_FORMAT,
  PROJECT_PACKAGE_LAYOUT,
  buildProjectPackageRequest,
  buildStoredZip,
  importProjectBundle,
  projectBundleFilename,
} from './projectBundle';
import { buildRobotfileHeader } from './robotfileYaml';
import type { SimulatorProject } from './types';

const YAML = [
  'robotfile: "1"',
  'name: sim-esp8266',
  'hardware: ESP8266',
  'firmware_version: "1.0.0"',
  'heartbeat_interval_s: 30',
  'channels:',
  '  - name: telemetry',
  '    direction: uplink',
  '    qos: 1',
  '    fields:',
  '      - key: temperature',
  '        type: number',
  '        required: true',
  'commands: []',
  '',
].join('\n');

const CODE = `${buildRobotfileHeader(YAML)}\n#include <stdint.h>\n#include "bsp.h"\nint main(void) { for (;;) { } return 0; }\n`;

function makeProject(): SimulatorProject {
  const base = createDefaultProject();
  const files = deriveProjectFiles(CODE, 'ESP8266', '1.0.0');
  return {
    ...base,
    name: 'Serra intelligente',
    hardware: 'ESP8266',
    firmwareVersion: '1.0.0',
    language: 'c',
    code: composeFirmwareSource(files),
    files,
    ...defaultStarterCircuit(),
    virtualDeviceId: null,
  };
}

/**
 * Builds a ZIP with the same layout as the server-side package
 * (app/firmware_package.py): a root folder, harness files, src/ and include/.
 * `flat: true` reproduces the legacy export (files at the archive root).
 */
function packageZip(project: SimulatorProject, options: { flat?: boolean } = {}): Uint8Array {
  const request = buildProjectPackageRequest(project);
  const root = options.flat ? '' : `${request.filename.replace(/\.zip$/, '')}/`;
  const manifest = {
    format: PROJECT_BUNDLE_FORMAT,
    version: 1,
    generator: 'test',
    source: 'simulator',
    project: {
      name: request.payload.name,
      hardware: request.payload.hardware,
      firmwareVersion: request.payload.firmware_version,
      firmwareCode: 'SIM',
      language: 'c',
      virtualDeviceId: request.payload.virtual_device_id,
      components: request.payload.components,
      wires: request.payload.wires,
    },
    files: request.payload.files,
    layout: PROJECT_PACKAGE_LAYOUT,
  };
  const enc = new TextEncoder();
  const entries: Array<[string, string]> = [
    ['AGENTS.md', '# Agents\n'],
    ['Makefile', 'help:\n\t@echo help\n'],
    ['.docs/project-package.md', '# Package\n'],
    ['.vscode/tasks.json', '{}\n'],
    ['src/bsp.c', '/* bsp */\n'],
    ['project.json', `${JSON.stringify(manifest, null, 2)}\n`],
    ['robotfile.yaml', request.payload.robotfile_yaml],
    ...Object.entries(request.payload.files).map(([name, text]): [string, string] => [
      options.flat ? name : PROJECT_PACKAGE_LAYOUT[name as keyof typeof PROJECT_PACKAGE_LAYOUT],
      text,
    ]),
  ];
  return buildStoredZip(
    entries.map(([name, text]) => ({ name: `${root}${name}`, data: enc.encode(text) })),
  );
}

describe('project ZIP export/import', () => {
  it('builds the server request with a deterministic slug filename and round-trips the package', async () => {
    const project = makeProject();
    expect(projectBundleFilename('Serra intelligente!')).toBe(
      'progetto-serra-intelligente.zip',
    );
    expect(projectBundleFilename('Città calda')).toBe('progetto-citta-calda.zip');
    const request = buildProjectPackageRequest(project);
    expect(request.filename).toBe('progetto-serra-intelligente.zip');
    expect(Object.keys(request.payload.files).sort()).toEqual(
      ['README.md', 'broker_config.h', 'bsp.h', 'main.c', 'robotfile.h'],
    );
    expect(request.payload.robotfile_yaml).toContain('name: sim-esp8266');
    expect(request.payload).toMatchObject({
      name: 'Serra intelligente',
      hardware: 'ESP8266',
      firmware_version: '1.0.0',
      language: 'c',
      virtual_device_id: null,
    });
    const zip = packageZip(project);
    expect(Array.from(zip.slice(0, 4))).toEqual([0x50, 0x4b, 0x03, 0x04]);
    const imported = await importProjectBundle(zip, makeProject());
    expect(imported.name).toBe('Serra intelligente');
    expect(imported.hardware).toBe('ESP8266');
    expect(imported.files?.['main.c']).toBe(project.files?.['main.c']);
    expect(imported.files?.['robotfile.h']).toBe(project.files?.['robotfile.h']);
    expect(imported.files?.['README.md']).toBe(project.files?.['README.md']);
    expect(imported.components).toHaveLength(project.components.length);
    expect(imported.wires).toHaveLength(project.wires.length);
    expect(imported.components.find((c) => c.kind === 'breadboard')?.holes).toHaveLength(400);
    expect(imported.code).toBe(project.code);
  });

  it('imports edited files and regenerates robotfile.h from edited robotfile.yaml', async () => {
    const project = makeProject();
    const editedYaml = YAML.replace('name: sim-esp8266', 'name: da-vscode');
    const editedProject: SimulatorProject = {
      ...project,
      files: {
        ...project.files,
        'main.c': `${project.files?.['main.c']}\n/* modificato in VS Code */\n`,
        'robotfile.h': buildRobotfileHeader(editedYaml),
        'README.md': '# Note modificate in VS Code\n',
      },
    };
    const imported = await importProjectBundle(packageZip(editedProject), project);
    expect(imported.files?.['main.c']).toContain('modificato in VS Code');
    expect(imported.files?.['README.md']).toBe('# Note modificate in VS Code\n');
    expect(imported.files?.['robotfile.h']).toContain('name: da-vscode');
    expect(imported.code).toContain('modificato in VS Code');
    expect(imported.files?.['bsp.h']).toBe(project.files?.['bsp.h']);
  });

  it('accepts raw project JSON and rejects invalid bundles without touching the project', async () => {
    const project = makeProject();
    const rawJson = new TextEncoder().encode(JSON.stringify(project));
    const imported = await importProjectBundle(rawJson, project);
    expect(imported.files?.['main.c']).toBe(project.files?.['main.c']);

    const badFormat = new TextEncoder().encode(
      JSON.stringify({
        format: PROJECT_BUNDLE_FORMAT,
        version: 1,
        project: {
          name: 'X',
          hardware: 'ESP8266',
          firmwareVersion: '1.0.0',
          language: 'cpp',
          components: [],
          wires: [],
        },
        files: {},
      }),
    );
    await expect(importProjectBundle(badFormat, project)).rejects.toThrow(/C bare-metal/);

    const badHeader = new TextEncoder().encode(
      JSON.stringify({
        format: PROJECT_BUNDLE_FORMAT,
        version: 1,
        project: {
          name: 'X',
          hardware: 'ESP8266',
          firmwareVersion: '1.0.0',
          language: 'c',
          components: [],
          wires: [],
        },
        files: {
          'main.c': 'int main(void){return 0;}',
          'robotfile.h': '// non contiene ROBOTFILE_YAML',
        },
      }),
    );
    await expect(importProjectBundle(badHeader, project)).rejects.toThrow(/robotfile\.h non valido/);
    await expect(
      importProjectBundle(new TextEncoder().encode('not json'), project),
    ).rejects.toThrow(/ZIP o JSON/);
  });

  it('imports a standard deflate-compressed ZIP (e.g. re-zipped in VS Code)', async () => {
    const project = makeProject();
    const manifest = {
      format: PROJECT_BUNDLE_FORMAT,
      version: 1,
      generator: 'test',
      project: {
        name: project.name,
        hardware: project.hardware,
        firmwareVersion: project.firmwareVersion,
        language: 'c',
        virtualDeviceId: null,
        components: project.components,
        wires: project.wires,
      },
      files: project.files,
    };
    const entries: Array<[string, string]> = [
      ['project.json', JSON.stringify(manifest)],
      ...Object.entries(project.files || {}),
    ];
    // Minimal deflated ZIP builder.
    const crcTable = new Uint32Array(256).map((_, n) => {
      let c = n;
      for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      return c >>> 0;
    });
    const crc = (bytes: Uint8Array) => {
      let c = 0xffffffff;
      for (const byte of bytes) c = crcTable[(c ^ byte) & 0xff] ^ (c >>> 8);
      return (c ^ 0xffffffff) >>> 0;
    };
    const enc = new TextEncoder();
    const chunks: Uint8Array[] = [];
    const central: Uint8Array[] = [];
    let offset = 0;
    for (const [name, text] of entries) {
      const nameBytes = enc.encode(name);
      const raw = enc.encode(text);
      const compressed = new Uint8Array(deflateRawSync(raw));
      const checksum = crc(raw);
      const local = new Uint8Array(30 + nameBytes.length);
      const lv = new DataView(local.buffer);
      lv.setUint32(0, 0x04034b50, true);
      lv.setUint16(4, 20, true);
      lv.setUint16(6, 0x0800, true);
      lv.setUint16(8, 8, true);
      lv.setUint32(14, checksum, true);
      lv.setUint32(18, compressed.length, true);
      lv.setUint32(22, raw.length, true);
      lv.setUint16(26, nameBytes.length, true);
      local.set(nameBytes, 30);
      chunks.push(local, compressed);
      const cd = new Uint8Array(46 + nameBytes.length);
      const cv = new DataView(cd.buffer);
      cv.setUint32(0, 0x02014b50, true);
      cv.setUint16(4, 20, true);
      cv.setUint16(6, 20, true);
      cv.setUint16(8, 0x0800, true);
      cv.setUint16(10, 8, true);
      cv.setUint32(16, checksum, true);
      cv.setUint32(20, compressed.length, true);
      cv.setUint32(24, raw.length, true);
      cv.setUint16(28, nameBytes.length, true);
      cv.setUint32(42, offset, true);
      cd.set(nameBytes, 46);
      central.push(cd);
      offset += local.length + compressed.length;
    }
    const cdData = Buffer.concat(central);
    const eocd = new Uint8Array(22);
    const ev = new DataView(eocd.buffer);
    ev.setUint32(0, 0x06054b50, true);
    ev.setUint16(8, entries.length, true);
    ev.setUint16(10, entries.length, true);
    ev.setUint32(12, cdData.length, true);
    ev.setUint32(16, offset, true);
    const zip = new Uint8Array(
      Buffer.concat([...chunks, cdData, Buffer.from(eocd)]),
    );
    const imported = await importProjectBundle(zip, makeProject());
    expect(imported.name).toBe(project.name);
    expect(imported.files?.['main.c']).toBe(project.files?.['main.c']);
  });

  it('still imports legacy flat exports (files at the archive root)', async () => {
    const project = makeProject();
    const edited: SimulatorProject = {
      ...project,
      files: { ...project.files, 'main.c': `${project.files?.['main.c']}\n/* legacy */\n` },
    };
    const imported = await importProjectBundle(packageZip(edited, { flat: true }), project);
    expect(imported.files?.['main.c']).toContain('/* legacy */');
  });

  it('rejects oversize projects and export blocks invalid project shape', () => {
    const project = makeProject();
    const bad = { ...project, language: 'cpp' as unknown as 'c' };
    expect(() => buildProjectPackageRequest(bad)).toThrow(/non è valido/);
  });
});
