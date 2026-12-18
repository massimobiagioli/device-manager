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
      code: 'ESP100',
      version: '1.0.0',
      description: 'stable',
      active: true,
    };
    const created = {
      id: '22222222-2222-4222-8222-222222222222',
      hardware_id: hardware.id,
      hardware_code: 'ESP32_2018',
      code: 'ESP110',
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
    expect(
      within(screen.getByRole('form', { name: 'Nuovo firmware' })).getByLabelText('Hardware'),
    ).toHaveValue(hardware.id);
    expect(screen.getByText(/la compatibilità è calcolata dal sistema/i)).toBeInTheDocument();
    expect(screen.queryByLabelText('Compatibile')).not.toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'Paginazione firmware' });
    expect(within(nav).getByRole('button', { name: 'Pagina 1' })).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(within(nav).getByRole('button', { name: 'Pagina precedente' })).toBeDisabled();

    expect(screen.getByRole('cell', { name: 'ESP100' })).toBeInTheDocument();
    await user.type(screen.getByLabelText('Codice'), 'esp110');
    expect(screen.getByLabelText('Codice')).toHaveValue('ESP110');
    await user.type(screen.getByLabelText('Versione'), '1.1.0');
    await user.type(screen.getByLabelText('Descrizione'), 'new');
    await user.click(screen.getByRole('button', { name: 'Aggiungi firmware' }));
    expect(await screen.findByRole('cell', { name: '1.1.0' })).toBeInTheDocument();
    const postCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(JSON.parse(String(postCall?.[1]?.body))).toEqual({
      hardware_id: hardware.id,
      code: 'ESP110',
      version: '1.1.0',
      description: 'new',
      active: true,
    });
    expect(screen.getByLabelText('Codice')).toHaveValue('');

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
      code: 'C3BETA',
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
    expect(within(form).getByText('Stato')).toBeInTheDocument();
    const toggle = screen.getByRole('switch', { name: 'Attivo' });
    expect(toggle).toBeChecked();
    await user.click(toggle);
    expect(screen.getByRole('switch', { name: 'Attivo' })).not.toBeChecked();
    expect(within(form).getByText('Disattivato')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Codice'), 'C3BETA');
    await user.type(screen.getByLabelText('Versione'), '1.1.0');
    await user.type(screen.getByLabelText('Descrizione'), 'beta');
    await user.click(screen.getByRole('button', { name: 'Aggiungi firmware' }));
    await waitFor(() => {
      const postCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST');
      expect(JSON.parse(String(postCall?.[1]?.body))).toEqual({
        hardware_id: hardware.id,
        code: 'C3BETA',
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
        code: `FW00${number}`,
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

describe('FirmwarePage filters', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('filters by hardware, status and search, then clears all filters', async () => {
    const hardware = [
      { id: 'h-1', code: 'ESP8266', description: 'ESP8266 board', active: true },
      { id: 'h-2', code: 'RPI_PICO', description: 'Pico board', active: true },
      { id: 'h-3', code: 'ESP32_C3', description: 'ESP32-C3 board', active: true },
    ];
    const items = [
      {
        id: 'f-1',
        hardware_id: 'h-1',
        hardware_code: 'ESP8266',
        code: 'ESP100',
        version: '1.0.0',
        description: 'Arduino legacy',
        active: true,
      },
      {
        id: 'f-2',
        hardware_id: 'h-1',
        hardware_code: 'ESP8266',
        code: 'ESP110',
        version: '1.1.0',
        description: 'Arduino current',
        active: false,
      },
      {
        id: 'f-3',
        hardware_id: 'h-2',
        hardware_code: 'RPI_PICO',
        code: 'RPICO1',
        version: '1.0.0',
        description: 'Pico SDK first',
        active: true,
      },
      {
        id: 'f-4',
        hardware_id: 'h-3',
        hardware_code: 'ESP32_C3',
        code: 'C3IDF1',
        version: '1.0.0',
        description: 'ESP-IDF first',
        active: true,
      },
    ];
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith('/api/v1/hardware')) {
          return Promise.resolve(jsonResponse({ items: hardware, total: hardware.length }));
        }
        if (url.endsWith('/api/v1/firmware')) {
          return Promise.resolve(jsonResponse({ items, total: items.length }));
        }
        return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
      }),
    );
    const user = userEvent.setup();
    render(<FirmwarePage />);

    expect(await screen.findByRole('cell', { name: 'Arduino legacy' })).toBeInTheDocument();
    const filters = screen.getByRole('form', { name: 'Filtri firmware' });
    expect(within(filters).getByText('4 firmware')).toBeInTheDocument();

    await user.selectOptions(within(filters).getByLabelText('Hardware'), 'h-1');
    expect(screen.getByRole('cell', { name: 'Arduino legacy' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Arduino current' })).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'Pico SDK first' })).not.toBeInTheDocument();
    expect(within(filters).getByText(/2 di 4 firmware/)).toHaveTextContent(
      '2 di 4 firmware · 1 filtro attivo',
    );

    await user.selectOptions(within(filters).getByLabelText('Stato'), 'active');
    expect(screen.getByRole('cell', { name: 'Arduino legacy' })).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'Arduino current' })).not.toBeInTheDocument();
    expect(within(filters).getByText(/1 di 4 firmware/)).toHaveTextContent(
      '1 di 4 firmware · 2 filtri attivi',
    );

    await user.type(within(filters).getByLabelText('Cerca'), 'sdk');
    expect(screen.getByRole('heading', { name: 'Nessun firmware trovato' })).toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(within(filters).getByText(/0 di 4 firmware/)).toHaveTextContent(
      '0 di 4 firmware · 3 filtri attivi',
    );

    await user.click(within(filters).getByRole('button', { name: 'Azzera filtri' }));
    expect(await screen.findByRole('cell', { name: 'Pico SDK first' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'ESP-IDF first' })).toBeInTheDocument();
    expect(within(filters).getByText('4 firmware')).toBeInTheDocument();
    expect(within(filters).getByLabelText('Hardware')).toHaveValue('');
    expect(within(filters).getByLabelText('Stato')).toHaveValue('');
    expect(within(filters).getByLabelText('Cerca')).toHaveValue('');

    await user.type(within(filters).getByLabelText('Cerca'), '1.1');
    expect(await screen.findByRole('cell', { name: 'Arduino current' })).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'Arduino legacy' })).not.toBeInTheDocument();
    expect(within(filters).getByText(/1 di 4 firmware/)).toHaveTextContent(
      '1 di 4 firmware · 1 filtro attivo',
    );

    await user.clear(within(filters).getByLabelText('Cerca'));
    await user.selectOptions(within(filters).getByLabelText('Stato'), 'inactive');
    expect(screen.getByRole('cell', { name: 'Arduino current' })).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'Arduino legacy' })).not.toBeInTheDocument();
  });
});


describe('FirmwarePage mnemonic code column and sorting', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows the 6-character code column, searches by code and sorts by code', async () => {
    const hardware = {
      id: 'h-1',
      code: 'ESP8266',
      description: 'ESP8266 board',
      active: true,
    };
    const items = [
      {
        id: 'f-1',
        hardware_id: 'h-1',
        hardware_code: 'ESP8266',
        code: 'ESP826',
        version: '1.0.0',
        description: 'ESP firmware',
        active: true,
      },
      {
        id: 'f-2',
        hardware_id: 'h-2',
        hardware_code: 'RPI_PICO',
        code: 'RPICO1',
        version: '1.0.0',
        description: 'Pico firmware',
        active: true,
      },
    ];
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

    expect(await screen.findByRole('columnheader', { name: /Codice/ })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'ESP826' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'RPICO1' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Ordina per Codice' }));
    expect(within(screen.getAllByRole('row')[1]).getByText('ESP826')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Ordina per Codice' }));
    expect(within(screen.getAllByRole('row')[1]).getByText('RPICO1')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Cerca'), 'rpico1');
    expect(await screen.findByRole('cell', { name: 'Pico firmware' })).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'ESP firmware' })).not.toBeInTheDocument();
  });
});
