import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SimulatorPage } from './SimulatorPage';
import {
  PROJECT_BUNDLE_FORMAT,
  PROJECT_PACKAGE_LAYOUT,
  buildProjectPackageRequest,
  buildStoredZip,
} from '../simulator/projectBundle';
import type { SimulatorProject } from '../simulator/types';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function robotfileHeaderForTest(
  hardware: string,
  firmwareVersion: string,
  name: string,
): string {
  const yaml = [
    'robotfile: "1"',
    `name: ${name}`,
    `hardware: ${hardware}`,
    `firmware_version: "${firmwareVersion}"`,
    'heartbeat_interval_s: 30',
    'channels:',
    '  - name: telemetry',
    '    direction: uplink',
    '    qos: 1',
    '    fields:',
    '      - key: temperature',
    '        type: number',
    '        required: true',
    'commands:',
    '  - name: set_relay',
    '    timeout_s: 10',
    '    params: []',
    '',
  ].join('\n');
  const literal = yaml
    .replace(/\\/g, '\\\\')
    .replace(/"/g, '\\"')
    .replace(/\n/g, '\\n');
  return `#include <stdint.h>\n#include <stdbool.h>\n#include "bsp.h"\nstatic const char ROBOTFILE_YAML[] = "${literal}";\nstatic const char TELEMETRY_CHANNEL[] = "telemetry";\nstatic const char COMMAND_SET_RELAY[] = "set_relay";\nint main(void) { for (;;) { } return 0; }\n`;
}

const C_CODE = robotfileHeaderForTest('ESP8266', '1.0.0', 'sim-esp8266');
const PICO_C_CODE = robotfileHeaderForTest('RPI_PICO', '1.0.0', 'sim-rpi-pico');

const TEMPLATES = {
  items: [
    {
      id: 'ESP8266:1.0.0',
      hardware: 'ESP8266',
      firmware_version: '1.0.0',
      firmware_code: 'ESP826',
      language: 'c',
      code: C_CODE,
      description: 'Template C bare-metal per ESP8266 1.0.0',
      robotfile_name: 'sim-esp8266',
      hardware_description: 'ESP8266 test board',
      firmware_description: 'firmware 1.0.0',
    },
    {
      id: 'RPI_PICO:1.0.0',
      hardware: 'RPI_PICO',
      firmware_version: '1.0.0',
      firmware_code: 'RPICO1',
      language: 'c',
      code: PICO_C_CODE,
      description: 'Template C bare-metal per RPI_PICO 1.0.0',
      robotfile_name: 'sim-rpi-pico',
      hardware_description: 'Pico board',
      firmware_description: 'firmware 1.0.0',
    },
  ],
  total: 2,
};

const COMPILE_OK = {
  success: true,
  language: 'c',
  diagnostics: [],
  artifact_id: 'simfw-esp8266-1.0.0-abcdef123456',
  checksum: 'a'.repeat(64),
  size_bytes: 42,
  compiler: 'device-manager-simc-1',
  simulated: true,
  compiled_at: '2026-12-18T11:00:00Z',
};

const COMPILE_ERROR = {
  ...COMPILE_OK,
  success: false,
  artifact_id: null,
  checksum: null,
  diagnostics: [{ line: 1, column: 14, severity: 'error', message: 'Parentesi `{` non chiusa' }],
};

const SIM_DEVICE_ID = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const DEVICE_ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';

function simDevice(overrides: Record<string, unknown> = {}) {
  return {
    id: SIM_DEVICE_ID,
    device_id: DEVICE_ID,
    name: 'Banco prova',
    hardware_uid: 'sim-abc123',
    hardware: 'ESP8266',
    firmware_version: '1.0.0',
    firmware_code: 'ESP826',
    is_virtual: true,
    language: 'c',
    code: C_CODE,
    circuit: { components: [], wires: [] },
    compiled_checksum: 'a'.repeat(64),
    compiled_size_bytes: 42,
    flashed_checksum: null,
    flashed_at: null,
    status: 'active',
    online: true,
    compatible: true,
    last_seen_at: '2026-12-18T11:00:00Z',
    created_at: '2026-12-18T11:00:00Z',
    updated_at: '2026-12-18T11:00:00Z',
    ...overrides,
  };
}

const DEVICE_DETAIL = {
  id: DEVICE_ID,
  hardware_uid: 'sim-abc123',
  name: 'Banco prova',
  hardware: 'ESP8266',
  firmware_version: '1.0.0',
  status: 'active',
  compatible: true,
  online: true,
  state: 'online',
  last_seen_at: '2026-12-18T11:00:00Z',
  last_heartbeat_at: '2026-12-18T11:00:00Z',
  enrolled_at: '2026-12-18T11:00:00Z',
  updated_at: '2026-12-18T11:00:00Z',
  active_descriptor_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
  descriptor_version: 1,
  active_descriptor: null,
  last_command: null,
};

interface MockOptions {
  compile?: 'ok' | 'error' | 'fail-second';
  commands?: Array<Record<string, unknown>>;
  createDevice?: boolean;
  assistantReady?: boolean;
  assistantResponse?: Record<string, unknown>;
  assistantFailure?: { status: number; code: string; detail: string };
  playbookFailure?: { status: number; code: string; detail: string };
  promoteFailure?: { status: number; code: string; detail: string };
}

function assistantProposal(project: Record<string, unknown>) {
  const hardware = String(project.hardware || 'ESP8266');
  const firmwareVersion = String(project.firmwareVersion || '1.0.0');
  const language = 'c';
  return {
    provider: 'deepseek',
    model: 'deepseek-flash',
    summary: 'Ho aggiunto un LED blu con resistenza da 330 Ω e aggiornato il firmware.',
    notes: ['La resistenza limita la corrente del LED.'],
    proposal: {
      name: 'Progetto assistito',
      hardware,
      firmware_version: firmwareVersion,
      language,
      code: robotfileHeaderForTest(hardware, firmwareVersion, 'sim-assistito').replace(
        'for (;;) { }',
        'for (;;) { bsp_gpio_write(RELAY_PIN, true); }',
      ),
      circuit: {
        components: [
          {
            id: 'board-1',
            kind: 'board',
            x: 70,
            y: 90,
            rotation: 0,
            label: hardware,
            hardware,
            properties: { boardColor: 'blue' },
          },
          {
            id: 'resistor-1',
            kind: 'resistor',
            x: 360,
            y: 120,
            rotation: 0,
            properties: { resistanceOhm: 330 },
          },
          {
            id: 'led-1',
            kind: 'led',
            x: 560,
            y: 100,
            rotation: 0,
            properties: { color: 'blue' },
          },
        ],
        wires: [
          {
            id: 'wire-1',
            from: { componentId: 'board-1', portId: '3V3' },
            to: { componentId: 'resistor-1', portId: 'p1' },
            color: '#dc2626',
          },
          {
            id: 'wire-2',
            from: { componentId: 'resistor-1', portId: 'p2' },
            to: { componentId: 'led-1', portId: 'a' },
            color: '#f59e0b',
          },
          {
            id: 'wire-3',
            from: { componentId: 'led-1', portId: 'k' },
            to: { componentId: 'board-1', portId: 'GND' },
            color: '#16a34a',
          },
        ],
      },
    },
    compile: {
      success: true,
      language,
      artifact_id: 'simfw-test-abcdef123456',
      checksum: 'f'.repeat(64),
      size_bytes: 64,
      compiler: 'device-manager-simc-1',
      simulated: true,
    },
  };
}

function playbookResponse(body: Record<string, unknown>) {
  return {
    playbook_id: '99999999-9999-4999-8999-999999999999',
    project_key: 'project-progetto-simulatore',
    revision: 1,
    content_hash: 'c'.repeat(64),
    robotfile_hash: 'd'.repeat(64),
    generated_at: '2026-12-18T13:20:00Z',
    project_name: body.name || 'Progetto simulatore',
    hardware: body.hardware || 'ESP8266',
    hardware_label: 'ESP8266',
    firmware_version: body.firmware_version || '1.0.0',
    language: 'c',
    difficulty: 'Facile',
    difficulty_level: 1,
    estimated_minutes: 25,
    estimated_time: 'Circa 25 minuti',
    age_text: '10+ anni',
    page_count: 13,
    kit: [
      {
        id: 'supporti',
        title: 'Scheda e basetta',
        items: [
          {
            id: 'board:ESP8266',
            group: 'supporti',
            widget: 'board',
            label: 'Scheda ESP8266',
            detail: 'Scheda di controllo ESP8266',
            quantity: 1,
            extra: false,
            icon: 'board',
          },
          {
            id: 'breadboard:Breadboard 30 × 10',
            group: 'supporti',
            widget: 'breadboard',
            label: 'Breadboard 30 × 10',
            detail: '400 punti (fori + binari)',
            quantity: 1,
            extra: false,
            icon: 'breadboard',
          },
        ],
      },
      {
        id: 'componenti',
        title: 'Componenti',
        items: [
          {
            id: 'led:red',
            group: 'componenti',
            widget: 'led',
            label: 'LED rosso',
            detail: '5 mm · gamba lunga = +, gamba corta = −',
            quantity: 1,
            extra: false,
            icon: 'led',
          },
        ],
      },
      {
        id: 'extra',
        title: 'Pezzi extra nel banco',
        items: [
          {
            id: 'pushbutton:NO',
            group: 'extra',
            widget: 'pushbutton',
            label: 'Pulsante a pressione',
            detail: 'Extra non collegato · 4 piedini',
            quantity: 1,
            extra: true,
            icon: 'pushbutton',
          },
        ],
      },
    ],
    kit_count: 4,
    extra_pieces: ['Pulsante a pressione'],
    warnings: ['Attenzione: Pulsante a pressione sono pezzi extra non collegati.'],
    steps: [],
    steps_count: 2,
    files: {
      manifest: 'manifest.json',
      html: 'playbook.html',
      pdf: 'playbook.pdf',
      kit: 'kit.json',
    },
    html_url: '/api/v1/simulator/playbook/99999999-9999-4999-8999-999999999999/view',
    pdf_url: '/api/v1/simulator/playbook/99999999-9999-4999-8999-999999999999/pdf',
    pdf_filename: 'playbook-progetto-simulatore-r1.pdf',
    pdf_available: true,
    html_checksum: 'e'.repeat(64),
    pdf_checksum: 'f'.repeat(64),
    size_bytes: 12345,
    created: true,
  };
}

function makeFetch(options: MockOptions = {}) {
  let compileCalls = 0;
  let simDevices = options.createDevice ? [simDevice()] : [];
  let commands = options.commands || [];
  const ingestCalls: Array<Record<string, unknown>> = [];
  const assistantRequests: FormData[] = [];
  const playbookRequests: Array<Record<string, unknown>> = [];
  const projectPackageRequests: Array<{ body: Record<string, unknown>; headers: Headers }> = [];
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method || 'GET';
    if (url.endsWith('/api/v1/simulator/templates')) {
      return Promise.resolve(jsonResponse(TEMPLATES));
    }
    if (url.endsWith('/api/v1/simulator/assistant/status')) {
      return Promise.resolve(
        jsonResponse(
          options.assistantReady === false
            ? {
                provider: 'deepseek',
                model: 'deepseek-flash',
                base_url: 'https://api.deepseek.com',
                ready: false,
                api_key_configured: false,
                error:
                  'Chiave API DeepSeek non configurata: imposta DEEPSEEK_API_KEY nel file .env del servizio e riavvia l’applicazione.',
              }
            : {
                provider: 'deepseek',
                model: 'deepseek-flash',
                base_url: 'https://api.deepseek.com',
                ready: true,
                api_key_configured: true,
                error: null,
              },
        ),
      );
    }
    if (url.endsWith('/api/v1/simulator/assistant/propose') && method === 'POST') {
      const form = init?.body as FormData;
      assistantRequests.push(form);
      if (options.assistantFailure) {
        return Promise.resolve(
          jsonResponse(
            {
              title: 'Assistente non disponibile',
              status: options.assistantFailure.status,
              detail: options.assistantFailure.detail,
              code: options.assistantFailure.code,
            },
            options.assistantFailure.status,
          ),
        );
      }
      const project = JSON.parse(String(form.get('project') || '{}')) as Record<
        string,
        unknown
      >;
      return Promise.resolve(
        jsonResponse(
          options.assistantResponse || assistantProposal(project),
          200,
        ),
      );
    }
    if (url.endsWith('/api/v1/simulator/devices') && method === 'GET') {
      return Promise.resolve(jsonResponse({ items: simDevices, total: simDevices.length }));
    }
    if (url.endsWith('/api/v1/simulator/playbook') && method === 'POST') {
      const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
      playbookRequests.push(body);
      if (options.playbookFailure) {
        return Promise.resolve(
          jsonResponse(
            {
              title: 'Progetto non compatibile',
              status: options.playbookFailure.status,
              detail: options.playbookFailure.detail,
              code: options.playbookFailure.code,
            },
            options.playbookFailure.status,
          ),
        );
      }
      return Promise.resolve(jsonResponse(playbookResponse(body), 201));
    }
    if (url.endsWith('/api/v1/simulator/devices') && method === 'GET') {
      return Promise.resolve(jsonResponse({ items: simDevices, total: simDevices.length }));
    }
    if (url.endsWith('/api/v1/simulator/devices') && method === 'POST') {
      const body = JSON.parse(String(init?.body)) as { name: string; hardware_uid?: string };
      if (options.promoteFailure) {
        return Promise.resolve(
          jsonResponse(
            {
              title: 'Creazione dispositivo virtuale non riuscita',
              status: options.promoteFailure.status,
              detail: options.promoteFailure.detail,
              code: options.promoteFailure.code,
            },
            options.promoteFailure.status,
          ),
        );
      }
      const created = simDevice({
        name: body.name,
        hardware_uid: body.hardware_uid || 'sim-abc123',
      });
      simDevices = [created, ...simDevices];
      return Promise.resolve(jsonResponse(created, 201));
    }
    if (url.endsWith('/api/v1/simulator/compile') && method === 'POST') {
      compileCalls += 1;
      if (options.compile === 'error') {
        return Promise.resolve(jsonResponse(COMPILE_ERROR));
      }
      if (options.compile === 'fail-second' && compileCalls === 2) {
        return Promise.resolve(jsonResponse(COMPILE_ERROR));
      }
      const body = JSON.parse(String(init?.body)) as { language: string };
      return Promise.resolve(
        jsonResponse({
          ...COMPILE_OK,
          language: body.language,
          artifact_id: `simfw-${body.language}-abcdef123456`,
        }),
      );
    }
    if (url.endsWith('/api/v1/simulator/devices') === false && url.includes('/api/v1/simulator/devices/') && url.endsWith('/ingest')) {
      const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
      ingestCalls.push(body);
      if (body.kind === 'command_ack' && body.status === 'accepted') {
        commands = commands.map((command) =>
          command.id === body.command_id ? { ...command, status: 'acked' } : command,
        );
      }
      if (body.kind === 'command_result') {
        commands = commands.map((command) =>
          command.id === body.command_id ? { ...command, status: 'succeeded' } : command,
        );
      }
      return Promise.resolve(
        jsonResponse({
          kind: body.kind,
          message_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
          status: 'accepted',
          outcome: 'ok',
          device_id: DEVICE_ID,
          command_id: body.command_id || null,
          command_status: body.kind === 'command_result' ? 'succeeded' : 'acked',
        }),
      );
    }
    if (url.includes('/api/v1/simulator/devices/') && url.endsWith('/flash') && method === 'POST') {
      const body = JSON.parse(String(init?.body)) as { code: string };
      const flashed = simDevice({
        code: body.code,
        flashed_checksum: 'f'.repeat(64),
        flashed_at: '2026-12-18T12:00:00Z',
      });
      simDevices = simDevices.map((device) => (device.id === flashed.id ? flashed : device));
      return Promise.resolve(
        jsonResponse({
          device: flashed,
          compile: {
            ...COMPILE_OK,
            checksum: 'f'.repeat(64),
            artifact_id: 'simfw-esp8266-1.0.0-ffffffffffff',
          },
        }),
      );
    }
    if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
      return Promise.resolve(jsonResponse(DEVICE_DETAIL));
    }
    if (url.includes(`/api/v1/devices/${DEVICE_ID}/commands`)) {
      return Promise.resolve(
        jsonResponse({ items: commands, total: commands.length, limit: 10, offset: 0 }),
      );
    }
    if (url.includes(`/api/v1/devices/${DEVICE_ID}/messages`)) {
      return Promise.resolve(
        jsonResponse({
          items: [
            {
              id: 1,
              message_id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
              device_id: DEVICE_ID,
              kind: 'heartbeat',
              channel: null,
              topic: null,
              payload: { uptime_s: 120, firmware_version: '1.0.0' },
              received_at: '2026-12-18T11:00:00Z',
              outcome: 'ok',
              error: null,
            },
          ],
          total: 1,
          limit: 6,
          offset: 0,
        }),
      );
    }
    if (url.endsWith('/api/v1/simulator/project-package') && method === 'POST') {
      const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
      projectPackageRequests.push({ body, headers: new Headers(init?.headers) });
      const slug = String(body.name || 'progetto')
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '');
      return Promise.resolve(
        new Response(new Uint8Array([0x50, 0x4b, 0x05, 0x06]), {
          status: 200,
          headers: {
            'Content-Type': 'application/zip',
            'Content-Disposition': `attachment; filename="progetto-${slug}.zip"`,
          },
        }),
      );
    }
    return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
  });
  vi.stubGlobal('fetch', fetchMock);
  return { fetchMock, ingestCalls, assistantRequests, playbookRequests, projectPackageRequests };
}

