import { describe, expect, it } from 'vitest';
import {
  buildRobotfileHeader,
  extractRobotfileYaml,
  formatRobotfileYamlText,
  prettyFormatRobotfileYaml,
  robotfileErrorText,
  robotfileYamlFromHeader,
  validateRobotfileYaml,
} from './robotfileYaml';

const VALID_YAML = `robotfile: "1"
name: serra-intelligente
description: "Scheda ESP8266 simulata con firmware 1.0.0."
hardware: ESP8266
firmware_version: "1.0.0"
heartbeat_interval_s: 30
channels:
  - name: telemetry
    direction: uplink
    qos: 1
    fields:
      - key: temperature
        type: number
        unit: degC
        min: -40
        max: 85
        required: true
      - key: relay_on
        type: boolean
        required: true
commands:
  - name: set_relay
    description: "Accende o spegne il relè simulato."
    timeout_s: 10
    params:
      - name: on
        type: boolean
        required: true
  - name: read_sensor
    timeout_s: 5
    params: []
`;

const BACKEND_CANONICAL_YAML = `channels:
- direction: uplink
  fields:
  - key: temperature
    max: 85
    min: -40
    required: true
    type: number
    unit: degC
  - key: relay_on
    required: true
    type: boolean
  name: telemetry
  qos: 1
commands:
- description: Switch the simulated relay on or off.
  name: set_relay
  params:
  - name: on
    required: true
    type: boolean
  timeout_s: 10
- description: Request an immediate simulated sensor reading.
  name: read_sensor
  params: []
  timeout_s: 5
description: Simulated ESP8266 board on firmware 1.0.0 (circuit simulator virtual device).
firmware_version: 1.0.0
hardware: ESP8266
heartbeat_interval_s: 30
name: sim-esp8266
robotfile: '1'
`;

describe('validazione RobotFile YAML v1', () => {
  it('accetta un RobotFile completo e il formato canonico del backend', () => {
    const result = validateRobotfileYaml(VALID_YAML);
    expect(result.valid).toBe(true);
    if (result.valid) {
      expect(result.document.robotfile).toBe('1');
      expect(result.document.hardware).toBe('ESP8266');
      expect(result.document.heartbeat_interval_s).toBe(30);
    }
    expect(validateRobotfileYaml(BACKEND_CANONICAL_YAML).valid).toBe(true);
  });

  it('rifiuta tabulazioni e indentazione non multipla di 2 con riga e colonna', () => {
    const tabbed = VALID_YAML.replace('  - name: telemetry', '\t- name: telemetry');
    const tabResult = validateRobotfileYaml(tabbed);
    expect(tabResult.valid).toBe(false);
    if (!tabResult.valid) {
      expect(tabResult.line).toBe(8);
      expect(tabResult.column).toBe(1);
      expect(tabResult.message).toContain('tabulazioni');
    }
    const odd = `robotfile: "1"\nname: test\nhardware: ESP8266\nfirmware_version: "1.0.0"\nheartbeat_interval_s: 30\nchannels:\n   - name: telemetry\n`;
    const oddResult = validateRobotfileYaml(odd);
    expect(oddResult.valid).toBe(false);
    if (!oddResult.valid) {
      expect(oddResult.line).toBe(7);
      expect(oddResult.column).toBe(4);
      expect(oddResult.message).toContain('multipli di 2 spazi');
    }
  });

  it('rifiuta JSON, campi mancanti, campi sconosciuti, duplicati e tipi errati', () => {
    expect(validateRobotfileYaml('{"robotfile":"1"}').valid).toBe(false);
    const missing = VALID_YAML.replace('hardware: ESP8266\n', '');
    const missingResult = validateRobotfileYaml(missing);
    expect(missingResult.valid).toBe(false);
    if (!missingResult.valid) {
      expect(missingResult.message).toContain('hardware');
    }
    const unknown = `${VALID_YAML}unknown_key: true\n`;
    expect(validateRobotfileYaml(unknown).valid).toBe(false);
    const duplicate = VALID_YAML.replace(
      'heartbeat_interval_s: 30',
      'heartbeat_interval_s: 30\nheartbeat_interval_s: 31',
    );
    const duplicateResult = validateRobotfileYaml(duplicate);
    expect(duplicateResult.valid).toBe(false);
    if (!duplicateResult.valid) {
      expect(duplicateResult.message).toContain('duplicata');
    }
    const wrongType = VALID_YAML.replace('heartbeat_interval_s: 30', 'heartbeat_interval_s: 3');
    expect(validateRobotfileYaml(wrongType).valid).toBe(false);
    const badEnum = VALID_YAML.replace('type: boolean', 'type: enum');
    expect(validateRobotfileYaml(badEnum).valid).toBe(false);
  });

  it('rifiuta file oltre 64 KiB e un valore robotfile non supportato', () => {
    const tooBig = `${VALID_YAML}${'#'.repeat(64 * 1024)}\n`;
    const result = validateRobotfileYaml(tooBig);
    expect(result.valid).toBe(false);
    if (!result.valid) {
      expect(result.message).toContain('64 KiB');
    }
    const wrongVersion = VALID_YAML.replace('robotfile: "1"', 'robotfile: "2"');
    const versionResult = validateRobotfileYaml(wrongVersion);
    expect(versionResult.valid).toBe(false);
    if (!versionResult.valid) {
      expect(versionResult.message).toContain('non supportata');
    }
  });

  it('formatta il messaggio di errore con riga, colonna e ultima versione valida', () => {
    expect(
      robotfileErrorText({ line: 5, column: 4, message: 'Indentazione non valida' }),
    ).toBe(
      'YAML non valido · riga 5, colonna 4: Indentazione non valida. robotfile.h resta all’ultima versione valida.',
    );
  });
});

