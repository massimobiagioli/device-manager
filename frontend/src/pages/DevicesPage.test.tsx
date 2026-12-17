import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DevicesPage } from './DevicesPage';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('DevicesPage', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows empty state when no devices exist', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(jsonResponse({ items: [], total: 0, limit: 10, offset: 0 })),
    );
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: 'Nessun dispositivo' })).toBeInTheDocument();
  });

  it('renders devices and filter controls, and sends filters to the API', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({
          items: [
            {
              id: '11111111-1111-4111-8111-111111111111',
              hardware_uid: 'esp32-test-0001',
              name: 'Serra',
              hardware: 'esp32',
              firmware_version: '1.0.0',
              status: 'active',
              online: true,
              state: 'online',
              last_seen_at: '2026-12-17T12:00:00Z',
              last_heartbeat_at: '2026-12-17T12:00:00Z',
              enrolled_at: '2026-12-17T11:00:00Z',
              updated_at: '2026-12-17T12:00:00Z',
              active_descriptor_id: '22222222-2222-4222-8222-222222222222',
              descriptor_version: 1,
            },
          ],
          total: 1,
          limit: 10,
          offset: 0,
        }),
      )
      .mockResolvedValue(
        jsonResponse({ items: [], total: 0, limit: 10, offset: 0 }),
      );
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Serra')).toBeInTheDocument();
    const row = screen.getByRole('row', { name: /Serra/ });
    expect(within(row).getByText('Online')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Stato'), 'disabled');
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      expect(urls.some((url) => url.includes('status=disabled'))).toBe(true);
    });
  });

  it('shows a readable error and a retry button', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(
          {
            title: 'Errore',
            status: 503,
            detail: 'Servizio non disponibile',
            code: 'unavailable',
          },
          503,
        ),
      )
      .mockResolvedValue(
        jsonResponse({ items: [], total: 0, limit: 10, offset: 0 }),
      );
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Servizio non disponibile')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Riprova' }));
    expect(await screen.findByRole('heading', { name: 'Nessun dispositivo' })).toBeInTheDocument();
  });
});