async function openVirtualActions(
  user: ReturnType<typeof userEvent.setup>,
  panel: HTMLElement,
) {
  await user.click(
    within(panel).getByRole('button', { name: 'Azioni dispositivo virtuale' }),
  );
  return screen.getByRole('menu');
}

function renderSimulator(initialEntries: string[] = ['/simulator']) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <SimulatorPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe('SimulatorPage workspace', () => {
  it('preloads the selected template, supports palette add, rotate, wiring and zoom', async () => {
    makeFetch();
    const user = userEvent.setup();
    const { container } = renderSimulator();
    expect(
      await screen.findByRole('heading', { name: 'Simulatore di circuiti' }),
    ).toBeInTheDocument();
    const codeEditor = screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement;
    expect(codeEditor.value).toContain('#include "robotfile.h"');
    expect(codeEditor.value).toContain('#include "broker_config.h"');
    expect(codeEditor.value).toContain('int main(void)');
    expect(screen.getByRole('tablist', { name: 'File del progetto firmware' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'main.c' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'robotfile.h' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'broker_config.h' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'bsp.h' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'README.md' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Aggiungi Breadboard' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Aggiungi Board ESP8266' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Aggiungi Resistenza' })).toBeInTheDocument();

    const initialLedCount = container.querySelectorAll('[data-component-kind="led"]').length;
    await user.click(screen.getByRole('button', { name: 'Aggiungi LED' }));
    expect(container.querySelectorAll('[data-component-kind="led"]').length).toBe(
      initialLedCount + 1,
    );

    const firstLed = container.querySelector('[data-component-id="led-1"]') as SVGGElement;
    fireEvent.click(firstLed);
    await user.click(screen.getByRole('button', { name: 'Ruota' }));
    expect(firstLed.getAttribute('transform')).toContain('rotate(90');

    const wireCountBefore = container.querySelectorAll('.sim-wire').length;
    const portA = container.querySelector(
      '[data-port-component="led-1"][data-port-id="a"]',
    ) as SVGGElement;
    const portB = container.querySelector(
      '[data-port-component="button-1"][data-port-id="p1"]',
    ) as SVGGElement;
    fireEvent.click(portA);
    fireEvent.click(portB);
    expect(container.querySelectorAll('.sim-wire').length).toBe(wireCountBefore + 1);

    const surface = container.querySelector('.sim-canvas-surface') as HTMLElement;
    const countBeforeDrop = container.querySelectorAll('[data-component-kind="resistor"]').length;
    const transfer = {
      getData: (type: string) =>
        type === 'application/x-device-manager-sim-component' ? 'resistor' : '',
      setData: vi.fn(),
      effectAllowed: 'copy',
      dropEffect: 'copy',
    };
    fireEvent.dragOver(surface, { dataTransfer: transfer });
    fireEvent.drop(surface, { dataTransfer: transfer, clientX: 400, clientY: 300 });
    expect(container.querySelectorAll('[data-component-kind="resistor"]').length).toBe(
      countBeforeDrop + 1,
    );

    await user.click(screen.getByRole('button', { name: 'Aumenta zoom' }));
    expect(screen.getByRole('status', { name: 'Livello zoom' })).toHaveTextContent('110%');
    await user.click(screen.getByRole('button', { name: 'Reimposta zoom' }));
    expect(screen.getByRole('status', { name: 'Livello zoom' })).toHaveTextContent('100%');
  });

  it('cleans a legacy C++ localStorage project automatically without backend fixture resets', async () => {
    window.localStorage.setItem(
      'device-manager.simulator.project.v1',
      JSON.stringify({
        name: 'Progetto legacy',
        hardware: 'ESP8266',
        firmwareVersion: '1.0.0',
        language: 'cpp',
        code: 'void setup() {}\nvoid loop() {}\n',
        components: [],
        wires: [],
        virtualDeviceId: null,
      }),
    );
    const { fetchMock } = makeFetch();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByText(/Il progetto usa un linguaggio/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Rigenera/ })).not.toBeInTheDocument();
    expect(
      screen.getByText(/rigenerato automaticamente dal template attivo ESP8266 1.0.0/),
    ).toBeInTheDocument();
    expect((screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement).value).toContain(
      'int main(void)',
    );
    expect((screen.getByLabelText('Nome progetto') as HTMLInputElement).value).toBe(
      'Progetto simulatore',
    );
    const compileButtons = screen.getAllByRole('button', { name: 'Compila' });
    expect(compileButtons.length).toBeGreaterThan(0);
    expect(
      compileButtons.every((button) => !button.hasAttribute('disabled')),
    ).toBe(true);
    expect(screen.getByRole('button', { name: 'Playbook' })).not.toBeDisabled();
    expect(screen.getByRole('button', { name: 'Flash' })).not.toBeDisabled();
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as Record<string, unknown>;
      expect(stored.language).toBe('c');
      expect(String(stored.code)).toContain('static const char ROBOTFILE_YAML[] = "');
      expect(String(stored.code)).toContain('int main(void)');
      expect(stored.hardware).toBe('ESP8266');
      expect(stored.name).toBe('Progetto simulatore');
    });
    const urls = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(
      urls.every(
        (url) =>
          url.endsWith('/api/v1/simulator/templates') ||
          url.endsWith('/api/v1/simulator/devices') ||
          url.endsWith('/api/v1/simulator/assistant/status'),
      ),
    ).toBe(true);
    expect(urls.some((url) => /fixture|reset|seed|admin/i.test(url))).toBe(false);
    expect(
      fetchMock.mock.calls.some((call) => {
        const method = call[1]?.method;
        return Boolean(method && method !== 'GET');
      }),
    ).toBe(false);
  });

  it('cleans a legacy MicroPython project automatically and keeps compile actions available', async () => {
    window.localStorage.setItem(
      'device-manager.simulator.project.v1',
      JSON.stringify({
        name: 'Progetto MicroPython legacy',
        hardware: 'ESP8266',
        firmwareVersion: '1.0.0',
        language: 'python',
        code: 'from machine import Pin\nROBOTFILE_YAML = """robotfile: \\"1\\""""\n',
        components: [],
        wires: [],
        virtualDeviceId: null,
      }),
    );
    makeFetch();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByText(/non supportato/)).not.toBeInTheDocument();
    expect(screen.getByText(/rigenerato automaticamente dal template attivo/)).toBeInTheDocument();
    expect((screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement).value).toContain(
      'int main(void)',
    );
    expect(
      screen
        .getAllByRole('button', { name: 'Compila' })
        .every((button) => !button.hasAttribute('disabled')),
    ).toBe(true);
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as Record<string, unknown>;
      expect(stored.language).toBe('c');
      expect(String(stored.code)).toContain('static const char ROBOTFILE_YAML[] = "');
      expect(String(stored.code)).toContain('int main(void)');
    });
  });

  it.each([
    ['malformed JSON', '{not-json'],
    [
      'an invalid project shape',
      JSON.stringify({
        name: 'Progetto rotto',
        hardware: 'ESP8266',
        firmwareVersion: '1.0.0',
        language: 'c',
        code: 42,
        components: [],
        wires: [],
      }),
    ],
  ])('cleans %s from localStorage and regenerates a clean project', async (_label, raw) => {
    window.localStorage.setItem('device-manager.simulator.project.v1', raw);
    makeFetch();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByText(/non era valido/)).toBeInTheDocument();
    expect(screen.getByText(/rigenerato automaticamente dal template attivo/)).toBeInTheDocument();
    expect((screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement).value).toContain(
      'int main(void)',
    );
    expect(screen.getByRole('button', { name: 'Playbook' })).not.toBeDisabled();
    expect(screen.getByRole('button', { name: 'Flash' })).not.toBeDisabled();
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as Record<string, unknown>;
      expect(stored.language).toBe('c');
      expect(String(stored.code)).toContain('static const char ROBOTFILE_YAML[] = "');
      expect(String(stored.code)).toContain('int main(void)');
      expect(stored.hardware).toBe('ESP8266');
    });
  });

  it('preserves a valid stored C project and does not overwrite it with a template', async () => {
    const customCode = robotfileHeaderForTest('RPI_PICO', '1.0.0', 'sim-rpi-pico').replace(
      'for (;;) { } return 0;',
      'return 0;',
    );
    window.localStorage.setItem(
      'device-manager.simulator.project.v1',
      JSON.stringify({
        name: 'Progetto personale',
        hardware: 'RPI_PICO',
        firmwareVersion: '1.0.0',
        language: 'c',
        code: customCode,
        components: [
          {
            id: 'board-1',
            kind: 'board',
            x: 30,
            y: 70,
            rotation: 0,
            label: 'RPI_PICO',
            hardware: 'RPI_PICO',
            properties: {},
          },
        ],
        wires: [],
        virtualDeviceId: null,
      }),
    );
    makeFetch();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    expect(screen.queryByText(/rigenerato automaticamente/)).not.toBeInTheDocument();
    expect((screen.getByLabelText('Nome progetto') as HTMLInputElement).value).toBe(
      'Progetto personale',
    );
    expect((screen.getByLabelText('Template firmware') as HTMLSelectElement).value).toBe(
      'RPI_PICO:1.0.0',
    );
    expect((screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement).value).toContain(
      '#include "robotfile.h"',
    );
    expect((screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement).value).toContain(
      'int main(void)',
    );
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as Record<string, unknown>;
      expect(stored.name).toBe('Progetto personale');
      expect(stored.language).toBe('c');
      expect(stored.code).toBe(customCode);
      expect(stored.hardware).toBe('RPI_PICO');
    });
  });

  it('compiles firmware, shows diagnostics and loads the other template', async () => {
    const { fetchMock } = makeFetch({ compile: 'fail-second' });
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const compileButtons = screen.getAllByRole('button', { name: 'Compila' });
    await user.click(compileButtons[compileButtons.length - 1]);
    expect(await screen.findByText(/Compilazione riuscita/)).toBeInTheDocument();
    expect(screen.getByText(/simfw-c-abcdef123456/)).toBeInTheDocument();
    expect(screen.getByText(/RobotFile statico/)).toBeInTheDocument();

    const editor = screen.getByLabelText('Contenuto file firmware');
    await user.clear(editor);
    await user.type(editor, '{{');
    const compileAgain = screen.getAllByRole('button', { name: 'Compila' });
    await user.click(compileAgain[compileAgain.length - 1]);
    expect(await screen.findByText(/Compilazione non riuscita/)).toBeInTheDocument();
    expect(screen.getByText(/Parentesi `\{` non chiusa/)).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText('Template firmware'), 'RPI_PICO:1.0.0');
    expect((screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement).value).toContain(
      'int main(void)',
    );
    expect(screen.getAllByText(/C bare-metal/).length).toBeGreaterThan(0);
    const compileC = screen.getAllByRole('button', { name: 'Compila' });
    await user.click(compileC[compileC.length - 1]);
    expect(await screen.findByText(/simfw-c-abcdef123456/)).toBeInTheDocument();
    const compileCalls = fetchMock.mock.calls.filter(
      (call) =>
        String(call[0]).endsWith('/api/v1/simulator/compile') &&
        String(call[1]?.body).includes('"language":"c"'),
    );
    expect(compileCalls.length).toBeGreaterThan(0);
    expect(JSON.parse(String(compileCalls[compileCalls.length - 1]?.[1]?.body))).toMatchObject({
      hardware: 'RPI_PICO',
      language: 'c',
      circuit: { components: expect.any(Array), wires: expect.any(Array) },
    });
  });
});

describe('SimulatorPage virtual device', () => {
  it('promotes the circuit, sends heartbeat and telemetry and answers incoming commands', async () => {
    const pendingCommand = {
      id: '12345678-1234-4234-8234-123456789012',
      device_id: DEVICE_ID,
      descriptor_id: null,
      name: 'set_relay',
      params: { on: true },
      status: 'pending',
      issued_by: 'operator',
      issued_at: '2026-12-18T11:00:00Z',
      sent_at: null,
      acked_at: null,
      completed_at: null,
      expires_at: '2026-12-18T11:00:10Z',
      result: null,
      error: null,
      attempts: 0,
      late_result: null,
      late_result_at: null,
    };
    const { fetchMock, ingestCalls } = makeFetch({ commands: [pendingCommand] });
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const devicePanel = screen.getByRole('heading', { name: 'Virtual device' }).closest('section') as HTMLElement;
    expect(
      within(devicePanel).queryByLabelText('Virtual device del progetto'),
    ).not.toBeInTheDocument();
    expect(within(devicePanel).getByLabelText('Hardware')).toHaveValue('ESP8266');
    expect(within(devicePanel).getByLabelText('Firmware')).toHaveValue('1.0.0');
    expect(within(devicePanel).getByLabelText('Codice firmware')).toHaveValue('ESP826');
    expect(within(devicePanel).getByLabelText('Tipo')).toHaveValue('Virtuale');
    const createName = within(devicePanel).getByLabelText('Nome dispositivo');
    await user.clear(createName);
    await user.type(createName, 'Banco prova virtuale');
    const createCode = within(devicePanel).getByLabelText('Codice dispositivo');
    await user.clear(createCode);
    await user.type(createCode, 'sim-abc123');
    await user.click(
      within(devicePanel).getByRole('button', { name: 'Crea dispositivo virtuale' }),
    );
    expect(await within(devicePanel).findByText('sim-abc123')).toBeInTheDocument();
    expect(
      within(devicePanel).getByText('Offline · premi RUN per interagire'),
    ).toBeInTheDocument();
    await openVirtualActions(user, devicePanel);
    expect(screen.getByRole('menuitem', { name: 'Invia heartbeat' })).toBeDisabled();
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('button', { name: /RUN:/ }));
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /STOP:/ })).toBeEnabled(),
    );
    expect(
      within(devicePanel).getByText('Online · simulazione in esecuzione'),
    ).toBeInTheDocument();
    const promoteCall = fetchMock.mock.calls.find(
      (call) =>
        String(call[0]).endsWith('/api/v1/simulator/devices') && call[1]?.method === 'POST',
    );
    expect(promoteCall).toBeDefined();
    expect(JSON.parse(String(promoteCall?.[1]?.body))).toMatchObject({
      name: 'Banco prova virtuale',
      hardware_uid: 'sim-abc123',
      hardware: 'ESP8266',
      firmware_version: '1.0.0',
      language: 'c',
    });

    await openVirtualActions(user, devicePanel);
    await user.click(screen.getByRole('menuitem', { name: 'Invia heartbeat' }));
    await user.click(within(devicePanel).getByRole('button', { name: 'Invia telemetria' }));
    await waitFor(() =>
      expect(
        ingestCalls.some(
          (call) =>
            call.kind === 'channel_data' &&
            call.channel === 'telemetry' &&
            (call.payload as Record<string, unknown>).temperature === 24.5,
        ),
      ).toBe(true),
    );
    expect(ingestCalls.some((call) => call.kind === 'heartbeat')).toBe(true);

    expect(await within(devicePanel).findByText('set_relay')).toBeInTheDocument();
    await user.click(
      within(devicePanel).getByRole('button', { name: 'Conferma ricezione' }),
    );
    await waitFor(() =>
      expect(
        ingestCalls.some(
          (call) => call.kind === 'command_ack' && call.status === 'accepted',
        ),
      ).toBe(true),
    );
    const resultButton = await within(devicePanel).findByRole('button', {
      name: 'Invia esito positivo',
    });
    await user.click(resultButton);
    await waitFor(() =>
      expect(
        ingestCalls.some(
          (call) => call.kind === 'command_result' && call.status === 'succeeded',
        ),
      ).toBe(true),
    );
    expect(within(devicePanel).getByText(/Heartbeat/)).toBeInTheDocument();
  });
});

