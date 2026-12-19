import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { formatDate } from '../lib/format';
import { DevicePage } from './DevicePage';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const DEVICE_ID = '11111111-1111-4111-8111-111111111111';
const ISSUED_AT = '2026-12-17T10:00:00Z';
const SENT_AT = '2026-12-17T10:00:05Z';
const COMPLETED_AT = '2026-12-17T10:00:07Z';

describe('DevicePage command history', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('maps Creato/Inviato/Completato to issued_at/sent_at/completed_at', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
        return Promise.resolve(
          jsonResponse({
            id: DEVICE_ID,
            hardware_uid: 'fake-ui-0001',
            name: 'Serra',
            hardware: 'esp32',
            firmware_version: '1.0.0',
            status: 'active',
            online: true,
            state: 'online',
            last_seen_at: SENT_AT,
            last_heartbeat_at: SENT_AT,
            enrolled_at: ISSUED_AT,
            updated_at: SENT_AT,
            active_descriptor_id: null,
            descriptor_version: null,
            active_descriptor: null,
            last_command: null,
          }),
        );
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/commands`)) {
        return Promise.resolve(
          jsonResponse({
            items: [
              {
                id: '33333333-3333-4333-8333-333333333333',
                device_id: DEVICE_ID,
                descriptor_id: null,
                name: 'set_relay',
                params: { on: true },
                status: 'succeeded',
                issued_by: 'operator',
                issued_at: ISSUED_AT,
                sent_at: SENT_AT,
                acked_at: SENT_AT,
                completed_at: COMPLETED_AT,
                expires_at: COMPLETED_AT,
                result: { ok: true },
                error: null,
                attempts: 1,
                late_result: null,
                late_result_at: null,
              },
            ],
            total: 1,
            limit: 20,
            offset: 0,
          }),
        );
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/messages`)) {
        return Promise.resolve(
          jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }),
        );
      }
      return Promise.resolve(jsonResponse({ detail: 'not found', code: 'http_404' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_ID}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );

    const historyHeading = await screen.findByRole('heading', { name: 'Cronologia comandi' });
    const section = historyHeading.closest('section');
    expect(section).not.toBeNull();
    const row = await within(section as HTMLElement).findByRole('row', { name: /set_relay/ });
    const cells = within(row).getAllByRole('cell');
    expect(cells).toHaveLength(5);
    expect(cells[2]).toHaveTextContent(formatDate(ISSUED_AT));
    expect(cells[3]).toHaveTextContent(formatDate(SENT_AT));
    expect(cells[4]).toHaveTextContent(formatDate(COMPLETED_AT));
  });
});

async function openDeviceActions(user: ReturnType<typeof userEvent.setup>, name: string) {
  await user.click(screen.getByRole('button', { name: `Azioni dispositivo ${name}` }));
  return screen.getByRole('menu', { name: `Azioni per ${name}` });
}

