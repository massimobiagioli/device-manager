import { render, screen, waitFor, within } from '@testing-library/react';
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
    const nav = screen.getByRole('navigation', { name: 'Paginazione firmware' });
    expect(within(nav).getByRole('button', { name: 'Pagina 1' })).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(within(nav).getByRole('button', { name: 'Pagina precedente' })).toBeDisabled();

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

describe('FirmwarePage aligned form and toggle switch', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('uses the aligned catalog form grid and a styled active switch posting false when off', async () => {
    const hardware = {
      id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      code: 'ESP32_C3',
      description: 'ESP32-C3 board',
      active: true,
    };
    const created = {
      id: '22222222-2222-4222-8222-222222222222',
      hardware_id: hardware.id,
      hardware_code: 'ESP32_C3',
      version: '1.1.0',
      description: 'beta',
      active: false,
    };
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/v1/hardware') && (!init?.method || init.method === 'GET')) {
        return Promise.resolve(jsonResponse({ items: [hardware], total: 1 }));
      }
      if (url.endsWith('/api/v1/firmware') && (!init?.method || init.method === 'GET')) {
        return Promise.resolve(jsonResponse({ items: [], total: 0 }));
      }
      if (url.endsWith('/api/v1/firmware') && init?.method === 'POST') {
        return Promise.resolve(jsonResponse(created, 201));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(<FirmwarePage />);

    const form = await screen.findByRole('form', { name: 'Nuovo firmware' });
    expect(form.querySelector('.catalog-form-grid-firmware')).not.toBeNull();
    expect(screen.getByText('Stato')).toBeInTheDocument();
    const toggle = screen.getByRole('switch', { name: 'Attivo' });
    expect(toggle).toBeChecked();
    await user.click(toggle);
    expect(screen.getByRole('switch', { name: 'Attivo' })).not.toBeChecked();
    expect(within(form).getByText('Disattivato')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Versione'), '1.1.0');
    await user.type(screen.getByLabelText('Descrizione'), 'beta');
    await user.click(screen.getByRole('button', { name: 'Aggiungi firmware' }));
    await waitFor(() => {
      const postCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST');
      expect(JSON.parse(String(postCall?.[1]?.body))).toEqual({
        hardware_id: hardware.id,
        version: '1.1.0',
        description: 'beta',
        active: false,
      });
    });
    expect(await screen.findByRole('switch', { name: 'Attivo' })).toBeChecked();
    expect(within(form).getByText('Attivo')).toBeInTheDocument();
  });
});

describe('FirmwarePage shared table sorting and pagination', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('makes every column sortable and paginates blocks like devices', async () => {
    const hardware = {
      id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      code: 'ESP8266',
      description: 'ESP8266 board',
      active: true,
    };
    const items = Array.from({ length: 12 }, (_, index) => {
      const number = String(index).padStart(2, '0');
      return {
        id: `fw-${number}`,
        hardware_id: hardware.id,
        hardware_code: index % 2 === 0 ? 'ESP8266' : 'RPI_PICO',
        version: `1.${index}.0`,
        description: `FW ${number}`,
        active: index % 3 === 0,
      };
    });
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith('/api/v1/hardware')) {
          return Promise.resolve(jsonResponse({ items: [hardware], total: 1 }));
        }
        if (url.endsWith('/api/v1/firmware')) {
          return Promise.resolve(jsonResponse({ items, total: items.length }));
        }
        return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
      }),
    );
    const user = userEvent.setup();
    render(<FirmwarePage />);

    expect(await screen.findByRole('cell', { name: '1.0.0' })).toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'Paginazione firmware' });
    expect(within(nav).getByText(/Mostrando/)).toHaveTextContent('Mostrando 1–10 di 12');
    expect(screen.getByRole('columnheader', { name: /Hardware/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    );

    await user.click(screen.getByRole('button', { name: 'Ordina per Hardware' }));
    expect(screen.getByRole('columnheader', { name: /Hardware/ })).toHaveAttribute(
      'aria-sort',
      'descending',
    );
    expect(within(screen.getAllByRole('row')[1]).getByText('RPI_PICO')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Ordina per Versione' }));
    expect(screen.getByRole('columnheader', { name: /Versione/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    );
    expect(within(screen.getAllByRole('row')[1]).getByText('1.0.0')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Ordina per Versione' }));
    expect(screen.getByRole('columnheader', { name: /Versione/ })).toHaveAttribute(
      'aria-sort',
      'descending',
    );
    expect(within(screen.getAllByRole('row')[1]).getByText('1.11.0')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Ordina per Descrizione' }));
    expect(screen.getByRole('columnheader', { name: /Descrizione/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    );
    expect(within(screen.getAllByRole('row')[1]).getByText('FW 00')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Ordina per Attivo' }));
    expect(screen.getByRole('columnheader', { name: /Attivo/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    );
    await user.click(screen.getByRole('button', { name: 'Ordina per Attivo' }));
    expect(screen.getByRole('columnheader', { name: /Attivo/ })).toHaveAttribute(
      'aria-sort',
      'descending',
    );

    await user.click(within(nav).getByRole('button', { name: 'Pagina 2' }));
    expect(within(nav).getByText(/Mostrando/)).toHaveTextContent('Mostrando 11–12 di 12');
    expect(within(nav).getByRole('button', { name: 'Pagina 2' })).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(within(nav).getByRole('button', { name: 'Pagina successiva' })).toBeDisabled();
  });
});