describe('FlashWizard', () => {
  it('guides verification, compile, destination creation and virtual flash', async () => {
    const { fetchMock } = makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    await user.click(screen.getByRole('button', { name: 'Flash' }));
    const dialog = screen.getByRole('dialog', { name: 'Flash firmware' });
    expect(within(dialog).getByText('Verifica configurazione')).toBeInTheDocument();
    expect(within(dialog).getByRole('note')).toHaveTextContent(/nessun hardware fisico/i);
    await user.click(within(dialog).getByRole('button', { name: 'Avanti' }));
    expect(within(dialog).getByRole('heading', { name: 'Compila il firmware' })).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Compila firmware' }));
    expect(await within(dialog).findByText('Compilazione riuscita.')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Avanti' }));
    expect(
      within(dialog).getByRole('heading', { name: 'Destinazione del Flash' }),
    ).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Crea e continua' }));
    expect(
      await within(dialog).findByRole('heading', { name: 'Flash sul virtual device' }),
    ).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Avvia Flash' }));
    expect(await within(dialog).findByText(/Flash completato/)).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        (call) =>
          String(call[0]).includes(`/api/v1/simulator/devices/${SIM_DEVICE_ID}/flash`),
      ),
    ).toBe(true);
    await user.click(within(dialog).getByRole('button', { name: 'Fine' }));
    expect(screen.queryByRole('dialog', { name: 'Flash firmware' })).not.toBeInTheDocument();
  });
});

describe('Widget properties inspector', () => {
  it('edits properties of every palette widget and keeps them in the project', async () => {
    makeFetch();
    const user = userEvent.setup();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const inspector = () =>
      screen.getByRole('complementary', { name: 'Proprietà widget' });

    expect(within(inspector()).getByText(/Seleziona un widget/)).toBeInTheDocument();

    // LED: colour property changes the rendered widget.
    const led = container.querySelector('[data-component-id="led-1"]') as SVGGElement;
    fireEvent.click(led);
    expect(within(inspector()).getAllByText('LED').length).toBeGreaterThan(0);
    const ledColors = within(inspector()).getByRole('group', { name: 'Colore LED' });
    await user.click(within(ledColors).getByRole('button', { name: 'Blu' }));
    expect(within(ledColors).getByRole('button', { name: 'Blu' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    expect(led.querySelector('circle[fill="#bfdbfe"]')).not.toBeNull();
    const nameField = within(inspector()).getByLabelText('Nome widget');
    await user.clear(nameField);
    await user.type(nameField, 'LED porta');
    expect(within(led as unknown as HTMLElement).getByText('LED porta')).toBeInTheDocument();
    // All general properties are visible in the right-hand inspector.
    const general = within(inspector()).getByRole('region', { name: 'Proprietà generali' });
    expect(within(general).getByText('LED')).toBeInTheDocument();
    expect(within(general).getByText('led-1')).toBeInTheDocument();
    expect(within(general).getByText(/Posizione/)).toBeInTheDocument();
    expect(within(general).getByText(/X 635 px · Y 300 px/)).toBeInTheDocument();
    expect(within(general).getByText(/70 × 90 px/)).toBeInTheDocument();
    expect(within(general).getByText(/^0°$/)).toBeInTheDocument();
    expect(within(general).getByText(/A, K/)).toBeInTheDocument();
    await user.click(within(inspector()).getByRole('button', { name: 'Ruota 90°' }));
    expect(within(general).getByText(/^90°$/)).toBeInTheDocument();
    await user.click(within(inspector()).getByRole('button', { name: 'Ruota 90°' }));
    await user.click(within(inspector()).getByRole('button', { name: 'Ruota 90°' }));
    await user.click(within(inspector()).getByRole('button', { name: 'Ruota 90°' }));
    expect(within(general).getByText(/^0°$/)).toBeInTheDocument();
    await user.click(within(inspector()).getByRole('button', { name: 'Ripristina proprietà' }));
    expect(within(ledColors).getByRole('button', { name: 'Rosso' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as { components?: Array<{ id: string; properties?: Record<string, unknown> }> };
      expect(stored.components?.find((item) => item.id === 'led-1')?.properties).toMatchObject({
        color: 'red',
      });
    });

    // Resistor: real axial body with colour bands, value input and presets.
    const resistor = container.querySelector(
      '[data-component-id="resistor-1"]',
    ) as SVGGElement;
    const resistorBandNames = () =>
      Array.from(resistor.querySelectorAll('[data-resistor-band]')).map((band) =>
        band.getAttribute('data-band-name'),
      );
    expect(resistor.querySelector('rect[fill="#d8b56f"]')).not.toBeNull();
    expect(resistor.querySelector('path[stroke="#b45309"]')).toBeNull();
    expect(resistorBandNames()).toEqual(['rosso', 'rosso', 'marrone', 'oro']);
    expect(resistor).toHaveAttribute(
      'aria-label',
      '220 Ω, bande colore rosso rosso marrone oro',
    );
    fireEvent.click(resistor);
    const resistanceInput = within(inspector()).getByLabelText('Valore resistenza (Ω)');
    await user.clear(resistanceInput);
    await user.type(resistanceInput, '330');
    expect(within(resistor as unknown as HTMLElement).getByText('330 Ω')).toBeInTheDocument();
    expect(resistorBandNames()).toEqual(['arancione', 'arancione', 'marrone', 'oro']);
    expect(
      within(inspector()).getByLabelText(
        'Bande colore resistenza 330 Ω: arancione, arancione, marrone, oro',
      ),
    ).toBeInTheDocument();
    await user.click(within(inspector()).getByRole('button', { name: '1 kΩ' }));
    expect(within(resistor as unknown as HTMLElement).getByText('1 kΩ')).toBeInTheDocument();
    expect(resistorBandNames()).toEqual(['marrone', 'nero', 'rosso', 'oro']);
    expect(resistor).toHaveAttribute(
      'aria-label',
      '1 kΩ, bande colore marrone nero rosso oro',
    );
    expect(resistanceInput).toHaveValue('1000');

    // Breadboard and board: visual theme properties.
    const breadboard = container.querySelector(
      '[data-component-id="breadboard-1"]',
    ) as SVGGElement;
    fireEvent.click(breadboard);
    await user.click(
      within(within(inspector()).getByRole('group', { name: 'Colore breadboard' })).getByRole(
        'button',
        { name: 'Nera' },
      ),
    );
    expect(breadboard.querySelector('rect')?.getAttribute('fill')).toBe('#1f2937');
    const board = container.querySelector('[data-component-id="board-1"]') as SVGGElement;
    fireEvent.click(board);
    const boardGeneral = within(inspector()).getByRole('region', { name: 'Proprietà generali' });
    expect(within(boardGeneral).getByText(/Scheda/)).toBeInTheDocument();
    expect(within(boardGeneral).getByText(/ESP8266 · modello dal template/)).toBeInTheDocument();
    expect(within(boardGeneral).getByText(/30 piedini · 2 file da 15/)).toBeInTheDocument();
    await user.click(
      within(within(inspector()).getByRole('group', { name: 'Colore scheda' })).getByRole(
        'button',
        { name: 'Verde' },
      ),
    );
    expect(board.querySelector('rect')?.getAttribute('fill')).toBe('#166534');

    // Pushbutton: cap colour and normally closed contact.
    const button = container.querySelector(
      '[data-component-id="button-1"]',
    ) as SVGGElement;
    fireEvent.click(button);
    const buttonColors = within(inspector()).getByRole('group', { name: 'Colore capsula' });
    await user.click(within(buttonColors).getByRole('button', { name: 'Giallo' }));
    expect(button.querySelector('circle[fill="#facc15"], circle[fill="#fde047"]')).not.toBeNull();
    await user.click(
      within(inspector()).getByRole('button', { name: /NC: Normalmente chiuso/ }),
    );
    expect(within(button as unknown as HTMLElement).getByText('NC')).toBeInTheDocument();
    expect(button.getAttribute('aria-label')).toContain('normalmente chiuso');
    const buttonGeneral = within(inspector()).getByRole('region', { name: 'Proprietà generali' });
    expect(within(buttonGeneral).getByText(/Stato/)).toBeInTheDocument();
    expect(within(buttonGeneral).getByText('A riposo')).toBeInTheDocument();

    // Power: add the widget from the palette and choose 5 V.
    await user.click(screen.getByRole('button', { name: 'Aggiungi Alimentazione' }));
    await user.click(within(inspector()).getByRole('button', { name: '5 V' }));
    const power = container.querySelector('[data-component-kind="power"]') as SVGGElement;
    expect(within(power as unknown as HTMLElement).getByText('5 V')).toBeInTheDocument();
    expect(within(power as unknown as HTMLElement).getByText('DC')).toBeInTheDocument();

    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as { components?: Array<{ id: string; kind: string; properties?: Record<string, unknown> }> };
      expect(stored.components?.find((item) => item.id === 'resistor-1')?.properties).toMatchObject(
        { resistanceOhm: 1000 },
      );
      expect(
        stored.components?.find((item) => item.id === 'breadboard-1')?.properties,
      ).toMatchObject({ breadboardColor: 'black' });
      expect(stored.components?.find((item) => item.id === 'board-1')?.properties).toMatchObject({
        boardColor: 'green',
      });
      expect(stored.components?.find((item) => item.id === 'button-1')?.properties).toMatchObject({
        color: 'yellow',
        contactType: 'NC',
      });
      expect(stored.components?.find((item) => item.kind === 'power')?.properties).toMatchObject({
        voltage: 5,
      });
    });
  });
});


describe('Direct pin wiring without mode switch', () => {
  it('has no Seleziona/Collega fili modes and wires by dragging pin to pin with magnetic snap', async () => {
    makeFetch();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    expect(screen.queryByRole('button', { name: 'Collega fili' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Seleziona' })).toBeNull();
    const svg = container.querySelector('.sim-svg') as SVGSVGElement;
    mockSvgRect(svg);
    const storedProject = () =>
      JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        wires?: Array<{
          id: string;
          from: { componentId: string; portId: string };
          to: { componentId: string; portId: string };
        }>;
      };
    await waitFor(() => expect(storedProject().wires?.length || 0).toBeGreaterThan(0));
    const wireCountBefore = storedProject().wires?.length || 0;
    const source = portCentre(container, 'button-1', 'p1');
    const target = portCentre(container, 'led-1', 'a');
    const sourcePort = container.querySelector(
      '[data-port-component="button-1"][data-port-id="p1"]',
    ) as Element;
    const targetPort = container.querySelector(
      '[data-port-component="led-1"][data-port-id="a"]',
    ) as Element;

    // Hovering near a pin highlights it as a live wiring target.
    fireEvent.pointerMove(svg, { clientX: source.x + 2, clientY: source.y + 2 });
    expect(sourcePort).toHaveClass('is-hovered');
    expect(sourcePort.querySelector('.sim-port-focus-ring')).not.toBeNull();

    // Click-to-click remains available: one click arms the first pin, the next completes it.
    const clickSource = container.querySelector(
      '[data-port-component="button-1"][data-port-id="p2"]',
    ) as Element;
    const clickTarget = container.querySelector(
      '[data-port-component="led-1"][data-port-id="k"]',
    ) as Element;
    fireEvent.click(clickSource);
    expect(clickSource).toHaveClass('is-pending');
    fireEvent.click(clickTarget);
    await waitFor(() => {
      const wires = storedProject().wires || [];
      expect(wires).toHaveLength(wireCountBefore + 1);
      expect(wires[wires.length - 1]).toMatchObject({
        from: { componentId: 'button-1', portId: 'p2' },
        to: { componentId: 'led-1', portId: 'k' },
      });
    });

    // Drag from the first pin to the second: preview follows and snaps on the target.
    fireEvent.pointerDown(sourcePort, {
      button: 0,
      clientX: source.x,
      clientY: source.y,
    });
    fireEvent.pointerMove(svg, {
      clientX: target.x + 4,
      clientY: target.y - 3,
    });
    expect(container.querySelector('.sim-wire-snap-ring')).not.toBeNull();
    expect(targetPort).toHaveClass('is-snap');
    expect(
      container.querySelector('.sim-canvas-surface .sim-svg path[stroke-dasharray="8 6"]'),
    ).not.toBeNull();
    fireEvent.pointerUp(svg, { clientX: target.x, clientY: target.y });
    await waitFor(() => {
      const wires = storedProject().wires || [];
      expect(wires).toHaveLength(wireCountBefore + 2);
      expect(wires[wires.length - 1]).toMatchObject({
        from: { componentId: 'button-1', portId: 'p1' },
        to: { componentId: 'led-1', portId: 'a' },
      });
    });
    expect(screen.getByRole('complementary', { name: 'Proprietà filo' })).toBeInTheDocument();
    expect(container.querySelector('.sim-wire-snap-ring')).toBeNull();
  });

  it('starts a wire when pressing near a component pin and dragging to another pin', async () => {
    makeFetch();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const svg = container.querySelector('.sim-svg') as SVGSVGElement;
    mockSvgRect(svg);
    const storedProject = () =>
      JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        wires?: Array<{
          from: { componentId: string; portId: string };
          to: { componentId: string; portId: string };
        }>;
      };
    await waitFor(() => expect(storedProject().wires?.length || 0).toBeGreaterThan(0));
    const before = storedProject().wires?.length || 0;
    const nearPin = portCentre(container, 'resistor-1', 'p1');
    const destination = portCentre(container, 'board-1', 'GND1');
    const resistor = container.querySelector('[data-component-id="resistor-1"]') as Element;
    fireEvent.pointerDown(resistor, {
      button: 0,
      clientX: nearPin.x + 7,
      clientY: nearPin.y + 4,
    });
    fireEvent.pointerMove(svg, { clientX: destination.x, clientY: destination.y });
    expect(container.querySelector('.sim-wire-snap-ring')).not.toBeNull();
    fireEvent.pointerUp(svg, { clientX: destination.x, clientY: destination.y });
    await waitFor(() => {
      const wires = storedProject().wires || [];
      expect(wires).toHaveLength(before + 1);
      expect(wires[wires.length - 1]).toMatchObject({
        from: { componentId: 'resistor-1', portId: 'p1' },
        to: { componentId: 'board-1', portId: 'GND1' },
      });
    });
  });
});

describe('Elastic wire stretching', () => {
  it('stretches, colours, moves by keyboard, bends from the inspector and straightens a wire', async () => {
    makeFetch();
    const user = userEvent.setup();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const svg = container.querySelector('.sim-svg') as SVGSVGElement;
    vi.spyOn(svg, 'getBoundingClientRect').mockReturnValue({
      x: 0,
      y: 0,
      left: 0,
      top: 0,
      right: 1200,
      bottom: 760,
      width: 1200,
      height: 760,
      toJSON: () => ({}),
    } as DOMRect);

    const storedProject = () =>
      JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        wires?: Array<{
          id: string;
          color: string;
          bends?: Array<{ id: string; x: number; y: number }>;
        }>;
      };
    const lastWire = () => {
      const wires = storedProject().wires || [];
      return wires[wires.length - 1];
    };

    // Wait for the async template/device load to persist the starter project,
    // then add a wire to the loaded circuit (not to the pre-load placeholder).
    await waitFor(() => expect(storedProject().wires?.length || 0).toBeGreaterThan(0));
    const wireCountBefore = storedProject().wires?.length || 0;
    fireEvent.click(
      container.querySelector('[data-port-component="led-1"][data-port-id="a"]') as Element,
    );
    fireEvent.click(
      container.querySelector(
        '[data-port-component="button-1"][data-port-id="p1"]',
      ) as Element,
    );
    await waitFor(() => expect(storedProject().wires?.length).toBe(wireCountBefore + 1));
    const wireInspector = screen.getByRole('complementary', { name: 'Proprietà filo' });
    expect(wireInspector).toBeInTheDocument();
    expect(within(wireInspector).getByLabelText('Proprietà generali filo')).toBeInTheDocument();
    const wireId = lastWire().id;

    // Stretch the wire body: a bend is created at the pointer and follows the drag.
    const wireGroup = container.querySelector(`[data-wire-id="${wireId}"]`) as Element;
    const hitPath = wireGroup.querySelector('.sim-wire-hit') as Element;
    fireEvent.pointerDown(hitPath, { button: 0, clientX: 400, clientY: 300 });
    fireEvent.pointerMove(svg, { clientX: 430, clientY: 330 });
    fireEvent.pointerUp(svg);
    await waitFor(() => {
      const bends = lastWire().bends || [];
      expect(bends).toHaveLength(1);
      expect(bends[0]).toMatchObject({ x: 432, y: 328 });
    });

    // Drag the handle to move the bend.
    const handle = container.querySelector('.sim-wire-bend-handle') as Element;
    expect(
      screen.getByRole('button', {
        name: /Piega 1 del filo .*Frecce per spostare, Canc per rimuovere/,
      }),
    ).toBe(handle);
    fireEvent.pointerDown(handle, { button: 0, clientX: 430, clientY: 330 });
    fireEvent.pointerMove(svg, { clientX: 470, clientY: 360 });
    fireEvent.pointerUp(svg);
    await waitFor(() => expect(lastWire().bends?.[0]).toMatchObject({ x: 472, y: 360 }));

    // Keyboard: arrows move the bend, Delete removes only the bend (not the wire).
    fireEvent.keyDown(handle, { key: 'ArrowRight' });
    await waitFor(() => expect(lastWire().bends?.[0].x).toBe(480));
    fireEvent.keyDown(handle, { key: 'ArrowDown', shiftKey: true });
    await waitFor(() => expect(lastWire().bends?.[0].y).toBe(361));

    // Colour property changed from the wire inspector.
    const inspector = screen.getByRole('complementary', { name: 'Proprietà filo' });
    const wireColors = within(inspector).getByRole('group', { name: 'Colore filo' });
    await user.click(within(wireColors).getByRole('button', { name: 'Rosso' }));
    await waitFor(() => expect(lastWire().color).toBe('#dc2626'));
    expect(
      (container.querySelector(`[data-wire-id="${wireId}"]`) as Element).querySelector(
        'path[stroke="#dc2626"]',
      ),
    ).not.toBeNull();

    // Remove the bend by keyboard and add it again from the inspector button.
    fireEvent.keyDown(handle, { key: 'Delete' });
    await waitFor(() => expect(lastWire().bends || []).toHaveLength(0));
    expect(storedProject().wires?.some((item) => item.id === wireId)).toBe(true);
    expect(container.querySelector('.sim-wire-bend-handle')).toBeNull();
    expect(container.querySelector('.sim-wire-add-handle')).not.toBeNull();

    await user.click(within(inspector).getByRole('button', { name: 'Aggiungi piega' }));
    await waitFor(() => expect(lastWire().bends).toHaveLength(1));
    expect(container.querySelector('.sim-wire-bend-handle')).not.toBeNull();
    const bendId = lastWire().bends?.[0].id;
    expect(bendId).toBeTruthy();

    // Removing a bend from its list button and straightening the wire.
    await user.click(within(inspector).getByRole('button', { name: 'Rimuovi piega 1' }));
    await waitFor(() => expect(lastWire().bends || []).toHaveLength(0));
    await user.click(within(inspector).getByRole('button', { name: 'Aggiungi piega' }));
    await waitFor(() => expect(lastWire().bends).toHaveLength(1));
    await user.click(within(inspector).getByRole('button', { name: 'Raddrizza filo' }));
    await waitFor(() => expect(lastWire().bends || []).toHaveLength(0));
    expect(container.querySelector('.sim-wire-bend-handle')).toBeNull();
  });
});


describe('Assistente AI', () => {
  it('mostra modello e stato, invia prompt e allegato e applica la proposta', async () => {
    const { assistantRequests } = makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    expect(screen.getByRole('heading', { name: 'Assistente AI' })).toBeInTheDocument();
    expect(screen.getByText('DeepSeek · deepseek-flash')).toBeInTheDocument();
    expect(screen.getByText(/Modello configurato in/)).toBeInTheDocument();

    const prompt = screen.getByLabelText('Richiesta all’assistente');
    await user.type(prompt, 'Aggiungi un LED blu con resistenza da 330 Ω');
    const file = new File(['Usa un LED blu'], 'nota.txt', { type: 'text/plain' });
    const photo = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], 'foto.png', {
      type: 'image/png',
    });
    await user.upload(screen.getByLabelText('Allega file o foto (opzionale)'), [file, photo]);
    expect(screen.getAllByText(/Allegato:/)).toHaveLength(2);
    expect(screen.getByText('nota.txt')).toBeInTheDocument();
    expect(screen.getByText('Allegati selezionati:')).toBeInTheDocument();
    expect(screen.getByText('foto.png')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Chiedi proposta' }));
    const result = await screen.findByRole('region', { name: 'Proposta dell’assistente' });
    expect(within(result).getByText('Proposta pronta')).toBeInTheDocument();
    expect(within(result).getByText(/Ho aggiunto un LED blu/)).toBeInTheDocument();
    expect(within(result).getByText(/La resistenza limita la corrente/)).toBeInTheDocument();
    expect(within(result).getByText('Compilazione verificata')).toBeInTheDocument();

    expect(assistantRequests).toHaveLength(1);
    const form = assistantRequests[0];
    expect(form.get('prompt')).toBe('Aggiungi un LED blu con resistenza da 330 Ω');
    const sentProject = JSON.parse(String(form.get('project'))) as Record<string, unknown>;
    expect(sentProject).toMatchObject({
      hardware: 'ESP8266',
      firmwareVersion: '1.0.0',
      language: 'c',
    });
    expect(form.getAll('file').map((item) => (item as File).name)).toEqual([
      'nota.txt',
      'foto.png',
    ]);
    await user.click(within(result).getByRole('button', { name: 'Applica proposta' }));
    expect(screen.getByRole('textbox', { name: 'Nome progetto' })).toHaveValue(
      'Progetto assistito',
    );
    expect(screen.getByText(/Proposta applicata al progetto/)).toBeInTheDocument();
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        name?: string;
        code?: string;
        components?: Array<{ id: string; properties?: Record<string, unknown> }>;
      };
      expect(stored.name).toBe('Progetto assistito');
      expect(stored.code).toContain('static const char ROBOTFILE_YAML[] = "');
      expect(stored.code).toContain('bsp_gpio_write');
      expect(stored.components?.find((item) => item.id === 'led-1')?.properties).toMatchObject({
        color: 'blue',
      });
    });
  });

  it('mostra l’errore italiano quando l’assistente non è configurato', async () => {
    makeFetch({ assistantReady: false });
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    expect(screen.getByText(/Chiave API DeepSeek non configurata/)).toBeInTheDocument();
    expect(screen.getByLabelText('Richiesta all’assistente')).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Chiedi proposta' })).toBeDisabled();
    expect(screen.getByLabelText('Allega file o foto (opzionale)')).toBeDisabled();
  });

  it('mostra l’errore del server e permette di scartare la proposta', async () => {
    makeFetch({
      assistantFailure: {
        status: 503,
        code: 'assistant_api_key_missing',
        detail: 'Chiave API mancante',
      },
    });
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    await user.type(
      screen.getByLabelText('Richiesta all’assistente'),
      'Crea un circuito con un LED',
    );
    await user.click(screen.getByRole('button', { name: 'Chiedi proposta' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /Chiave API DeepSeek non configurata/,
    );
    expect(
      screen.queryByRole('region', { name: 'Proposta dell’assistente' }),
    ).not.toBeInTheDocument();
  });
});


