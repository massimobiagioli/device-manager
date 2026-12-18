import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { FirmwarePage } from './FirmwarePage';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('FirmwarePage', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('lists firmware, creates a row linked to hardware and toggles only active', async () => {
    const hardware = {
      id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      code: 'ESP32_2018',
      description: 'ESP32 2018 board',
      active: true,
    };
    const existing = {
      id: '11111111-1111-4111-8111-111111111111',
      hardware_id: hardware.id,
      hardware_code: 'ESP32_2018',
      version: '1.0.0',
      description: 'stable',
      active: true,
    };
    const created = {
      id: '22222222-2222-4222-8222-222222222222',
      hardware_id: hardware.id,
      hardware_code: 'ESP32_2018',
      version: '1.1.0',
      description: 'new',
      active: true,
    };
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/v1/hardware') && (!init?.method || init.method === 'GET')) {
        return Promise.resolve(jsonResponse({ items: [hardware], total: 1 }));
      }
      if (url.endsWith('/api/v1/firmware') && (!init?.method || init.method === 'GET')) {
        return Promise.resolve(jsonResponse({ items: [existing], total: 1 }));
      }
      if (url.endsWith('/api/v1/firmware') && init?.method === 'POST') {
        return Promise.resolve(jsonResponse(created, 201));
      }
      if (url.endsWith(`/api/v1/firmware/${existing.id}`) && init?.method === 'PATCH') {
        return Promise.resolve(jsonResponse({ ...existing, active: false }));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(<FirmwarePage />);

    expect(await screen.findByRole('cell', { name: '1.0.0' })).toBeInTheDocument();
    expect(screen.getByLabelText('Hardware')).toHaveValue(hardware.id);
    expect(screen.getByText(/la compatibilità è calcolata dal sistema/i)).toBeInTheDocument();
    expect(screen.queryByLabelText('Compatibile')).not.toBeInTheDocument();

    await user.type(screen.getByLabelText('Versione'), '1.1.0');
    await user.type(screen.getByLabelText('Descrizione'), 'new');
    await user.click(screen.getByRole('button', { name: 'Aggiungi firmware' }));
    expect(await screen.findByRole('cell', { name: '1.1.0' })).toBeInTheDocument();
    const postCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(JSON.parse(String(postCall?.[1]?.body))).toEqual({
      hardware_id: hardware.id,
      version: '1.1.0',
      description: 'new',
      active: true,
    });

    await user.click(
      screen.getByRole('button', { name: 'Disattiva firmware 1.0.0 per ESP32_2018' }),
    );
    await waitFor(() => {
      const patchCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PATCH');
      expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({ active: false });
    });
    expect(await screen.findByText(/compatibilità dispositivi ricalcolata/i)).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Attiva firmware 1.0.0 per ESP32_2018' }),
    ).toHaveTextContent('Disattivato');
  });
});