describe('DevicePage status change', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('asks for inline confirmation before disabling and warns about disabled commands', async () => {
    const device = {
      id: DEVICE_ID,
      hardware_uid: 'fake-ui-0001',
      name: 'Serra',
      hardware: 'esp32',
      firmware_version: '1.0.0',
      status: 'active',
      online: true,
      state: 'online',
      last_seen_at: SENT_AT,
      last_heartbeat_at: SENT_AT,
      enrolled_at: ISSUED_AT,
      updated_at: SENT_AT,
      active_descriptor_id: null,
      descriptor_version: null,
      active_descriptor: null,
      last_command: null,
    };
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`) && init?.method === 'PATCH') {
        return Promise.resolve(jsonResponse({ ...device, status: 'disabled', state: 'disabled' }));
      }
      if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
        return Promise.resolve(jsonResponse(device));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/commands`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/messages`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_ID}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'Serra' })).toBeInTheDocument();
    await openDeviceActions(user, 'Serra');
    await user.click(screen.getByRole('menuitem', { name: 'Disabilita' }));
    expect(
      screen.getByRole('alertdialog', { name: 'Disabilitare questo dispositivo?' }),
    ).toBeInTheDocument();
    expect(fetchMock.mock.calls.some((call) => call[1]?.method === 'PATCH')).toBe(false);

    await user.click(screen.getByRole('button', { name: 'Conferma disabilitazione' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    const patchCall = fetchMock.mock.calls.find((call) => call[1]?.method === 'PATCH');
    expect(patchCall).toBeDefined();
    const [url, init] = patchCall as [string, RequestInit];
    expect(url).toContain(`/api/v1/devices/${DEVICE_ID}`);
    expect(JSON.parse(String(init.body))).toEqual({ status: 'disabled' });
    expect((init.headers as Headers).get('X-Device-Manager-CSRF')).toBe('1');
    expect(
      await screen.findByText('I nuovi comandi verranno rifiutati finché non viene abilitato dal registry.'),
    ).toBeInTheDocument();
  });
});


describe('DevicePage message details', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows compact summaries and expands full payloads on demand', async () => {
    const device = {
      id: DEVICE_ID,
      hardware_uid: 'fake-ui-0001',
      name: 'Serra',
      hardware: 'esp32',
      firmware_version: '1.0.0',
      status: 'active',
      online: true,
      state: 'online',
      last_seen_at: SENT_AT,
      last_heartbeat_at: SENT_AT,
      enrolled_at: ISSUED_AT,
      updated_at: SENT_AT,
      active_descriptor_id: null,
      descriptor_version: null,
      active_descriptor: null,
      last_command: null,
    };
    const messages = [
      {
        id: 1,
        message_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        device_id: DEVICE_ID,
        kind: 'heartbeat',
        channel: null,
        topic: null,
        payload: { uptime_s: 0, firmware_version: '1.0.0' },
        received_at: SENT_AT,
        outcome: 'ok',
        error: null,
      },
      {
        id: 2,
        message_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
        device_id: DEVICE_ID,
        kind: 'enroll',
        channel: null,
        topic: null,
        payload: {
          hardware_uid: 'fake-deploy-001',
          robotfile: { robotfile: '1', name: 'greenhouse-thermostat', version: '1.0.0' },
        },
        received_at: ISSUED_AT,
        outcome: 'ok',
        error: null,
      },
      {
        id: 3,
        message_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
        device_id: DEVICE_ID,
        kind: 'channel_data',
        channel: 'telemetry',
        topic: null,
        payload: { temperature: 21.5, relay_on: false },
        received_at: COMPLETED_AT,
        outcome: 'rejected',
        error: 'field temperature out of range',
      },
    ];
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
        return Promise.resolve(jsonResponse(device));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/commands`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/messages`)) {
        return Promise.resolve(
          jsonResponse({ items: messages, total: messages.length, limit: 20, offset: 0 }),
        );
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_ID}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );

    const messagesHeading = await screen.findByRole('heading', { name: 'Messaggi recenti' });
    const section = messagesHeading.closest('section') as HTMLElement;
    expect(await within(section).findByText('uptime 0 s · firmware 1.0.0')).toBeInTheDocument();
    expect(
      within(section).getByText('fake-deploy-001 · greenhouse-thermostat'),
    ).toBeInTheDocument();

    const enrollPreview = within(section).getByText('fake-deploy-001 · greenhouse-thermostat');
    expect(enrollPreview).toHaveClass('message-preview');
    expect(enrollPreview).not.toHaveTextContent('robotfile');
    const enrollDetails = enrollPreview.closest('details') as HTMLDetailsElement;
    expect(enrollDetails).not.toBeNull();
    expect(enrollDetails.open).toBe(false);
    const enrollPayload = enrollDetails.querySelector('.message-payload');
    expect(enrollPayload?.textContent).toContain('\n  "robotfile": {');
    await user.click(within(enrollDetails).getByText('Dettagli'));
    expect(enrollDetails.open).toBe(true);
    expect(
      within(enrollDetails).getByRole('region', { name: /Payload JSON di Registrazione/ }),
    ).toBeInTheDocument();

    const errorPreview = section.querySelector('.message-preview.is-error') as HTMLElement;
    expect(errorPreview).toHaveTextContent('field temperature out of range');
    const errorDetails = errorPreview.closest('details') as HTMLDetailsElement;
    expect(errorDetails.open).toBe(false);
    await user.click(within(errorDetails).getByText('Dettagli'));
    expect(errorDetails.open).toBe(true);
    expect(within(errorDetails).getByRole('region', { name: /Payload JSON di Dati canale/ })).toBeInTheDocument();
    expect(errorDetails.querySelector('.message-payload')).toHaveTextContent('"temperature": 21.5');
    expect(errorDetails.querySelector('.message-error')).toHaveTextContent(
      'field temperature out of range',
    );
  });
});

describe('DevicePage message outcome filter', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('offers only API-supported outcomes and sends the selected one', async () => {
    const device = {
      id: DEVICE_ID,
      hardware_uid: 'fake-ui-0001',
      name: 'Serra',
      hardware: 'esp32',
      firmware_version: '1.0.0',
      status: 'active',
      online: true,
      state: 'online',
      last_seen_at: SENT_AT,
      last_heartbeat_at: SENT_AT,
      enrolled_at: ISSUED_AT,
      updated_at: SENT_AT,
      active_descriptor_id: null,
      descriptor_version: null,
      active_descriptor: null,
      last_command: null,
    };
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
        return Promise.resolve(jsonResponse(device));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/commands`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/messages`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_ID}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'Serra' })).toBeInTheDocument();
    const outcomeSelect = screen.getByLabelText('Esito');
    expect(within(outcomeSelect).queryByRole('option', { name: 'Duplicato' })).not.toBeInTheDocument();
    await user.selectOptions(outcomeSelect, 'ok');
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      expect(urls.some((url) => url.includes('outcome=ok'))).toBe(true);
    });
  });
});

describe('DevicePage RobotFile panel', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows the active RobotFile with download link and lazy content viewer', async () => {
    const descriptorId = '22222222-2222-4222-8222-222222222222';
    const rawRobotfile = `robotfile: "1"\nname: greenhouse-thermostat\ncommands:\n  - name: read_sensor\n`;
    const device = {
      id: DEVICE_ID,
      hardware_uid: 'fake-ui-0001',
      name: 'Serra',
      hardware: 'esp32',
      firmware_version: '1.0.0',
      status: 'active',
      online: true,
      state: 'online',
      last_seen_at: SENT_AT,
      last_heartbeat_at: SENT_AT,
      enrolled_at: ISSUED_AT,
      updated_at: SENT_AT,
      active_descriptor_id: descriptorId,
      descriptor_version: 2,
      active_descriptor: {
        id: descriptorId,
        version: 2,
        schema_version: '1',
        hardware: 'esp32',
        firmware_version: '1.0.0',
        content_hash: 'a'.repeat(64),
        created_at: ISSUED_AT,
        is_active: true,
        parsed: {
          robotfile: '1',
          name: 'greenhouse-thermostat',
          hardware: 'esp32',
          firmware_version: '1.0.0',
          heartbeat_interval_s: 30,
          channels: [],
          commands: [],
        },
      },
      last_command: null,
    };
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
        return Promise.resolve(jsonResponse(device));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/descriptors/${descriptorId}/robotfile`)) {
        return Promise.resolve(
          new Response(rawRobotfile, {
            status: 200,
            headers: { 'Content-Type': 'application/yaml; charset=utf-8' },
          }),
        );
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/commands`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/messages`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_ID}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );

    const heading = await screen.findByRole('heading', { name: 'RobotFile' });
    const panel = heading.closest('section') as HTMLElement;
    expect(within(panel).getByText(/greenhouse-thermostat · versione 2/)).toBeInTheDocument();
    const download = within(panel).getByRole('link', { name: 'Scarica RobotFile' });
    expect(download).toHaveAttribute(
      'href',
      `/api/v1/devices/${DEVICE_ID}/descriptors/${descriptorId}/robotfile`,
    );
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/robotfile'))).toBe(false);

    await user.click(within(panel).getByText('Visualizza contenuto'));
    expect(
      await within(panel).findByRole('region', {
        name: 'Contenuto RobotFile greenhouse-thermostat versione 2',
      }),
    ).toBeInTheDocument();
    expect(
      await within(panel).findByText(/name: greenhouse-thermostat/),
    ).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/robotfile'))).toBe(true);
  });
});
describe('DevicePage RobotFile YAML viewer', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows the stored YAML RobotFile unchanged when expanded', async () => {
    const descriptorId = '22222222-2222-4222-8222-222222222222';
    const rawRobotfile = [
      '# RobotFile YAML',
      'robotfile: "1"',
      'name: greenhouse-thermostat',
      'hardware: esp32',
      'channels: []',
      '',
    ].join('\n');
    const device = {
      id: DEVICE_ID,
      hardware_uid: 'fake-ui-0001',
      name: 'Serra',
      hardware: 'esp32',
      firmware_version: '1.0.0',
      status: 'active',
      online: true,
      state: 'online',
      last_seen_at: SENT_AT,
      last_heartbeat_at: SENT_AT,
      enrolled_at: ISSUED_AT,
      updated_at: SENT_AT,
      active_descriptor_id: descriptorId,
      descriptor_version: 1,
      active_descriptor: {
        id: descriptorId,
        version: 1,
        schema_version: '1',
        hardware: 'esp32',
        firmware_version: '1.0.0',
        content_hash: 'b'.repeat(64),
        created_at: ISSUED_AT,
        is_active: true,
        parsed: {
          robotfile: '1',
          name: 'greenhouse-thermostat',
          hardware: 'esp32',
          firmware_version: '1.0.0',
          heartbeat_interval_s: 30,
          channels: [],
          commands: [],
        },
      },
      last_command: null,
    };
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
        return Promise.resolve(jsonResponse(device));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/descriptors/${descriptorId}/robotfile`)) {
        return Promise.resolve(
          new Response(rawRobotfile, {
            status: 200,
            headers: { 'Content-Type': 'application/yaml; charset=utf-8' },
          }),
        );
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/commands`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_ID}/messages`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_ID}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );
    const heading = await screen.findByRole('heading', { name: 'RobotFile' });
    const panel = heading.closest('section') as HTMLElement;
    await user.click(within(panel).getByText('Visualizza contenuto'));
    const region = await within(panel).findByRole('region', {
      name: /Contenuto RobotFile greenhouse-thermostat versione 1/,
    });
    expect(region.querySelector('pre')?.textContent).toBe(rawRobotfile);
  });
});

describe('DevicePage incompatibility read-only state', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows read-only incompatibility and blocks manual enable', async () => {
    const device = {
      id: DEVICE_ID,
      hardware_uid: 'fake-incompat-01',
      name: 'Serra incompatible',
      hardware: 'ESP32_2018',
      firmware_version: '1.0.0',
      status: 'disabled',
      compatible: false,
      online: false,
      state: 'offline',
      last_seen_at: null,
      last_heartbeat_at: null,
      enrolled_at: ISSUED_AT,
      updated_at: SENT_AT,
      active_descriptor_id: null,
      descriptor_version: null,
      active_descriptor: null,
      last_command: null,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
          return Promise.resolve(jsonResponse(device));
        }
        if (url.includes('/commands') || url.includes('/messages')) {
          return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
        }
        return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
      }),
    );
    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_ID}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: 'Serra incompatible' })).toBeInTheDocument();
    expect(screen.getByText('Non compatibile', { selector: 'dd .badge' })).toBeInTheDocument();
    expect(screen.getAllByText(/Dispositivo non compatibile/).length).toBeGreaterThan(0);
    const user = userEvent.setup();
    await openDeviceActions(user, 'Serra incompatible');
    expect(screen.getByRole('menuitem', { name: 'Abilita' })).toBeDisabled();
  });
});

describe('DevicePage command availability gating', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  const activeDescriptor = {
    id: '22222222-2222-4222-8222-222222222222',
    version: 1,
    schema_version: '1',
    hardware: 'ESP8266',
    firmware_version: '1.0.0',
    content_hash: 'a'.repeat(64),
    created_at: ISSUED_AT,
    is_active: true,
    parsed: {
      robotfile: '1',
      name: 'greenhouse-thermostat',
      hardware: 'ESP8266',
      firmware_version: '1.0.0',
      heartbeat_interval_s: 30,
      channels: [],
      commands: [
        {
          name: 'set_relay',
          description: 'Switch the relay on or off. Timeout: 10s.',
          timeout_s: 10,
          params: [{ name: 'on', type: 'boolean', required: true }],
        },
      ],
    },
  };

  function baseDevice(overrides: Record<string, unknown> = {}) {
    return {
      id: DEVICE_ID,
      hardware_uid: 'fake-gate-0001',
      name: 'Serra gate',
      hardware: 'ESP8266',
      firmware_version: '1.0.0',
      status: 'active',
      compatible: true,
      online: true,
      state: 'online',
      last_seen_at: SENT_AT,
      last_heartbeat_at: SENT_AT,
      enrolled_at: ISSUED_AT,
      updated_at: SENT_AT,
      active_descriptor_id: activeDescriptor.id,
      descriptor_version: 1,
      active_descriptor: activeDescriptor,
      last_command: null,
      ...overrides,
    };
  }

  function renderDevice(device: Record<string, unknown>) {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
          return Promise.resolve(jsonResponse(device));
        }
        if (url.includes('/commands') || url.includes('/messages')) {
          return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
        }
        return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
      }),
    );
    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_ID}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );
  }

  it('blocks the command form for an incompatible device even with a valid descriptor', async () => {
    renderDevice(
      baseDevice({ status: 'disabled', compatible: false, online: false, state: 'offline' }),
    );
    expect(await screen.findByRole('heading', { name: 'Serra gate' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Prepara comando' })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Comando')).not.toBeInTheDocument();
    expect(
      screen.getAllByText(
        /Dispositivo non compatibile: hardware o firmware non sono attivi nel catalogo/,
      ).length,
    ).toBeGreaterThan(0);
    expect(screen.queryByText('Dispositivo disabilitato.')).not.toBeInTheDocument();
  });

  it('blocks the command form for disabled and offline devices with specific reasons', async () => {
    renderDevice(baseDevice({ status: 'disabled', online: false, state: 'offline' }));
    expect(await screen.findByRole('heading', { name: 'Serra gate' })).toBeInTheDocument();
    expect(screen.getByText('Dispositivo disabilitato: abilitalo per poter inviare nuovi comandi.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Prepara comando' })).not.toBeInTheDocument();
  });

  it('renders the boolean parameter as a switch for an available device', async () => {
    renderDevice(baseDevice());
    expect(await screen.findByRole('heading', { name: 'Serra gate' })).toBeInTheDocument();
    expect(screen.getByRole('switch', { name: 'on' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Prepara comando' })).toBeInTheDocument();
    expect(document.querySelector('.checkbox-input')).toBeNull();
  });

  it('blocks the command form when offline with a specific reason', async () => {
    renderDevice(baseDevice({ online: false, state: 'offline' }));
    expect(await screen.findByRole('heading', { name: 'Serra gate' })).toBeInTheDocument();
    expect(
      screen.getByText(
        'Dispositivo offline: i comandi sono bloccati finché il dispositivo non torna online.',
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Prepara comando' })).not.toBeInTheDocument();
  });
});


describe('DevicePage anagrafica virtuale', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('mostra Tipo, Codice dispositivo, Codice firmware e collegamento al simulatore', async () => {
    const simulatorId = '99999999-9999-4999-8999-999999999999';
    const device = {
      id: DEVICE_ID,
      hardware_uid: 'virt-detail-01',
      name: 'Serra virtuale',
      hardware: 'MOCK',
      firmware_version: '1.0.0',
      is_virtual: true,
      firmware_code: 'MOCK01',
      simulator_device_id: simulatorId,
      status: 'active',
      compatible: true,
      online: true,
      state: 'online',
      last_seen_at: SENT_AT,
      last_heartbeat_at: SENT_AT,
      enrolled_at: ISSUED_AT,
      updated_at: SENT_AT,
      active_descriptor_id: null,
      descriptor_version: null,
      active_descriptor: null,
      last_command: null,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
          return Promise.resolve(jsonResponse(device));
        }
        if (url.includes('/commands') || url.includes('/messages')) {
          return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
        }
        return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
      }),
    );
    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_ID}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: 'Serra virtuale' })).toBeInTheDocument();
    expect(screen.getAllByText('Virtuale').length).toBeGreaterThan(0);
    expect(screen.getAllByText('virt-detail-01').length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Codice MOCK01/).length).toBeGreaterThan(0);
    const user = userEvent.setup();
    await openDeviceActions(user, 'Serra virtuale');
    expect(screen.getByRole('menuitem', { name: 'Apri nel simulatore' })).toHaveAttribute(
      'href',
      `/simulator?virtual=${simulatorId}`,
    );
  });

  it('non mostra il collegamento al simulatore per un dispositivo reale', async () => {
    const device = {
      id: DEVICE_ID,
      hardware_uid: 'real-detail-01',
      name: 'Serra reale',
      hardware: 'ESP8266',
      firmware_version: '1.0.0',
      is_virtual: false,
      firmware_code: 'ESP826',
      simulator_device_id: null,
      status: 'active',
      compatible: true,
      online: true,
      state: 'online',
      last_seen_at: SENT_AT,
      last_heartbeat_at: SENT_AT,
      enrolled_at: ISSUED_AT,
      updated_at: SENT_AT,
      active_descriptor_id: null,
      descriptor_version: null,
      active_descriptor: null,
      last_command: null,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
          return Promise.resolve(jsonResponse(device));
        }
        if (url.includes('/commands') || url.includes('/messages')) {
          return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
        }
        return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
      }),
    );
    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_ID}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: 'Serra reale' })).toBeInTheDocument();
    expect(screen.getAllByText('Reale').length).toBeGreaterThan(0);
    const user = userEvent.setup();
    await openDeviceActions(user, 'Serra reale');
    expect(
      screen.queryByRole('menuitem', { name: 'Apri nel simulatore' }),
    ).not.toBeInTheDocument();
  });
});