describe('Playbook del circuito', () => {
  it('genera il Playbook, mostra il kit e apre HTML in nuova scheda o scarica il PDF', async () => {
    const { playbookRequests } = makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    await user.click(screen.getByRole('button', { name: 'Playbook' }));
    const dialog = await screen.findByRole('dialog', { name: 'Playbook del circuito' });
    expect(await within(dialog).findByText(/Revisione 1/)).toBeInTheDocument();
    expect(within(dialog).getByText('Scheda ESP8266')).toBeInTheDocument();
    expect(within(dialog).getByText('LED rosso')).toBeInTheDocument();
    expect(within(dialog).getByText('Pezzi extra nel banco')).toBeInTheDocument();
    expect(within(dialog).getByText(/sono pezzi extra non collegati/)).toBeInTheDocument();
    expect(within(dialog).getAllByText(/4 pezzi · 2 passi/).length).toBeGreaterThan(0);

    expect(playbookRequests).toHaveLength(1);
    expect(playbookRequests[0]).toMatchObject({
      name: 'Progetto simulatore',
      hardware: 'ESP8266',
      firmware_version: '1.0.0',
      language: 'c',
      simulator_device_id: null,
    });
    expect(Array.isArray(playbookRequests[0].components)).toBe(true);
    expect(Array.isArray(playbookRequests[0].wires)).toBe(true);
    expect(String(playbookRequests[0].code)).toContain('ROBOTFILE_YAML');

    const openLink = within(dialog).getByRole('link', { name: 'Apri in nuova scheda' });
    expect(openLink).toHaveAttribute('target', '_blank');
    expect(openLink).toHaveAttribute('rel', 'noopener noreferrer');
    expect(openLink.getAttribute('href')).toBe(
      '/api/v1/simulator/playbook/99999999-9999-4999-8999-999999999999/view',
    );
    const pdfLink = within(dialog).getByRole('link', { name: 'Scarica PDF' });
    expect(pdfLink).toHaveAttribute('download', 'playbook-progetto-simulatore-r1.pdf');
    expect(pdfLink.getAttribute('href')).toBe(
      '/api/v1/simulator/playbook/99999999-9999-4999-8999-999999999999/pdf',
    );
    await user.click(within(dialog).getByRole('button', { name: 'Chiudi Playbook' }));
    expect(
      screen.queryByRole('dialog', { name: 'Playbook del circuito' }),
    ).not.toBeInTheDocument();
  });

  it('mostra un errore italiano con Riprova quando il progetto non è compatibile', async () => {
    const { playbookRequests } = makeFetch({
      playbookFailure: {
        status: 422,
        code: 'playbook_invalid_project',
        detail: 'Progetto non compatibile',
      },
    });
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    await user.click(screen.getByRole('button', { name: 'Playbook' }));
    const dialog = await screen.findByRole('dialog', { name: 'Playbook del circuito' });
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      /non è compatibile con hardware, firmware e RobotFile statico/,
    );
    expect(within(dialog).queryByRole('link', { name: 'Apri in nuova scheda' })).toBeNull();
    await user.click(within(dialog).getByRole('button', { name: 'Riprova' }));
    await waitFor(() => expect(playbookRequests).toHaveLength(2));
  });
});


function portCentre(container: HTMLElement, componentId: string, portId: string) {
  const port = container.querySelector(
    `[data-port-component="${componentId}"][data-port-id="${portId}"]`,
  ) as Element;
  const circle = port.querySelector('.sim-port-hit') as Element;
  return {
    x: Number(circle.getAttribute('cx')),
    y: Number(circle.getAttribute('cy')),
  };
}

function mockSvgRect(svg: SVGSVGElement) {
  vi.spyOn(svg, 'getBoundingClientRect').mockReturnValue({
    x: 0,
    y: 0,
    left: 0,
    top: 0,
    right: 1200,
    bottom: 760,
    width: 1200,
    height: 760,
    toJSON: () => ({}),
  } as DOMRect);
}

describe('Breadboard complete pins and R x C dimensions', () => {
  it('shows every hole as a pin and resizes with the R x C presets', async () => {
    makeFetch();
    const user = userEvent.setup();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    expect(
      container.querySelectorAll('[data-port-component="breadboard-1"]'),
    ).toHaveLength(400);
    for (const pin of ['A1', 'J30', 'T+25', 'B-1']) {
      expect(
        container.querySelector(
          `[data-port-component="breadboard-1"][data-port-id="${pin}"]`,
        ),
      ).not.toBeNull();
    }
    const breadboard = container.querySelector(
      '[data-component-id="breadboard-1"]',
    ) as SVGGElement;
    fireEvent.click(breadboard);
    const inspector = screen.getByRole('complementary', { name: 'Proprietà widget' });
    const dimensions = within(inspector).getByRole('group', { name: 'Dimensione (R × C)' });
    expect(within(dimensions).getByLabelText('Righe (R)')).toHaveValue(10);
    expect(within(dimensions).getByLabelText('Colonne (C)')).toHaveValue(30);
    expect(
      within(dimensions).getByText(
        /Dimensione 10 × 30 · 400 punti: 300 fori segnale \+ 100 fori binari/,
      ),
    ).toBeInTheDocument();
    expect(within(inspector).getByText(/Pin esposti · 400/)).toBeInTheDocument();

    await user.click(within(dimensions).getByRole('button', { name: '10 × 17' }));
    expect(container.querySelectorAll('[data-port-component="breadboard-1"]')).toHaveLength(270);
    expect(within(dimensions).getByText(/10 × 17 · 270 punti/)).toBeInTheDocument();
    await user.click(within(dimensions).getByRole('button', { name: '10 × 63' }));
    expect(container.querySelectorAll('[data-port-component="breadboard-1"]')).toHaveLength(730);
    expect(within(dimensions).getByText(/10 × 63 · 730 punti/)).toBeInTheDocument();
    expect(breadboard.getAttribute('aria-label')).toBe(
      'Breadboard 63 colonne per 10 righe, 730 punti',
    );
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as { components?: Array<{ id: string; properties?: Record<string, unknown> }> };
      expect(stored.components?.find((item) => item.id === 'breadboard-1')?.properties).toMatchObject({
        rows: 10,
        columns: 63,
        orientation: 'horizontal',
        showLabels: true,
      });
    });
  });

  it('asks confirmation before removing wires on holes removed by resizing', async () => {
    makeFetch();
    const user = userEvent.setup();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    fireEvent.click(
      container.querySelector(
        '[data-port-component="breadboard-1"][data-port-id="A10"]',
      ) as Element,
    );
    fireEvent.click(
      container.querySelector(
        '[data-port-component="breadboard-1"][data-port-id="T+1"]',
      ) as Element,
    );
    const breadboard = container.querySelector(
      '[data-component-id="breadboard-1"]',
    ) as SVGGElement;
    fireEvent.click(breadboard);
    const inspector = screen.getByRole('complementary', { name: 'Proprietà widget' });
    const columnsInput = within(inspector).getByLabelText('Colonne (C)');
    fireEvent.change(columnsInput, { target: { value: '5' } });
    const alert = within(inspector).getByRole('alert');
    expect(alert).toHaveTextContent(/Ridimensionare la breadboard a 10 × 5\? 1 collegamento verrà eliminato/);
    await user.click(within(alert).getByRole('button', { name: 'Ridimensiona' }));
    await waitFor(() => {
      expect(container.querySelectorAll('[data-port-component="breadboard-1"]')).toHaveLength(150);
    });
    const stored = JSON.parse(
      window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
    ) as {
      components?: Array<{ id: string; properties?: Record<string, unknown> }>;
      wires?: Array<{ from: { componentId: string; portId: string } }>;
    };
    expect(stored.components?.find((item) => item.id === 'breadboard-1')?.properties).toMatchObject({
      rows: 10,
      columns: 5,
    });
    expect(
      stored.wires?.some(
        (wire) =>
          wire.from.componentId === 'breadboard-1' && wire.from.portId === 'A10',
      ),
    ).toBe(false);
  });
});

