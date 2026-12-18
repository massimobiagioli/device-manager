import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CommandPage } from './CommandPage';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const COMMAND_ID = '33333333-3333-4333-8333-333333333333';
const DEVICE_ID = '11111111-1111-4111-8111-111111111111';

const DEVICE = {
  id: DEVICE_ID,
  hardware_uid: 'fake-ui-0001',
  name: 'Serra',
  hardware: 'ESP8266',
  firmware_version: '1.0.0',
  status: 'active',
  compatible: true,
  online: true,
  state: 'online',
  last_seen_at: '2026-12-17T10:00:00Z',
  last_heartbeat_at: '2026-12-17T10:00:00Z',
  enrolled_at: '2026-12-17T09:00:00Z',
  updated_at: '2026-12-17T10:00:00Z',
  active_descriptor_id: '22222222-2222-4222-8222-222222222222',
  descriptor_version: 1,
  active_descriptor: { id: '22222222-2222-4222-8222-222222222222', version: 1 },
  last_command: null,
};

const FAILED_COMMAND = {
  id: COMMAND_ID,
  device_id: DEVICE_ID,
  descriptor_id: null,
  name: 'set_led',
  params: { on: true },
  status: 'failed',
  issued_by: 'operator',
  issued_at: '2026-12-17T10:00:00Z',
  sent_at: '2026-12-17T10:00:05Z',
  acked_at: null,
  completed_at: '2026-12-17T10:00:07Z',
  expires_at: '2026-12-17T10:00:10Z',
  result: null,
  error: 'Device failed',
  attempts: 1,
  late_result: null,
  late_result_at: null,
};

describe('CommandPage retry', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows a red failed timeline and asks for confirmation before retrying', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith(`/api/v1/commands/${COMMAND_ID}/retry`) && init?.method === 'POST') {
        return Promise.resolve(
          jsonResponse(
            {
              command_id: '55555555-5555-4555-8555-555555555555',
              status: 'pending',
              expires_at: '2026-12-17T12:00:10Z',
            },
            202,
          ),
        );
      }
      if (url.endsWith(`/api/v1/commands/${COMMAND_ID}`)) {
        return Promise.resolve(jsonResponse(FAILED_COMMAND));
      }
      if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
        return Promise.resolve(jsonResponse(DEVICE));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={[`/commands/${COMMAND_ID}`]}>
        <Routes>
          <Route path="/commands/:id" element={<CommandPage />} />
          <Route path="/devices/:id" element={<div>Device page</div>} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'Comando set_led' })).toBeInTheDocument();
    const failedStep = screen.getByText('Fallito', { selector: 'strong' }).closest('li');
    expect(failedStep).toHaveClass('timeline-failed');
    expect(screen.getByRole('link', { name: 'Invia nuovo comando' })).toHaveClass('button-link');
    expect(screen.getByRole('button', { name: 'Riprova comando' })).toHaveClass('secondary');

    await user.click(screen.getByRole('button', { name: 'Riprova comando' }));
    expect(screen.getByRole('alertdialog', { name: 'Creare un nuovo comando?' })).toBeInTheDocument();
    expect(fetchMock.mock.calls.some((call) => String(call[0]).includes('/retry'))).toBe(false);
    expect(screen.getByRole('button', { name: 'Crea nuovo comando' })).toHaveFocus();

    await user.click(screen.getByRole('button', { name: 'Crea nuovo comando' }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          (call) =>
            String(call[0]).endsWith(`/api/v1/commands/${COMMAND_ID}/retry`) &&
            call[1]?.method === 'POST',
        ),
      ).toBe(true);
    });
  });
});
describe('CommandPage no-parameter command', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('omits the empty parameters block for a command with no params', async () => {
    const command = {
      ...FAILED_COMMAND,
      id: '77777777-7777-4777-8777-777777777777',
      name: 'read_sensor',
      params: {},
      status: 'succeeded',
      error: null,
      completed_at: '2026-12-17T10:00:04Z',
    };
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes(`/api/v1/devices/${DEVICE_ID}`)) {
          return Promise.resolve(jsonResponse(DEVICE));
        }
        return Promise.resolve(jsonResponse(command));
      }),
    );
    render(
      <MemoryRouter initialEntries={['/commands/77777777-7777-4777-8777-777777777777']}>
        <Routes>
          <Route path="/commands/:id" element={<CommandPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: 'Comando read_sensor' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Parametri' })).not.toBeInTheDocument();
  });
});


describe('CommandPage device availability gating', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('hides retry and new-command actions when the device is incompatible', async () => {
    const incompatibleDevice = {
      ...DEVICE,
      status: 'disabled',
      compatible: false,
      online: false,
      state: 'offline',
    };
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith(`/api/v1/commands/${COMMAND_ID}`)) {
          return Promise.resolve(jsonResponse(FAILED_COMMAND));
        }
        if (url.endsWith(`/api/v1/devices/${DEVICE_ID}`)) {
          return Promise.resolve(jsonResponse(incompatibleDevice));
        }
        return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
      }),
    );
    render(
      <MemoryRouter initialEntries={[`/commands/${COMMAND_ID}`]}>
        <Routes>
          <Route path="/commands/:id" element={<CommandPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: 'Comando set_led' })).toBeInTheDocument();
    expect(
      screen.getByText(/Dispositivo non compatibile: hardware o firmware non sono attivi/),
    ).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Invia nuovo comando' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Riprova comando' })).not.toBeInTheDocument();
  });
});
