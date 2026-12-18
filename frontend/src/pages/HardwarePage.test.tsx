import { render, screen, waitFor, within } from '@testing-library/react';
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
    const nav = screen.getByRole('navigation', { name: 'Paginazione hardware' });
    expect(within(nav).getByRole('button', { name: 'Pagina 1' })).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(within(nav).getByRole('button', { name: 'Pagina successiva' })).toBeDisabled();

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

describe('HardwarePage aligned form and toggle switch', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('uses the aligned catalog form grid and a styled active switch posting false when off', async () => {
    const created = {
      id: '22222222-2222-4222-8222-222222222222',
      code: 'RPI_PICO',
      description: 'Pico board',
      active: false,
    };
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/v1/hardware') && (!init?.method || init.method === 'GET')) {
        return Promise.resolve(jsonResponse({ items: [], total: 0 }));
      }
      if (url.endsWith('/api/v1/hardware') && init?.method === 'POST') {
        return Promise.resolve(jsonResponse(created, 201));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(<HardwarePage />);

    const form = await screen.findByRole('form', { name: 'Nuovo hardware' });
    expect(form.querySelector('.catalog-form-grid-hardware')).not.toBeNull();
    expect(screen.getByText('Stato')).toBeInTheDocument();
    const toggle = screen.getByRole('switch', { name: 'Attivo' });
    expect(toggle).toBeChecked();
    await user.click(toggle);
    expect(screen.getByRole('switch', { name: 'Attivo' })).not.toBeChecked();
    expect(within(form).getByText('Disattivato')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Codice'), 'RPI_PICO');
    await user.type(screen.getByLabelText('Descrizione'), 'Pico board');
    await user.click(screen.getByRole('button', { name: 'Aggiungi hardware' }));
    await waitFor(() => {
      const postCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST');
      expect(JSON.parse(String(postCall?.[1]?.body))).toEqual({
        code: 'RPI_PICO',
        description: 'Pico board',
        active: false,
      });
    });
    expect(await screen.findByRole('switch', { name: 'Attivo' })).toBeChecked();
    expect(within(form).getByText('Attivo')).toBeInTheDocument();
  });
});

describe('HardwarePage shared table sorting and pagination', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('makes every column sortable and uses the same block paginator as devices', async () => {
    const items = Array.from({ length: 12 }, (_, index) => {
      const number = String(index + 1).padStart(2, '0');
      return {
        id: `hw-${number}`,
        code: `ESP8266_${number}`,
        description: `Board ${number}`,
        active: index % 2 === 0,
      };
    });
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(jsonResponse({ items, total: items.length })),
    );
    const user = userEvent.setup();
    render(<HardwarePage />);

    expect(await screen.findByRole('cell', { name: 'ESP8266_01' })).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'ESP8266_11' })).not.toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'Paginazione hardware' });
    expect(within(nav).getByText(/Mostrando/)).toHaveTextContent('Mostrando 1–10 di 12');
    expect(within(nav).getByRole('button', { name: 'Pagina 1' })).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(within(nav).getByRole('button', { name: 'Pagina 2' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: /Codice/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    );

    await user.click(screen.getByRole('button', { name: 'Ordina per Codice' }));
    expect(screen.getByRole('columnheader', { name: /Codice/ })).toHaveAttribute(
      'aria-sort',
      'descending',
    );
    expect(within(screen.getAllByRole('row')[1]).getByText('ESP8266_12')).toBeInTheDocument();
    expect(within(nav).getByRole('button', { name: 'Pagina 1' })).toHaveAttribute(
      'aria-current',
      'page',
    );

    await user.click(within(nav).getByRole('button', { name: 'Pagina 2' }));
    expect(await screen.findByRole('cell', { name: 'ESP8266_01' })).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'ESP8266_12' })).not.toBeInTheDocument();
    expect(within(nav).getByText(/Mostrando/)).toHaveTextContent('Mostrando 11–12 di 12');
    expect(within(nav).getByRole('button', { name: 'Pagina 2' })).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(within(nav).getByRole('button', { name: 'Pagina successiva' })).toBeDisabled();

    await user.click(screen.getByRole('button', { name: 'Ordina per Descrizione' }));
    expect(screen.getByRole('columnheader', { name: /Descrizione/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    );
    expect(within(screen.getAllByRole('row')[1]).getByText('Board 01')).toBeInTheDocument();
    expect(within(nav).getByRole('button', { name: 'Pagina 1' })).toHaveAttribute(
      'aria-current',
      'page',
    );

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
  });
});