describe('ESP8266 full pinout and flexible wire endpoints', () => {
  it('renders 30 individually addressable ESP8266 pads and lists them in the inspector', async () => {
    makeFetch();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const boardPorts = container.querySelectorAll('[data-port-component="board-1"]');
    expect(boardPorts).toHaveLength(30);
    for (const pin of ['A0', 'D4', 'GND4', '3V3_3', 'VIN', 'RSV2', 'TX']) {
      expect(
        container.querySelector(`[data-port-component="board-1"][data-port-id="${pin}"]`),
      ).not.toBeNull();
    }
    fireEvent.click(container.querySelector('[data-component-id="board-1"]') as Element);
    const inspector = screen.getByRole('complementary', { name: 'Proprietà widget' });
    expect(within(inspector).getByText(/Pin esposti · 30/)).toBeInTheDocument();
    expect(within(inspector).getAllByText(/30 piedini · 2 file da 15/).length).toBeGreaterThan(0);
    expect(within(inspector).getAllByText(/D4/).length).toBeGreaterThan(0);
    expect(within(inspector).getAllByText(/GPIO2/).length).toBeGreaterThan(0);
  });

  it('re-plugs a wire endpoint by dragging it onto another pin with a snap ring', async () => {
    makeFetch();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const svg = container.querySelector('.sim-svg') as SVGSVGElement;
    mockSvgRect(svg);
    fireEvent.click(
      (container.querySelector('[data-wire-id="wire-1"] .sim-wire-hit') as Element),
    );
    expect(container.querySelectorAll('.sim-wire-endpoint-handle')).toHaveLength(2);
    const handle = container.querySelector(
      '[data-wire-id="wire-1"] [data-wire-endpoint="to"]',
    ) as Element;
    const target = portCentre(container, 'button-1', 'p2');
    fireEvent.pointerDown(handle, { button: 0, clientX: 100, clientY: 100 });
    fireEvent.pointerMove(svg, { clientX: target.x, clientY: target.y });
    expect(container.querySelector('.sim-wire-snap-ring')).not.toBeNull();
    fireEvent.pointerUp(svg);
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as { wires?: Array<{ id: string; to: { componentId: string; portId: string } }> };
      expect(stored.wires?.find((wire) => wire.id === 'wire-1')?.to).toEqual({
        componentId: 'button-1',
        portId: 'p2',
      });
    });
  });

  it('updates wire curves live while a component is dragged', async () => {
    makeFetch();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const svg = container.querySelector('.sim-svg') as SVGSVGElement;
    mockSvgRect(svg);
    const beforePath = container
      .querySelector('[data-wire-id="wire-1"] path.sim-wire-hit')
      ?.getAttribute('d');
    const component = container.querySelector('[data-component-id="resistor-1"]') as Element;
    const port = portCentre(container, 'resistor-1', 'p1');
    fireEvent.pointerDown(component, { button: 0, clientX: port.x + 55, clientY: port.y + 10 });
    fireEvent.pointerMove(svg, { clientX: port.x + 95, clientY: port.y + 40 });
    await waitFor(() => {
      const afterPath = container
        .querySelector('[data-wire-id="wire-1"] path.sim-wire-hit')
        ?.getAttribute('d');
      expect(afterPath).not.toBe(beforePath);
    });
    fireEvent.pointerUp(svg);
  });
});


describe('Pulsantiera RUN / STOP del simulatore', () => {
  it('mostra lo stato iniziale Pronta con RUN attivo, STOP disabilitato e timer 00:00', async () => {
    makeFetch();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const panel = screen.getByRole('group', {
      name: 'Pulsantiera di simulazione: pronta',
    });
    const run = within(panel).getByRole('button', {
      name: 'RUN: avvia o riprendi simulazione',
    });
    const stop = within(panel).getByRole('button', { name: 'STOP: arresta simulazione' });
    expect(within(panel).getByText('Pulsantiera')).toBeInTheDocument();
    expect(within(panel).getByText('Pronta', { selector: '.run-state-text' })).toBeInTheDocument();
    expect(within(panel).getByText('00:00')).toBeInTheDocument();
    expect(run).toBeEnabled();
    expect(run).toHaveTextContent('RUN');
    expect(run).toHaveAttribute('aria-keyshortcuts', 'Control+Enter Meta+Enter');
    expect(run).toHaveAttribute('title', 'Avvia il firmware e attiva il circuito (Ctrl+Invio)');
    expect(stop).toBeDisabled();
    expect(stop).toHaveTextContent('STOP');
    expect(stop).toHaveAttribute(
      'aria-keyshortcuts',
      'Control+Shift+Enter Meta+Shift+Enter',
    );
    expect(stop).toHaveAttribute('title', 'Simulazione già arrestata');
    fireEvent.click(screen.getByRole('button', { name: 'Console seriale' }));
    expect(
      screen.getByText(/Premi RUN nella pulsantiera per vedere l’output seriale/),
    ).toBeInTheDocument();
  });

  it('RUN avvia la simulazione, disabilita RUN e fa avanzare il timer reale', async () => {
    let now = 1_700_000_000_000;
    vi.spyOn(Date, 'now').mockImplementation(() => now);
    const { fetchMock } = makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const panel = screen.getByRole('group', {
      name: 'Pulsantiera di simulazione: pronta',
    });
    await user.click(
      within(panel).getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }),
    );
    const runningPanel = await screen.findByRole('group', {
      name: 'Pulsantiera di simulazione: in esecuzione',
    });
    const run = within(runningPanel).getByRole('button', {
      name: 'RUN: avvia o riprendi simulazione',
    });
    const stop = within(runningPanel).getByRole('button', {
      name: 'STOP: arresta simulazione',
    });
    expect(run).toBeDisabled();
    expect(run).toHaveAttribute('title', 'Simulazione in esecuzione');
    expect(stop).toBeEnabled();
    expect(
      fetchMock.mock.calls.filter(([url]) =>
        String(url).endsWith('/api/v1/simulator/compile'),
      ),
    ).toHaveLength(1);
    expect(await screen.findByText('Simulazione avviata')).toBeInTheDocument();
    expect(screen.getByText(/Firmware caricato/)).toBeInTheDocument();
    now += 1200;
    await waitFor(
      () => expect(within(runningPanel).getByText('00:01')).toBeInTheDocument(),
      { timeout: 1200 },
    );
    expect(screen.getByRole('button', { name: 'Pausa' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ripristina' })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Controlli sessione simulazione' }))
      .toBeInTheDocument();
  });

  it('pausa congela il timer, RUN riprende senza azzerare, Ripristina azzera e STOP torna al progetto', async () => {
    let now = 1_700_000_000_000;
    vi.spyOn(Date, 'now').mockImplementation(() => now);
    makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    await user.click(
      screen.getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }),
    );
    await screen.findByRole('group', { name: 'Pulsantiera di simulazione: in esecuzione' });
    now += 1300;
    await waitFor(() => expect(screen.getByText('00:01')).toBeInTheDocument(), {
      timeout: 1200,
    });
    await user.click(screen.getByRole('button', { name: 'Pausa' }));
    const pausedPanel = screen.getByRole('group', {
      name: 'Pulsantiera di simulazione: in pausa',
    });
    expect(within(pausedPanel).getByText('In pausa')).toBeInTheDocument();
    expect(
      within(pausedPanel).getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }),
    ).toBeEnabled();
    expect(
      within(pausedPanel).getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }),
    ).toHaveAttribute('title', 'Riprendi il firmware e riattiva il circuito (Ctrl+Invio)');
    expect(screen.getByRole('button', { name: 'Riprendi' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    now += 3000;
    await new Promise((resolve) => window.setTimeout(resolve, 320));
    expect(within(pausedPanel).getByText('00:01')).toBeInTheDocument();
    await user.click(
      within(pausedPanel).getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }),
    );
    const runningPanel = await screen.findByRole('group', {
      name: 'Pulsantiera di simulazione: in esecuzione',
    });
    expect(await screen.findByText('Simulazione ripresa')).toBeInTheDocument();
    expect(within(runningPanel).getByText('00:01')).toBeInTheDocument();
    now += 1000;
    await waitFor(
      () => expect(within(runningPanel).getByText('00:02')).toBeInTheDocument(),
      { timeout: 1200 },
    );
    await user.click(screen.getByRole('button', { name: 'Ripristina' }));
    expect(within(runningPanel).getByText('00:00')).toBeInTheDocument();
    expect(await screen.findByText('Simulazione ripristinata')).toBeInTheDocument();
    expect(screen.getByLabelText('Output console seriale')).toHaveTextContent(
      'Simulazione ripristinata · tempo 00:00',
    );
    await user.click(
      within(runningPanel).getByRole('button', { name: 'STOP: arresta simulazione' }),
    );
    const idlePanel = await screen.findByRole('group', {
      name: 'Pulsantiera di simulazione: pronta',
    });
    expect(await screen.findByText('Simulazione arrestata')).toBeInTheDocument();
    expect(
      within(idlePanel).getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }),
    ).toBeEnabled();
    expect(
      within(idlePanel).getByRole('button', { name: 'STOP: arresta simulazione' }),
    ).toBeDisabled();
    expect(within(idlePanel).getByText('00:00')).toBeInTheDocument();
    expect(
      screen.queryByRole('group', { name: 'Controlli sessione simulazione' }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(/Premi RUN nella pulsantiera per vedere l’output seriale/),
    ).toBeInTheDocument();
  });

  it('le scorciatoie Ctrl+Invio e Ctrl+Shift+Invio avviano e arrestano la sessione', async () => {
    makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    fireEvent.keyDown(window, { key: 'Enter', ctrlKey: true });
    await screen.findByRole('group', { name: 'Pulsantiera di simulazione: in esecuzione' });
    fireEvent.keyDown(window, { key: 'Enter', ctrlKey: true, shiftKey: true });
    await screen.findByRole('group', { name: 'Pulsantiera di simulazione: pronta' });
    fireEvent.keyDown(window, { key: 'Enter', metaKey: true });
    await screen.findByRole('group', { name: 'Pulsantiera di simulazione: in esecuzione' });
    await user.click(screen.getByRole('button', { name: 'STOP: arresta simulazione' }));
  });

  it('se la compilazione fallisce non avvia il timer, apre Problemi e porta il focus sul primo errore', async () => {
    const { fetchMock } = makeFetch({ compile: 'error' });
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    await user.click(
      screen.getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Compilazione non riuscita: correggi i problemi bloccanti',
    );
    expect(screen.getByRole('heading', { name: 'Problemi' })).toBeInTheDocument();
    const problemsPanel = document.getElementById('sim-problems-panel') as HTMLElement;
    const firstProblem = await within(problemsPanel).findByText(/Parentesi `\{` non chiusa/);
    await waitFor(() => {
      expect(document.activeElement?.textContent).toContain('Parentesi `{` non chiusa');
    });
    expect(firstProblem.closest('li')).toHaveAttribute('tabindex', '-1');
    expect(screen.getByRole('group', { name: 'Pulsantiera di simulazione: pronta' }))
      .toBeInTheDocument();
    expect(screen.getByText('00:00')).toBeInTheDocument();
    const run = screen.getByRole('button', { name: 'RUN: avvia o riprendi simulazione' });
    expect(run).toBeDisabled();
    expect(run).toHaveAttribute('title', 'Correggi i problemi bloccanti');
    expect(
      screen.getByRole('button', { name: 'STOP: arresta simulazione' }),
    ).toBeDisabled();
    expect(
      fetchMock.mock.calls.filter(([url]) =>
        String(url).endsWith('/api/v1/simulator/compile'),
      ),
    ).toHaveLength(1);
    expect(screen.queryByText('Simulazione avviata')).not.toBeInTheDocument();
  });

  it('il virtual device resta offline finché non si preme RUN e in pausa blocca i comandi', async () => {
    makeFetch({ createDevice: true });
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const devicePanel = screen
      .getByRole('heading', { name: 'Virtual device' })
      .closest('section') as HTMLElement;
    await user.click(
      within(devicePanel).getByRole('button', { name: 'Crea dispositivo virtuale' }),
    );
    expect(
      await within(devicePanel).findByText('Offline · premi RUN per interagire'),
    ).toBeInTheDocument();
    await openVirtualActions(user, devicePanel);
    expect(screen.getByRole('menuitem', { name: 'Invia heartbeat' })).toBeDisabled();
    await user.keyboard('{Escape}');
    expect(
      within(devicePanel).getByRole('button', { name: 'Invia telemetria' }),
    ).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }));
    await screen.findByText('Online · simulazione in esecuzione');
    await openVirtualActions(user, devicePanel);
    expect(screen.getByRole('menuitem', { name: 'Invia heartbeat' })).toBeEnabled();
    await user.keyboard('{Escape}');
    expect(
      within(devicePanel).getByRole('button', { name: 'Invia telemetria' }),
    ).toBeEnabled();
    await user.click(screen.getByRole('button', { name: 'Pausa' }));
    expect(
      within(devicePanel).getByText('In pausa · simulazione sospesa'),
    ).toBeInTheDocument();
    expect(
      within(devicePanel).getByText(
        'La simulazione è in pausa: premi RUN per riprendere e inviare comandi.',
      ),
    ).toBeInTheDocument();
    await openVirtualActions(user, devicePanel);
    expect(screen.getByRole('menuitem', { name: 'Invia heartbeat' })).toBeDisabled();
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('button', { name: 'STOP: arresta simulazione' }));
    expect(
      await within(devicePanel).findByText('Offline · premi RUN per interagire'),
    ).toBeInTheDocument();
    expect(
      within(devicePanel).getByRole('button', { name: 'Invia telemetria' }),
    ).toBeDisabled();
  });
});


