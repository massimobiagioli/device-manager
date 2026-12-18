import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { HardwarePage } from './HardwarePage';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('HardwarePage', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('lists hardware, creates a row and toggles only the active flag', async () => {
    const existing = {
      id: '11111111-1111-4111-8111-111111111111',
      code: 'ESP32_2018',
      description: 'ESP32 2018 board',
      active: true,
    };
    const created = {
      id: '22222222-2222-4222-8222-222222222222',
      code: 'ESP32_2019',
      description: 'ESP32 2019 board',
      active: true,
    };
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/v1/hardware') && (!init?.method || init.method === 'GET')) {
        return Promise.resolve(jsonResponse({ items: [existing], total: 1 }));
      }
      if (url.endsWith('/api/v1/hardware') && init?.method === 'POST') {
        return Promise.resolve(jsonResponse(created, 201));
      }
      if (url.endsWith(`/api/v1/hardware/${existing.id}`) && init?.method === 'PATCH') {
        return Promise.resolve(jsonResponse({ ...existing, active: false }));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(<HardwarePage />);

    expect(await screen.findByRole('cell', { name: 'ESP32_2018' })).toBeInTheDocument();
    expect(screen.getByText(/la compatibilità è calcolata dal sistema/i)).toBeInTheDocument();
    expect(screen.queryByLabelText('Compatibile')).not.toBeInTheDocument();

    await user.type(screen.getByLabelText('Codice'), 'ESP32_2019');
    await user.type(screen.getByLabelText('Descrizione'), 'ESP32 2019 board');
    await user.click(screen.getByRole('button', { name: 'Aggiungi hardware' }));
    expect(await screen.findByRole('cell', { name: 'ESP32_2019' })).toBeInTheDocument();
    const postCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(JSON.parse(String(postCall?.[1]?.body))).toEqual({
      code: 'ESP32_2019',
      description: 'ESP32 2019 board',
      active: true,
    });

    await user.click(screen.getByRole('button', { name: 'Disattiva hardware ESP32_2018' }));
    await waitFor(() => {
      const patchCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PATCH');
      expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({ active: false });
    });
    expect(await screen.findByText(/compatibilità dispositivi ricalcolata/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Attiva hardware ESP32_2018' })).toHaveTextContent(
      'Disattivato',
    );
  });
});