describe('formattazione, escape e letterale C', () => {
  it('normalizza tab, spazi finali, CRLF, indentazione e newline finale', () => {
    const messy =
      'robotfile:\t"1"   \r\n  name:   serra   \r\n  channels:   \r\n   - name: telemetry\r\n';
    const formatted = formatRobotfileYamlText(messy);
    expect(formatted).toBe(
      'robotfile: "1"\n  name: serra\n  channels:\n    - name: telemetry\n',
    );
  });

  it('mostra il YAML estratto formattato con ordine leggibile', () => {
    const pretty = prettyFormatRobotfileYaml(BACKEND_CANONICAL_YAML);
    expect(pretty.startsWith('robotfile: "1"\nname: sim-esp8266\n')).toBe(true);
    expect(pretty).toContain('channels:\n  - name: telemetry\n    direction: uplink');
    expect(validateRobotfileYaml(pretty).valid).toBe(true);
  });

  it('rigenera il letterale C con escape di virgolette, newline e barra rovescia e lo estrae', () => {
    const yaml = VALID_YAML.replace(
      'description: "Scheda ESP8266 simulata con firmware 1.0.0."',
      'description: "Scheda \\"speciale\\" con barra \\\\ e newline\\ninterno"',
    );
    const validation = validateRobotfileYaml(yaml);
    expect(validation.valid).toBe(true);
    const header = buildRobotfileHeader(yaml);
    expect(header).toContain('static const char ROBOTFILE_YAML[] = "');
    expect(header).toContain('\\nname: serra-intelligente');
    expect(header).toContain('\\n  - name: telemetry');
    expect(extractRobotfileYaml(header)).toBe(yaml);
    const fromHeader = robotfileYamlFromHeader(header);
    expect(fromHeader.error).toBeNull();
    expect(fromHeader.yaml).toContain('Scheda \\"speciale\\" con barra \\\\ e newline\\ninterno');
  });

  it('segnala header non valido o dichiarazione mancante', () => {
    const missing = robotfileYamlFromHeader('#ifndef ROBOTFILE_H\n#endif\n');
    expect(missing.error?.message).toContain('RobotFile statico mancante');
    const invalidYaml = VALID_YAML.replace('hardware: ESP8266\n', '');
    const header = buildRobotfileHeader(invalidYaml);
    const result = robotfileYamlFromHeader(header);
    expect(result.error).not.toBeNull();
    expect(result.error?.message).toContain('hardware');
    expect(result.yaml).toContain('name: serra-intelligente');
  });
});