describe('Feedback Pulsantiera, LED, broker e file progetto', () => {
  it('mette la Pulsantiera subito sotto la board e mostra tutti i file del progetto', async () => {
    makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const panel = screen.getByRole('group', {
      name: 'Pulsantiera di simulazione: pronta',
    });
    const canvas = document.querySelector('.sim-canvas-surface') as HTMLElement;
    const hint = document.querySelector('.sim-canvas-hint') as HTMLElement;
    const editor = screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement;
    expect(panel.closest('.sim-canvas-column')).not.toBeNull();
    expect(
      canvas.compareDocumentPosition(panel) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      panel.compareDocumentPosition(hint) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      panel.compareDocumentPosition(editor) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(document.querySelector('.sim-editor-column .sim-run-dock')).toBeNull();
    expect(screen.getByText('MQTT non connesso')).toBeInTheDocument();
    expect(document.querySelector('.sim-run-help')?.textContent).toContain(
      'RUN avvia il firmware e rende il circuito interattivo',
    );
    expect(screen.getByRole('tab', { name: 'main.c' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    await user.click(screen.getByRole('tab', { name: 'robotfile.h' }));
    const yamlEditor = screen.getByLabelText('RobotFile YAML') as HTMLTextAreaElement;
    expect(yamlEditor.value).toContain('name: sim-esp8266');
    expect(yamlEditor.value).not.toContain('static const char ROBOTFILE_YAML[]');
    expect(screen.getByText(/RobotFile YAML \(vista strutturata\)/)).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'broker_config.h' }));
    const brokerEditor = screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement;
    expect(brokerEditor.value).toContain(
      '#define BROKER_TOPIC "magicbox/devices/serra-intelligente/events"',
    );
    expect(brokerEditor.value).toContain('#define BROKER_PORT 8883');
    expect(brokerEditor.value).toContain('led value changed: new value=%d');
    await user.click(screen.getByRole('tab', { name: 'bsp.h' }));
    expect((screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement).readOnly).toBe(true);
    await user.click(screen.getByRole('tab', { name: 'README.md' }));
    expect((screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement).value).toContain(
      'led value changed: new value=1',
    );
  });

  it('in STOP il pulsante non cambia stato; in RUN si connette al broker, accende/spegne il LED e invia il payload', async () => {
    makeFetch();
    const user = userEvent.setup();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const button = () =>
      container.querySelector('[data-component-id="button-1"]') as SVGGElement;
    const consoleOutput = () =>
      screen.getByLabelText('Output console seriale') as HTMLElement;
    expect(button().getAttribute('aria-label')).toContain('non premuto');
    expect(container.querySelector('[data-component-id="led-1"] .sim-led-glow')).toBeNull();
    expect(screen.getByText('LED spento')).toBeInTheDocument();

    await user.click(button());
    expect(button().getAttribute('aria-label')).toContain('non premuto');
    expect(container.querySelector('.sim-led-glow')).toBeNull();
    expect(screen.queryByText(/Invio messaggio al broker MQTT/)).not.toBeInTheDocument();

    await user.click(
      screen.getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }),
    );
    await screen.findByRole('group', {
      name: 'Pulsantiera di simulazione: in esecuzione',
    });
    expect(screen.getByText('MQTT connesso · magicbox.local:8883')).toBeInTheDocument();
    expect(consoleOutput()).toHaveTextContent(
      'MQTT: connesso a mqtt broker magicbox.local:8883 (TLS)',
    );
    expect(consoleOutput()).toHaveTextContent(
      'MQTT: connessione a mqtt broker magicbox.local:8883 (TLS)...',
    );

    await user.click(button());
    expect(button().getAttribute('aria-label')).toContain('premuto');
    expect(container.querySelector('[data-component-id="led-1"] .sim-led-glow')).not.toBeNull();
    expect(consoleOutput()).toHaveTextContent(
      'Invio messaggio al broker MQTT → topic "magicbox/devices/serra-intelligente/events"',
    );
    expect(consoleOutput()).toHaveTextContent(
      'MQTT PUBLISH → payload: "led value changed: new value=1"',
    );

    await user.click(screen.getByRole('button', { name: 'Pausa' }));
    await user.click(button());
    expect(button().getAttribute('aria-label')).toContain('premuto');
    expect(container.querySelector('[data-component-id="led-1"] .sim-led-glow')).not.toBeNull();
    expect(consoleOutput().textContent?.split('new value=1')).toHaveLength(2);
    await user.click(
      screen.getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }),
    );

    await user.click(button());
    expect(button().getAttribute('aria-label')).toContain('non premuto');
    expect(container.querySelector('.sim-led-glow')).toBeNull();
    expect(consoleOutput()).toHaveTextContent(
      'MQTT PUBLISH → payload: "led value changed: new value=0"',
    );

    await user.click(button());
    expect(container.querySelector('.sim-led-glow')).not.toBeNull();
    await user.click(screen.getByRole('button', { name: 'STOP: arresta simulazione' }));
    await screen.findByRole('group', {
      name: 'Pulsantiera di simulazione: pronta',
    });
    expect(screen.getByText('MQTT non connesso')).toBeInTheDocument();
    expect(button().getAttribute('aria-label')).toContain('non premuto');
    expect(container.querySelector('.sim-led-glow')).toBeNull();
    expect(screen.getByText('LED spento')).toBeInTheDocument();
  });

  it('migra automaticamente il vecchio circuito di prova (LED sempre acceso) e aggiorna il broker config', async () => {
    const legacyCircuitProject = {
      name: 'Progetto simulatore',
      hardware: 'ESP8266',
      firmwareVersion: '1.0.0',
      language: 'c',
      code: C_CODE,
      components: [
        { id: 'board-1', kind: 'board', x: 30, y: 70, rotation: 0, label: 'ESP8266', hardware: 'ESP8266', properties: {} },
        { id: 'breadboard-1', kind: 'breadboard', x: 300, y: 70, rotation: 0, label: 'Breadboard', properties: { breadboardColor: 'white', rows: 10, columns: 30, orientation: 'horizontal', showLabels: true } },
        { id: 'resistor-1', kind: 'resistor', x: 850, y: 180, rotation: 0, label: '220 Ω', properties: { resistanceOhm: 220 } },
        { id: 'led-1', kind: 'led', x: 1040, y: 160, rotation: 0, label: 'LED', properties: { color: 'red' } },
        { id: 'button-1', kind: 'pushbutton', x: 520, y: 430, rotation: 0, label: 'Pulsante', pressed: false, properties: { color: 'red', contactType: 'NO' } },
      ],
      wires: [
        { id: 'wire-1', from: { componentId: 'board-1', portId: '3V3' }, to: { componentId: 'resistor-1', portId: 'p1' }, color: '#dc2626' },
        { id: 'wire-2', from: { componentId: 'resistor-1', portId: 'p2' }, to: { componentId: 'led-1', portId: 'a' }, color: '#f59e0b' },
        { id: 'wire-3', from: { componentId: 'led-1', portId: 'k' }, to: { componentId: 'board-1', portId: 'GND1' }, color: '#16a34a' },
        { id: 'wire-4', from: { componentId: 'button-1', portId: 'p1' }, to: { componentId: 'board-1', portId: 'D1' }, color: '#0b5cad' },
        { id: 'wire-5', from: { componentId: 'button-1', portId: 'p2' }, to: { componentId: 'board-1', portId: 'GND1' }, color: '#16a34a' },
      ],
      files: {
        'main.c': C_CODE,
        'robotfile.h': 'static const char ROBOTFILE_YAML[] = "robotfile: 1";',
        'broker_config.h': '#define BROKER_HOST "magicbox.local"\n#define BROKER_PORT 1883\n#define BROKER_TOPIC "sim/led/state"\nstatic const char BROKER_EVENT_FORMAT[] = "led value changed : new value=%d";',
        'bsp.h': '/* old bsp */',
        'README.md': 'Usa sim/led/state',
      },
      virtualDeviceId: null,
    };
    window.localStorage.setItem(
      'device-manager.simulator.project.v1',
      JSON.stringify(legacyCircuitProject),
    );
    makeFetch();
    const user = userEvent.setup();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    expect(screen.getByText('LED spento')).toBeInTheDocument();
    expect(screen.queryByText(/rigenerato automaticamente/)).not.toBeInTheDocument();
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        wires?: Array<{ from: { componentId: string; portId: string }; to: { componentId: string; portId: string } }>;
        files?: Record<string, string>;
      };
      const pairs = (stored.wires || []).map((wire) => [
        `${wire.from.componentId}:${wire.from.portId}`,
        `${wire.to.componentId}:${wire.to.portId}`,
      ].sort().join('→'));
      expect(pairs).toContain('button-1:p1→resistor-1:p2');
      expect(pairs).toContain('button-1:p2→led-1:a');
      expect(pairs).not.toContain('board-1:D1→button-1:p1');
      expect(stored.files?.['broker_config.h']).toContain('magicbox/devices/serra-intelligente/events');
      expect(stored.files?.['broker_config.h']).toContain('#define BROKER_PORT 8883');
    });
    await user.click(screen.getByRole('button', { name: 'RUN: avvia o riprendi simulazione' }));
    await screen.findByRole('group', { name: 'Pulsantiera di simulazione: in esecuzione' });
    expect(container.querySelector('.sim-led-glow')).toBeNull();
    await user.click(container.querySelector('[data-component-id="button-1"]') as SVGGElement);
    expect(container.querySelector('.sim-led-glow')).not.toBeNull();
    expect(screen.getByLabelText('Output console seriale')).toHaveTextContent(
      'MQTT PUBLISH → payload: "led value changed: new value=1"',
    );
  });

  it('permette di modificare broker_config.h e invia al compilatore il sorgente composto', async () => {
    const { fetchMock } = makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    await user.click(screen.getByRole('tab', { name: 'broker_config.h' }));
    const editor = screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement;
    fireEvent.change(editor, {
      target: {
        value:
          '#ifndef BROKER_CONFIG_H\n#define BROKER_CONFIG_H\n#define BROKER_TOPIC "sim/led/custom"\nstatic const char BROKER_EVENT_FORMAT[] = "led value changed : new value=%d";\n#endif\n',
      },
    });
    const compileButtons = screen.getAllByRole('button', { name: 'Compila' });
    await user.click(compileButtons[compileButtons.length - 1]);
    await screen.findByText(/Compilazione riuscita/);
    const compileCall = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith('/api/v1/simulator/compile'),
    );
    const body = JSON.parse(String(compileCall?.[1]?.body)) as { code: string };
    expect(body.code).toContain('#define BROKER_TOPIC "sim/led/custom"');
    expect(body.code).toContain('static const char ROBOTFILE_YAML[] = "');
    expect(body.code).toContain('int main(void)');
    expect(body.code).not.toContain('#include "robotfile.h"');
    expect(body.code).not.toContain('#include "broker_config.h"');
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as { files?: Record<string, string> };
      expect(stored.files?.['broker_config.h']).toContain('sim/led/custom');
    });
  });
});


describe('Trascinamento breadboard con componenti innestati', () => {
  function breadboardProps() {
    return {
      breadboardColor: 'white',
      rows: 10,
      columns: 30,
      orientation: 'horizontal',
      showLabels: true,
    };
  }

  function storedHoleOccupant(
    stored: {
      components?: Array<{
        id: string;
        holes?: Array<{
          id: string;
          occupant?: { componentId: string; portId: string } | null;
        }>;
      }>;
    },
    holeId: string,
  ) {
    return stored.components
      ?.find((item) => item.id === 'breadboard-1')
      ?.holes?.find((hole) => hole.id === holeId)?.occupant;
  }

  it('muove solo breadboard e componenti innestati senza fili, lasciando fermi board e componenti solo collegati via filo', async () => {
    const project = {
      name: 'Circuito con componenti innestati',
      hardware: 'ESP8266',
      firmwareVersion: '1.0.0',
      language: 'c',
      code: C_CODE,
      components: [
        {
          id: 'board-1',
          kind: 'board',
          x: 30,
          y: 70,
          rotation: 0,
          label: 'ESP8266',
          hardware: 'ESP8266',
          properties: {},
        },
        {
          id: 'breadboard-1',
          kind: 'breadboard',
          x: 300,
          y: 70,
          rotation: 0,
          label: 'Breadboard',
          properties: breadboardProps(),
          holes: [
            {
              id: 'A1',
              area: 'terminal',
              row: 1,
              column: 1,
              occupant: { componentId: 'led-mounted', portId: 'a' },
            },
            {
              id: 'A3',
              area: 'terminal',
              row: 1,
              column: 3,
              occupant: { componentId: 'led-mounted', portId: 'k' },
            },
          ],
        },
        {
          id: 'led-mounted',
          kind: 'led',
          x: 314,
          y: 42,
          rotation: 0,
          label: 'LED innestato',
          properties: { color: 'red' },
        },
        {
          id: 'led-free',
          kind: 'led',
          x: 900,
          y: 500,
          rotation: 0,
          label: 'LED libero',
          properties: { color: 'blue' },
        },
        {
          id: 'led-wired',
          kind: 'led',
          x: 700,
          y: 500,
          rotation: 0,
          label: 'LED solo filato',
          properties: { color: 'green' },
        },
      ],
      wires: [
        {
          id: 'wire-bb-wired',
          from: { componentId: 'breadboard-1', portId: 'B10' },
          to: { componentId: 'led-wired', portId: 'a' },
          color: '#0b5cad',
        },
        {
          id: 'wire-board-wired',
          from: { componentId: 'board-1', portId: 'D4' },
          to: { componentId: 'led-wired', portId: 'k' },
          color: '#16a34a',
        },
      ],
      virtualDeviceId: null,
    };
    window.localStorage.setItem(
      'device-manager.simulator.project.v1',
      JSON.stringify(project),
    );
    makeFetch();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const svg = container.querySelector('.sim-svg') as SVGSVGElement;
    mockSvgRect(svg);
    const wireBefore = container
      .querySelector('[data-wire-id="wire-bb-wired"] path')
      ?.getAttribute('d');
    const breadboard = container.querySelector(
      '[data-component-id="breadboard-1"]',
    ) as SVGGElement;
    const start = portCentre(container, 'breadboard-1', 'A1');
    fireEvent.pointerDown(breadboard, { button: 0, clientX: start.x, clientY: start.y });
    fireEvent.pointerMove(svg, { clientX: start.x + 100, clientY: start.y + 60 });
    fireEvent.pointerUp(svg);
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        components?: Array<{
          id: string;
          x: number;
          y: number;
          holes?: Array<{
            id: string;
            occupant?: { componentId: string; portId: string } | null;
          }>;
        }>;
      };
      const position = (id: string) => {
        const component = stored.components?.find((item) => item.id === id);
        return [component?.x, component?.y];
      };
      expect(position('breadboard-1')).toEqual([400, 130]);
      expect(position('led-mounted')).toEqual([414, 102]);
      expect(position('led-free')).toEqual([900, 500]);
      expect(position('led-wired')).toEqual([700, 500]);
      expect(position('board-1')).toEqual([30, 70]);
      expect(storedHoleOccupant(stored, 'A1')).toEqual({
        componentId: 'led-mounted',
        portId: 'a',
      });
      expect(storedHoleOccupant(stored, 'A3')).toEqual({
        componentId: 'led-mounted',
        portId: 'k',
      });
      expect(
        stored.components
          ?.find((item) => item.id === 'breadboard-1')
          ?.holes?.some((hole) => hole.occupant?.componentId === 'led-wired'),
      ).toBe(false);
    });
    expect(
      container
        .querySelector('[data-component-id="led-wired"]')
        ?.getAttribute('transform'),
    ).toContain('translate(700 500)');
    expect(
      container.querySelector('[data-wire-id="wire-bb-wired"] path')?.getAttribute('d'),
    ).not.toBe(wireBefore);
  });

  it('registra il legame al rilascio sui fori, allinea i pin e poi sposta il componente con la breadboard', async () => {
    const project = {
      name: 'Circuito per rilascio',
      hardware: 'ESP8266',
      firmwareVersion: '1.0.0',
      language: 'c',
      code: C_CODE,
      components: [
        {
          id: 'board-1',
          kind: 'board',
          x: 30,
          y: 70,
          rotation: 0,
          label: 'ESP8266',
          hardware: 'ESP8266',
          properties: {},
        },
        {
          id: 'breadboard-1',
          kind: 'breadboard',
          x: 300,
          y: 70,
          rotation: 0,
          label: 'Breadboard',
          properties: breadboardProps(),
        },
        {
          id: 'led-free',
          kind: 'led',
          x: 900,
          y: 500,
          rotation: 0,
          label: 'LED libero',
          properties: { color: 'blue' },
        },
      ],
      wires: [],
      virtualDeviceId: null,
    };
    window.localStorage.setItem(
      'device-manager.simulator.project.v1',
      JSON.stringify(project),
    );
    makeFetch();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const svg = container.querySelector('.sim-svg') as SVGSVGElement;
    mockSvgRect(svg);
    const freeLed = container.querySelector(
      '[data-component-id="led-free"]',
    ) as SVGGElement;
    fireEvent.pointerDown(freeLed, { button: 0, clientX: 935, clientY: 545 });
    fireEvent.pointerMove(svg, { clientX: 349, clientY: 87 });
    fireEvent.pointerUp(svg);
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        components?: Array<{
          id: string;
          x: number;
          y: number;
          holes?: Array<{
            id: string;
            occupant?: { componentId: string; portId: string } | null;
          }>;
        }>;
      };
      expect(stored.components?.find((item) => item.id === 'led-free')).toMatchObject({
        x: 314,
        y: 42,
      });
      expect(storedHoleOccupant(stored, 'A1')).toEqual({
        componentId: 'led-free',
        portId: 'a',
      });
      expect(storedHoleOccupant(stored, 'A3')).toEqual({
        componentId: 'led-free',
        portId: 'k',
      });
    });
    const breadboard = container.querySelector(
      '[data-component-id="breadboard-1"]',
    ) as SVGGElement;
    const start = portCentre(container, 'breadboard-1', 'A1');
    fireEvent.pointerDown(breadboard, { button: 0, clientX: start.x, clientY: start.y });
    fireEvent.pointerMove(svg, { clientX: start.x + 50, clientY: start.y + 40 });
    fireEvent.pointerUp(svg);
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        components?: Array<{
          id: string;
          x: number;
          y: number;
          holes?: Array<{
            id: string;
            occupant?: { componentId: string; portId: string } | null;
          }>;
        }>;
      };
      const position = (id: string) => {
        const component = stored.components?.find((item) => item.id === id);
        return [component?.x, component?.y];
      };
      expect(position('breadboard-1')).toEqual([350, 110]);
      expect(position('led-free')).toEqual([364, 82]);
      expect(storedHoleOccupant(stored, 'A1')).toEqual({
        componentId: 'led-free',
        portId: 'a',
      });
      expect(storedHoleOccupant(stored, 'A3')).toEqual({
        componentId: 'led-free',
        portId: 'k',
      });
    });
  });
});

