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
    await user.click(screen.getByRole('button', { name: 'Disabilita' }));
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