describe('Trascinamento breadboard con componenti solo collegati via filo', () => {
  it('lascia fermi i componenti non innestati e le pieghe, allungando i fili', async () => {
    const circuitProject = {
      name: 'Circuito breadboard',
      hardware: 'ESP8266',
      firmwareVersion: '1.0.0',
      language: 'c',
      code: C_CODE,
      components: [
        { id: 'board-1', kind: 'board', x: 30, y: 70, rotation: 0, label: 'ESP8266', hardware: 'ESP8266', properties: {} },
        { id: 'breadboard-1', kind: 'breadboard', x: 300, y: 70, rotation: 0, label: 'Breadboard', properties: { breadboardColor: 'white', rows: 10, columns: 30, orientation: 'horizontal', showLabels: true } },
        { id: 'resistor-1', kind: 'resistor', x: 850, y: 180, rotation: 0, label: '220 Ω', properties: { resistanceOhm: 220 } },
        { id: 'led-1', kind: 'led', x: 1040, y: 160, rotation: 0, label: 'LED', properties: { color: 'red' } },
        { id: 'button-1', kind: 'pushbutton', x: 520, y: 430, rotation: 0, label: 'Pulsante', pressed: false, properties: { color: 'red', contactType: 'NO' } },
      ],
      wires: [
        { id: 'wire-board-res', from: { componentId: 'board-1', portId: '3V3' }, to: { componentId: 'resistor-1', portId: 'p1' }, color: '#dc2626', bends: [{ id: 'b-external', x: 120, y: 40 }] },
        { id: 'wire-res-bb', from: { componentId: 'resistor-1', portId: 'p2' }, to: { componentId: 'breadboard-1', portId: 'A1' }, color: '#f59e0b', bends: [{ id: 'b-internal', x: 700, y: 200 }] },
        { id: 'wire-bb-led', from: { componentId: 'breadboard-1', portId: 'B1' }, to: { componentId: 'led-1', portId: 'a' }, color: '#0b5cad' },
        { id: 'wire-bb-btn', from: { componentId: 'breadboard-1', portId: 'C1' }, to: { componentId: 'button-1', portId: 'p1' }, color: '#16a34a' },
        { id: 'wire-btn-board', from: { componentId: 'button-1', portId: 'p2' }, to: { componentId: 'board-1', portId: 'GND1' }, color: '#16a34a' },
      ],
      virtualDeviceId: null,
    };
    window.localStorage.setItem(
      'device-manager.simulator.project.v1',
      JSON.stringify(circuitProject),
    );
    makeFetch();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const svg = container.querySelector('.sim-svg') as SVGSVGElement;
    mockSvgRect(svg);
    const breadboard = container.querySelector(
      '[data-component-id="breadboard-1"]',
    ) as SVGGElement;
    const start = portCentre(container, 'breadboard-1', 'A1');
    fireEvent.pointerDown(breadboard, { button: 0, clientX: start.x, clientY: start.y });
    fireEvent.pointerMove(svg, { clientX: start.x + 100, clientY: start.y + 60 });
    fireEvent.pointerUp(svg);
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        components?: Array<{ id: string; x: number; y: number }>;
        wires?: Array<{ id: string; bends?: Array<{ id: string; x: number; y: number }> }>;
      };
      const position = (id: string) => {
        const component = stored.components?.find((item) => item.id === id);
        return [component?.x, component?.y];
      };
      expect(position('breadboard-1')).toEqual([400, 130]);
      expect(position('resistor-1')).toEqual([850, 180]);
      expect(position('led-1')).toEqual([1040, 160]);
      expect(position('button-1')).toEqual([520, 430]);
      expect(position('board-1')).toEqual([30, 70]);
      const bend = stored.wires
        ?.find((wire) => wire.id === 'wire-res-bb')
        ?.bends?.find((item) => item.id === 'b-internal');
      expect(bend).toMatchObject({ x: 700, y: 200 });
      const externalBend = stored.wires
        ?.find((wire) => wire.id === 'wire-board-res')
        ?.bends?.find((bendItem) => bendItem.id === 'b-external');
      expect(externalBend).toMatchObject({ x: 120, y: 40 });
    });
    expect(
      container
        .querySelector('[data-component-id="resistor-1"]')
        ?.getAttribute('transform'),
    ).toContain('translate(850 180)');
    expect(
      container
        .querySelector('[data-component-id="breadboard-1"]')
        ?.getAttribute('transform'),
    ).toContain('translate(400 130)');
  });
});


describe('SimulatorPage creazione virtual device da anagrafica', () => {
  it('mostra i campi del dispositivo e crea con codice personalizzato aggiornando il riepilogo', async () => {
    const { fetchMock } = makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const panel = screen
      .getByRole('heading', { name: 'Virtual device' })
      .closest('section') as HTMLElement;
    expect(within(panel).queryByLabelText('Virtual device del progetto')).not.toBeInTheDocument();
    expect(within(panel).getByLabelText('Nome dispositivo')).toHaveValue('Progetto simulatore');
    expect(
      (within(panel).getByLabelText('Codice dispositivo') as HTMLInputElement).value,
    ).toMatch(/^sim-[0-9a-f]{12}$/);
    expect(within(panel).getByLabelText('Hardware')).toHaveValue('ESP8266');
    expect(within(panel).getByLabelText('Firmware')).toHaveValue('1.0.0');
    expect(within(panel).getByLabelText('Codice firmware')).toHaveValue('ESP826');
    expect(within(panel).getByLabelText('Tipo')).toHaveValue('Virtuale');

    await user.clear(within(panel).getByLabelText('Nome dispositivo'));
    await user.type(within(panel).getByLabelText('Nome dispositivo'), 'Serra virtuale');
    const codeField = within(panel).getByLabelText('Codice dispositivo') as HTMLInputElement;
    await user.clear(codeField);
    await user.type(codeField, 'serra-virt-01');
    await user.click(within(panel).getByRole('button', { name: 'Crea dispositivo virtuale' }));

    expect(await within(panel).findByText('Codice dispositivo')).toBeInTheDocument();
    expect(within(panel).getByText('serra-virt-01')).toBeInTheDocument();
    expect(within(panel).getByText('Virtuale')).toBeInTheDocument();
    expect(within(panel).getByText('ESP826')).toBeInTheDocument();
    await openVirtualActions(user, panel);
    expect(screen.getByRole('menuitem', { name: 'Apri in Dispositivi' })).toHaveAttribute(
      'href',
      `/devices/${DEVICE_ID}`,
    );
    await user.keyboard('{Escape}');
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith('/api/v1/simulator/devices') && init?.method === 'POST',
    );
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      name: 'Serra virtuale',
      hardware_uid: 'serra-virt-01',
      hardware: 'ESP8266',
      firmware_version: '1.0.0',
    });
  });

  it('valida i campi inline e mostra il conflitto codice del server senza creare righe', async () => {
    const { fetchMock } = makeFetch({
      promoteFailure: {
        status: 409,
        code: 'device_code_conflict',
        detail: 'Esiste già un dispositivo con questo codice.',
      },
    });
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const panel = screen
      .getByRole('heading', { name: 'Virtual device' })
      .closest('section') as HTMLElement;
    const nameInput = within(panel).getByLabelText('Nome dispositivo');
    await user.clear(nameInput);
    const codeInput = within(panel).getByLabelText('Codice dispositivo');
    await user.clear(codeInput);
    await user.type(codeInput, 'short');
    await user.click(within(panel).getByRole('button', { name: 'Crea dispositivo virtuale' }));
    expect(
      within(panel).getByText(
        'Il codice dispositivo deve avere 8–64 caratteri tra lettere, numeri, - e _.',
      ),
    ).toBeInTheDocument();
    expect(
      within(panel).getByText('Il nome dispositivo deve avere tra 1 e 128 caratteri.'),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).endsWith('/api/v1/simulator/devices') && init?.method === 'POST',
      ),
    ).toBe(false);

    await user.type(nameInput, 'Serra');
    await user.clear(codeInput);
    await user.type(codeInput, 'codice-duplicato');
    await user.click(within(panel).getByRole('button', { name: 'Crea dispositivo virtuale' }));
    expect(
      await within(panel).findByText('Esiste già un dispositivo con questo codice.'),
    ).toBeInTheDocument();
    expect(within(panel).getByLabelText('Codice dispositivo')).toBeInTheDocument();
    expect(within(panel).queryByText('Codice dispositivo', { selector: 'dt' })).not.toBeInTheDocument();
  });

  it('carica il progetto da /simulator?virtual=..., sgancia e ricrea dopo cambio template', async () => {
    makeFetch({ createDevice: true });
    const user = userEvent.setup();
    renderSimulator([`/simulator?virtual=${SIM_DEVICE_ID}`]);
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const panel = screen
      .getByRole('heading', { name: 'Virtual device' })
      .closest('section') as HTMLElement;
    expect(await within(panel).findByText('sim-abc123')).toBeInTheDocument();
    expect(within(panel).getByText('Nome dispositivo')).toBeInTheDocument();
    expect(within(panel).getByText('ESP826')).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: 'Crea dispositivo virtuale' })).not.toBeInTheDocument();

    await openVirtualActions(user, panel);
    await user.click(screen.getByRole('menuitem', { name: 'Sgancia dal progetto' }));
    expect(
      await within(panel).findByRole('button', { name: 'Crea dispositivo virtuale' }),
    ).toBeInTheDocument();
    expect(
      within(panel).getByText(/Sganciato|sganciato dal progetto/),
    ).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText('Template firmware'), 'RPI_PICO:1.0.0');
    expect(within(panel).getByLabelText('Hardware')).toHaveValue('RPI_PICO');
    expect(within(panel).getByLabelText('Codice firmware')).toHaveValue('RPICO1');
  });

  it('in FlashWizard senza dispositivo collegato usa il modulo di creazione, senza dropdown globale', async () => {
    const { fetchMock } = makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    await user.click(screen.getByRole('button', { name: 'Flash' }));
    const dialog = screen.getByRole('dialog', { name: 'Flash firmware' });
    await user.click(within(dialog).getByRole('button', { name: 'Avanti' }));
    await user.click(within(dialog).getByRole('button', { name: 'Compila firmware' }));
    await within(dialog).findByText('Compilazione riuscita.');
    await user.click(within(dialog).getByRole('button', { name: 'Avanti' }));
    expect(within(dialog).queryByLabelText('Virtual device')).not.toBeInTheDocument();
    expect(within(dialog).queryByLabelText('Usa un virtual device esistente')).not.toBeInTheDocument();
    expect(within(dialog).getByLabelText('Nome dispositivo')).toHaveValue('Progetto simulatore');
    expect(
      (within(dialog).getByLabelText('Codice dispositivo') as HTMLInputElement).value,
    ).toMatch(/^sim-[0-9a-f]{12}$/);
    expect(within(dialog).getByLabelText('Hardware')).toHaveValue('ESP8266');
    expect(within(dialog).getByLabelText('Firmware')).toHaveValue('1.0.0');
    expect(within(dialog).getByLabelText('Codice firmware')).toHaveValue('ESP826');
    expect(within(dialog).getByLabelText('Tipo')).toHaveValue('Virtuale');
    await user.click(within(dialog).getByRole('button', { name: 'Crea e continua' }));
    expect(
      await within(dialog).findByRole('heading', { name: 'Flash sul virtual device' }),
    ).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith('/api/v1/simulator/devices') && init?.method === 'POST',
    );
    expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
      name: 'Progetto simulatore',
      hardware_uid: expect.stringMatching(/^sim-[0-9a-f]{12}$/),
    });
  });

  it('in FlashWizard con dispositivo collegato mostra il riepilogo e non un dropdown', async () => {
    makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const panel = screen
      .getByRole('heading', { name: 'Virtual device' })
      .closest('section') as HTMLElement;
    await user.click(within(panel).getByRole('button', { name: 'Crea dispositivo virtuale' }));
    expect(await within(panel).findByText(/^sim-[0-9a-f]{12}$/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Flash' }));
    const dialog = screen.getByRole('dialog', { name: 'Flash firmware' });
    await user.click(within(dialog).getByRole('button', { name: 'Avanti' }));
    await user.click(within(dialog).getByRole('button', { name: 'Compila firmware' }));
    await within(dialog).findByText('Compilazione riuscita.');
    await user.click(within(dialog).getByRole('button', { name: 'Avanti' }));
    expect(within(dialog).getByText(/^sim-[0-9a-f]{12}$/)).toBeInTheDocument();
    expect(within(dialog).queryByLabelText('Virtual device')).not.toBeInTheDocument();
    expect(within(dialog).queryByLabelText('Nome dispositivo')).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Avanti' }));
    expect(
      within(dialog).getByRole('heading', { name: 'Flash sul virtual device' }),
    ).toBeInTheDocument();
  });
});


describe('RobotFile YAML editor nel simulatore', () => {
  async function openRobotfileTab() {
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    await user.click(screen.getByRole('tab', { name: 'robotfile.h' }));
    const editor = screen.getByLabelText('RobotFile YAML') as HTMLTextAreaElement;
    return { user, editor };
  }

  function storedProjectFiles(): Record<string, string> {
    const stored = JSON.parse(
      window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
    ) as { files?: Record<string, string>; code?: string };
    return { ...(stored.files || {}), __code: stored.code || '' };
  }

  it('mostra YAML formattato con gutter, stato e anteprima C invece della stringa statica', async () => {
    makeFetch();
    const { editor } = await openRobotfileTab();
    expect(editor.value).toMatch(/^robotfile: "1"\nname: sim-esp8266\n/);
    expect(editor.value).toContain('channels:\n  - name: telemetry\n    direction: uplink');
    expect(editor.value).not.toContain('static const char ROBOTFILE_YAML[]');
    expect(screen.getByText('YAML valido')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Formatta' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Esporta RobotFile YAML' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Importa RobotFile YAML' })).toBeInTheDocument();
    expect(screen.getByLabelText('Scegli file RobotFile YAML da importare')).toBeInTheDocument();
    expect(screen.getByText(/YAML v1 · indentazione 2 spazi/)).toBeInTheDocument();
    expect(screen.getByText(/\d+ righe · \d+ byte/)).toBeInTheDocument();
    const summary = screen.getByText(
      'Codice C generato in robotfile.h (static const char ROBOTFILE_YAML[])',
    );
    await userEvent.setup().click(summary);
    const preview = screen.getByLabelText('Codice C generato in robotfile.h');
    expect(preview.textContent).toContain('static const char ROBOTFILE_YAML[] = "');
    expect(preview.textContent).toContain('robotfile: \\"1\\"\\nname: sim-esp8266');
  });

  it('a modifica YAML valida rigenera robotfile.h e il sorgente compilato', async () => {
    const { fetchMock } = makeFetch();
    const { user, editor } = await openRobotfileTab();
    fireEvent.change(editor, {
      target: {
        value: editor.value.replace('heartbeat_interval_s: 30', 'heartbeat_interval_s: 45'),
      },
    });
    expect(await screen.findByText('YAML valido')).toBeInTheDocument();
    await waitFor(() => {
      const files = storedProjectFiles();
      expect(files['robotfile.h']).toContain(
        'heartbeat_interval_s: 45\\nchannels:',
      );
      expect(files['__code']).toContain('heartbeat_interval_s: 45');
    });
    const preview = screen.getByLabelText('Codice C generato in robotfile.h');
    expect(preview.textContent).toContain('heartbeat_interval_s: 45');
    const compileButtons = screen.getAllByRole('button', { name: 'Compila' });
    await user.click(compileButtons[compileButtons.length - 1]);
    await screen.findByText(/Compilazione riuscita/);
    const compileCall = fetchMock.mock.calls
      .filter(([url]) => String(url).endsWith('/api/v1/simulator/compile'))
      .pop();
    expect(JSON.parse(String(compileCall?.[1]?.body)).code).toContain(
      'heartbeat_interval_s: 45',
    );
  });

  it('YAML invalido blocca Compile, RUN e creazione virtual device mantenendo l’ultima versione valida', async () => {
    const { fetchMock } = makeFetch();
    const { user, editor } = await openRobotfileTab();
    fireEvent.change(editor, {
      target: {
        value: editor.value.replace('heartbeat_interval_s: 30', 'heartbeat_interval_s: 40'),
      },
    });
    await waitFor(() => {
      expect(storedProjectFiles()['robotfile.h']).toContain('heartbeat_interval_s: 40');
    });
    const lastValidHeader = storedProjectFiles()['robotfile.h'];
    const lastValidCode = storedProjectFiles()['__code'];
    const broken = editor.value.replace(
      'heartbeat_interval_s: 40',
      '  heartbeat_interval_s: 40',
    );
    fireEvent.change(editor, { target: { value: broken } });
    expect(await screen.findByText(/YAML non valido · riga/)).toBeInTheDocument();
    const alert = screen.getByRole('alert');
    expect(alert.textContent).toContain('robotfile.h resta all’ultima versione valida.');
    expect(storedProjectFiles()['robotfile.h']).toBe(lastValidHeader);
    expect(storedProjectFiles()['__code']).toBe(lastValidCode);
    expect(screen.getByRole('button', { name: /RUN: avvia/ })).toBeDisabled();

    const compileCallsBefore = fetchMock.mock.calls.filter(([url]) =>
      String(url).endsWith('/api/v1/simulator/compile'),
    ).length;
    const compileButtons = screen.getAllByRole('button', { name: 'Compila' });
    await user.click(compileButtons[compileButtons.length - 1]);
    await waitFor(() => {
      expect(document.activeElement?.id).toBe('sim-yaml-error');
    });
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/api/v1/simulator/compile')),
    ).toHaveLength(compileCallsBefore);

    const devicePanel = screen
      .getByRole('heading', { name: 'Virtual device' })
      .closest('section') as HTMLElement;
    await user.click(
      within(devicePanel).getByRole('button', { name: 'Crea dispositivo virtuale' }),
    );
    expect(
      await within(devicePanel).findByText(/Correggi l’errore YAML del RobotFile/),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).endsWith('/api/v1/simulator/devices') && init?.method === 'POST',
      ),
    ).toBe(false);

    fireEvent.change(editor, {
      target: {
        value: broken.replace('  heartbeat_interval_s: 40', 'heartbeat_interval_s: 41'),
      },
    });
    await waitFor(() => {
      expect(screen.queryByText(/YAML non valido · riga/)).not.toBeInTheDocument();
    });
    expect(storedProjectFiles()['robotfile.h']).toContain('heartbeat_interval_s: 41');
    expect(screen.getByRole('button', { name: /RUN: avvia/ })).not.toBeDisabled();
  });

  it('Formatta normalizza il testo, Importa valida e sostituisce solo se valido, Esporta scarica robotfile.yaml', async () => {
    makeFetch();
    const { user, editor } = await openRobotfileTab();
    const original = editor.value;

    fireEvent.change(editor, {
      target: {
        value: original.replace('robotfile: "1"', 'robotfile:\t"1"   ') + '   ',
      },
    });
    expect(await screen.findByText(/Usa spazi/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Formatta' }));
    await waitFor(() => {
      expect(screen.queryByText(/Usa spazi/)).not.toBeInTheDocument();
    });
    expect(editor.value).toBe(original);
    expect(screen.getByText('YAML formattato')).toBeInTheDocument();

    const input = screen.getByLabelText('Scegli file RobotFile YAML da importare');
    const importedText = original.replace('name: sim-esp8266', 'name: da-vscode');
    const validFile = new File([importedText], 'da-vscode.yaml', { type: 'text/yaml' });
    await user.upload(input, validFile);
    expect(
      await screen.findByText(
        'RobotFile importato: da-vscode.yaml · YAML valido · robotfile.h aggiornato.',
      ),
    ).toBeInTheDocument();
    expect(editor.value).toContain('name: da-vscode');
    expect(screen.getByText('YAML valido')).toBeInTheDocument();
    await waitFor(() => {
      expect(storedProjectFiles()['robotfile.h']).toContain('name: da-vscode');
    });
    const importedHeader = storedProjectFiles()['robotfile.h'];

    const invalidFile = new File(
      [original.replace('hardware: ESP8266\n', '')],
      'rotto.yaml',
      { type: 'text/yaml' },
    );
    await user.upload(input, invalidFile);
    expect(
      await screen.findByText(/Import non riuscito \(rotto\.yaml\) · riga/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Il RobotFile corrente non è stato modificato/)).toBeInTheDocument();
    expect(screen.getByText('Import non riuscito: File non valido')).toBeInTheDocument();
    expect(editor.value).toContain('name: da-vscode');
    expect(storedProjectFiles()['robotfile.h']).toBe(importedHeader);

    const tooBig = new File(['#'.repeat(64 * 1024 + 1)], 'grande.yaml', {
      type: 'text/yaml',
    });
    await user.upload(input, tooBig);
    expect(
      await screen.findByText('Import non riuscito: il file supera il limite di 64 KiB.'),
    ).toBeInTheDocument();
    expect(editor.value).toContain('name: da-vscode');
    expect(storedProjectFiles()['robotfile.h']).toBe(importedHeader);

    const createObjectURL = vi.fn((_blob: Blob) => 'blob:robotfile');
    Object.defineProperty(URL, 'createObjectURL', {
      value: createObjectURL,
      configurable: true,
    });
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, 'revokeObjectURL', {
      value: revokeObjectURL,
      configurable: true,
    });
    const downloadedAnchors: HTMLAnchorElement[] = [];
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(function (this: HTMLAnchorElement) {
        downloadedAnchors.push(this);
      });
    await user.click(screen.getByRole('button', { name: 'Esporta RobotFile YAML' }));
    expect(clickSpy).toHaveBeenCalled();
    expect(downloadedAnchors[0].download).toBe('robotfile.yaml');
    expect(createObjectURL).toHaveBeenCalled();
    const blob = createObjectURL.mock.calls[0][0];
    expect(blob.type).toBe('text/yaml;charset=utf-8');
    expect(await blob.text()).toBe(editor.value.endsWith('\n') ? editor.value : `${editor.value}\n`);
    expect(
      await screen.findByText('RobotFile esportato: robotfile.yaml'),
    ).toBeInTheDocument();
    expect(screen.getByText(/Apri il file in VS Code/)).toBeInTheDocument();
    clickSpy.mockRestore();
  });

  it('cambiando tab conserva il buffer YAML anche se invalido e Tab/Ctrl+S funzionano', async () => {
    makeFetch();
    const { user, editor } = await openRobotfileTab();
    const original = editor.value;
    await user.click(editor);
    const lineEnd = editor.value.indexOf('heartbeat_interval_s: 30') + 'heartbeat_interval_s: 30'.length;
    editor.setSelectionRange(lineEnd, lineEnd);
    await user.keyboard('{Tab}');
    expect(editor.value).toContain('heartbeat_interval_s: 30  \n');
    await user.keyboard('{Control>}s{/Control}');
    expect(await screen.findByText('RobotFile salvato')).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'main.c' }));
    expect(screen.getByLabelText('Contenuto file firmware')).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'robotfile.h' }));
    expect((screen.getByLabelText('RobotFile YAML') as HTMLTextAreaElement).value).toContain(
      'heartbeat_interval_s: 30  ',
    );
    expect(original).toContain('heartbeat_interval_s');
  });
});


describe('Componenti innestati nella breadboard', () => {
  it('mostra lo starter montato nella breadboard, sgancia e ripristina con Carica esempio', async () => {
    makeFetch();
    const user = userEvent.setup();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    const resistor = container.querySelector('[data-component-id="resistor-1"]') as SVGGElement;
    const button = container.querySelector('[data-component-id="button-1"]') as SVGGElement;
    const led = container.querySelector('[data-component-id="led-1"]') as SVGGElement;
    expect(resistor).toHaveAttribute('data-seated', 'true');
    expect(button).toHaveAttribute('data-seated', 'true');
    expect(led).toHaveAttribute('data-seated', 'true');
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        components?: Array<{
          id: string;
          holes?: Array<{ id: string; occupant: { componentId: string; portId: string } | null }>;
        }>;
      };
      const breadboard = stored.components?.find((item) => item.id === 'breadboard-1');
      expect(breadboard?.holes?.find((hole) => hole.id === 'C4')?.occupant).toEqual({
        componentId: 'resistor-1',
        portId: 'p1',
      });
      expect(breadboard?.holes?.find((hole) => hole.id === 'C14')?.occupant).toEqual({
        componentId: 'button-1',
        portId: 'p1',
      });
      expect(breadboard?.holes?.find((hole) => hole.id === 'C20')?.occupant).toEqual({
        componentId: 'led-1',
        portId: 'a',
      });
    });

    fireEvent.click(resistor);
    const inspector = screen.getByRole('complementary', { name: 'Proprietà widget' });
    expect(
      within(inspector).getByText('Innestato su breadboard · fori C4, C11'),
    ).toBeInTheDocument();
    await user.click(
      within(inspector).getByRole('button', { name: 'Sgancia dalla breadboard' }),
    );
    expect(
      within(inspector).getByText('Non innestato sulla breadboard'),
    ).toBeInTheDocument();
    expect(resistor).not.toHaveAttribute('data-seated');
    expect(
      within(inspector).queryByRole('button', { name: 'Sgancia dalla breadboard' }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Carica esempio' }));
    expect(
      container.querySelector('[data-component-id="resistor-1"]'),
    ).toHaveAttribute('data-seated', 'true');
    fireEvent.click(container.querySelector('[data-component-id="resistor-1"]') as SVGGElement);
    expect(
      within(screen.getByRole('complementary', { name: 'Proprietà widget' })).getByText(
        'Innestato su breadboard · fori C4, C11',
      ),
    ).toBeInTheDocument();
  });

  it('migra automaticamente il vecchio starter compatto salvato nella breadboard', async () => {
    const oldStarter = {
      name: 'Progetto simulatore',
      hardware: 'ESP8266',
      firmwareVersion: '1.0.0',
      language: 'c',
      code: C_CODE,
      components: [
        { id: 'board-1', kind: 'board', x: 32, y: 112, rotation: 0, label: 'ESP8266', hardware: 'ESP8266', properties: {} },
        {
          id: 'breadboard-1',
          kind: 'breadboard',
          x: 336,
          y: 300,
          rotation: 0,
          label: 'Breadboard',
          properties: {
            breadboardColor: 'white',
            rows: 10,
            columns: 30,
            orientation: 'horizontal',
            showLabels: true,
          },
        },
        { id: 'resistor-1', kind: 'resistor', x: 344, y: 124, rotation: 0, label: '220 Ω', properties: { resistanceOhm: 220 } },
        { id: 'led-1', kind: 'led', x: 632, y: 92, rotation: 0, label: 'LED', properties: { color: 'red' } },
        { id: 'button-1', kind: 'pushbutton', x: 496, y: 100, rotation: 0, label: 'Pulsante', pressed: false, properties: { color: 'red', contactType: 'NO' } },
      ],
      wires: [
        { id: 'wire-1', from: { componentId: 'board-1', portId: '3V3_2' }, to: { componentId: 'resistor-1', portId: 'p1' }, color: '#dc2626' },
        { id: 'wire-2', from: { componentId: 'resistor-1', portId: 'p2' }, to: { componentId: 'button-1', portId: 'p1' }, color: '#f59e0b' },
        { id: 'wire-3', from: { componentId: 'button-1', portId: 'p2' }, to: { componentId: 'led-1', portId: 'a' }, color: '#0b5cad' },
        { id: 'wire-4', from: { componentId: 'led-1', portId: 'k' }, to: { componentId: 'breadboard-1', portId: 'T-15' }, color: '#16a34a' },
        { id: 'wire-5', from: { componentId: 'breadboard-1', portId: 'T-1' }, to: { componentId: 'board-1', portId: 'GND3' }, color: '#16a34a' },
      ],
      virtualDeviceId: null,
      files: undefined,
    };
    window.localStorage.setItem(
      'device-manager.simulator.project.v1',
      JSON.stringify(oldStarter),
    );
    makeFetch();
    const { container } = renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });
    expect(
      container.querySelector('[data-component-id="resistor-1"]'),
    ).toHaveAttribute('data-seated', 'true');
    expect(container.querySelector('[data-component-id="button-1"]')).toHaveAttribute(
      'data-seated',
      'true',
    );
    expect(container.querySelector('[data-component-id="led-1"]')).toHaveAttribute(
      'data-seated',
      'true',
    );
    await waitFor(() => {
      const stored = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        components?: Array<{
          id: string;
          x?: number;
          y?: number;
          holes?: Array<{ id: string; occupant: { componentId: string; portId: string } | null }>;
        }>;
      };
      expect(stored.components?.find((item) => item.id === 'resistor-1')).toMatchObject({
        x: 415,
        y: 366,
      });
      const breadboard = stored.components?.find((item) => item.id === 'breadboard-1');
      expect(breadboard?.holes?.find((hole) => hole.id === 'C4')?.occupant).toEqual({
        componentId: 'resistor-1',
        portId: 'p1',
      });
    });
  });
});


describe('Flash secondario, export/import progetto per VS Code', () => {
  it('mostra Flash secondario e gestisce export ZIP e import progetto modificato', async () => {
    const { projectPackageRequests } = makeFetch();
    const user = userEvent.setup();
    renderSimulator();
    await screen.findByRole('heading', { name: 'Simulatore di circuiti' });

    const flash = screen.getByRole('button', { name: 'Flash' });
    expect(flash).toHaveClass('secondary');
    expect(flash).not.toHaveClass('primary');
    expect(flash).toHaveAttribute(
      'title',
      'Flash virtuale: installa il firmware sul dispositivo virtuale',
    );
    const exportButton = screen.getByRole('button', { name: 'Esporta progetto' });
    const importButton = screen.getByRole('button', { name: 'Importa progetto' });
    expect(exportButton).toBeInTheDocument();
    expect(importButton).toBeInTheDocument();
    expect(screen.getByLabelText('Scegli file progetto da importare')).toHaveAttribute(
      'accept',
      '.zip,.json,application/zip,application/json',
    );

    const storedProject = () =>
      JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      ) as {
        name: string;
        hardware: string;
        firmwareVersion: string;
        language: 'c';
        code: string;
        components: Array<Record<string, unknown>>;
        wires: Array<Record<string, unknown>>;
        files: Record<string, string>;
        virtualDeviceId: string | null;
      };
    await waitFor(() => {
      expect(storedProject().files?.['main.c']).toContain('int main');
    });
    const stored = storedProject();

    const createObjectURL = vi.fn((_blob: Blob) => 'blob:project');
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, 'createObjectURL', {
      value: createObjectURL,
      configurable: true,
    });
    Object.defineProperty(URL, 'revokeObjectURL', {
      value: revokeObjectURL,
      configurable: true,
    });
    const downloadedAnchors: HTMLAnchorElement[] = [];
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(function (this: HTMLAnchorElement) {
        downloadedAnchors.push(this);
      });
    await user.click(exportButton);
    expect(
      await screen.findByText(
        'Progetto esportato: progetto-progetto-simulatore.zip · stesso pacchetto del Boilerplate firmware · apri la cartella in VS Code ed esegui make flash',
      ),
    ).toBeInTheDocument();
    expect(createObjectURL).toHaveBeenCalled();
    expect(downloadedAnchors[0].download).toBe('progetto-progetto-simulatore.zip');
    expect(projectPackageRequests).toHaveLength(1);
    const packageRequest = projectPackageRequests[0];
    expect(packageRequest.headers.get('X-Device-Manager-CSRF')).toBe('1');
    expect(packageRequest.body).toMatchObject({
      name: 'Progetto simulatore',
      hardware: stored.hardware,
      firmware_version: stored.firmwareVersion,
      language: 'c',
    });
    expect((packageRequest.body.files as Record<string, string>)['main.c']).toBe(
      stored.files['main.c'],
    );
    expect(String(packageRequest.body.robotfile_yaml)).toContain('robotfile:');
    const exportedBlob = createObjectURL.mock.calls[0][0];
    expect(exportedBlob.type).toBe('application/zip');
    clickSpy.mockRestore();

    const editedProject = {
      ...stored,
      name: 'Progetto da VS Code',
      files: {
        ...stored.files,
        'main.c': `${stored.files['main.c']}\n/* modifica VS Code */\n`,
        'README.md': '# Note da VS Code\n',
      },
    };
    // Same layout as the server package: root folder, harness, src/ and include/.
    const editedRequest = buildProjectPackageRequest(
      editedProject as unknown as SimulatorProject,
    );
    const encoder = new TextEncoder();
    const root = 'progetto-progetto-da-vs-code/';
    const manifest = {
      format: PROJECT_BUNDLE_FORMAT,
      version: 1,
      generator: 'Device Manager',
      source: 'simulator',
      project: {
        name: editedRequest.payload.name,
        hardware: editedRequest.payload.hardware,
        firmwareVersion: editedRequest.payload.firmware_version,
        language: 'c',
        virtualDeviceId: null,
        components: editedRequest.payload.components,
        wires: editedRequest.payload.wires,
      },
      files: editedRequest.payload.files,
      layout: PROJECT_PACKAGE_LAYOUT,
    };
    const packageBytes = buildStoredZip([
      { name: `${root}AGENTS.md`, data: encoder.encode('# Agents\n') },
      { name: `${root}Makefile`, data: encoder.encode('help:\n') },
      { name: `${root}.docs/project-package.md`, data: encoder.encode('# Package\n') },
      { name: `${root}project.json`, data: encoder.encode(JSON.stringify(manifest)) },
      { name: `${root}robotfile.yaml`, data: encoder.encode(editedRequest.payload.robotfile_yaml) },
      ...Object.entries(editedRequest.payload.files).map(([name, text]) => ({
        name: `${root}${PROJECT_PACKAGE_LAYOUT[name as keyof typeof PROJECT_PACKAGE_LAYOUT]}`,
        data: encoder.encode(text),
      })),
    ]);
    const input = screen.getByLabelText('Scegli file progetto da importare');
    await user.upload(
      input,
      new File([new Uint8Array(packageBytes)], 'progetto-vscode.zip', {
        type: 'application/zip',
      }),
    );
    expect(
      await screen.findByText(
        'Progetto importato: progetto-vscode.zip · 5 file firmware aggiornati.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('Nome progetto')).toHaveValue('Progetto da VS Code');
    expect(
      (screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement).value,
    ).toContain('modifica VS Code');
    await waitFor(() => {
      const persisted = JSON.parse(
        window.localStorage.getItem('device-manager.simulator.project.v1') || '{}',
      );
      expect(persisted.name).toBe('Progetto da VS Code');
      expect(persisted.files['main.c']).toContain('modifica VS Code');
    });

    await user.upload(
      input,
      new File(['non è un progetto'], 'rotto.json', { type: 'application/json' }),
    );
    expect(
      await screen.findByText(/Import progetto non riuscito:/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('Nome progetto')).toHaveValue('Progetto da VS Code');
    expect(
      (screen.getByLabelText('Contenuto file firmware') as HTMLTextAreaElement).value,
    ).toContain('modifica VS Code');
  });
});
