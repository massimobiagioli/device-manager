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
    expect(screen.getByText(/La compatibilità dei dispositivi è calcolata dal sistema/i)).toBeInTheDocument();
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

    await user.click(screen.getByRole('switch', { name: 'Disattiva hardware ESP32_2018' }));
    await waitFor(() => {
      const patchCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PATCH');
      expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({ active: false });
    });
    expect(await screen.findByText(/compatibilità dispositivi ricalcolata/i)).toBeInTheDocument();
    expect(screen.getByRole('switch', { name: 'Attiva hardware ESP32_2018' })).toHaveTextContent(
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
    expect(within(form).getByText('Stato')).toBeInTheDocument();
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

describe('HardwarePage filters', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('filters by search and status, shows the empty state and resets from the toolbar', async () => {
    const items = [
      { id: 'hw-1', code: 'ESP8266', description: 'Legacy Wi-Fi', active: true },
      { id: 'hw-2', code: 'ESP32_C3', description: 'RISC-V Wi-Fi', active: true },
      { id: 'hw-3', code: 'RPI_PICO', description: 'RP2040 board', active: false },
    ];
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ items, total: 3 })));
    const user = userEvent.setup();
    render(<HardwarePage />);

    expect(await screen.findByRole('cell', { name: 'ESP8266' })).toBeInTheDocument();
    const filters = screen.getByRole('form', { name: 'Filtri hardware' });
    expect(within(filters).getByText('3 hardware')).toBeInTheDocument();

    await user.type(within(filters).getByLabelText('Cerca'), 'rpi');
    expect(screen.getByRole('cell', { name: 'RPI_PICO' })).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'ESP8266' })).not.toBeInTheDocument();
    expect(within(filters).getByText(/1 di 3 hardware/)).toHaveTextContent(
      '1 di 3 hardware · 1 filtro attivo',
    );
    expect(within(filters).getByRole('button', { name: 'Azzera filtri' })).toBeInTheDocument();

    await user.clear(within(filters).getByLabelText('Cerca'));
    await user.selectOptions(within(filters).getByLabelText('Stato'), 'active');
    expect(screen.getByRole('cell', { name: 'ESP8266' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'ESP32_C3' })).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'RPI_PICO' })).not.toBeInTheDocument();
    expect(within(filters).getByText(/2 di 3 hardware/)).toHaveTextContent(
      '2 di 3 hardware · 1 filtro attivo',
    );

    await user.selectOptions(within(filters).getByLabelText('Stato'), 'inactive');
    expect(screen.getByRole('cell', { name: 'RPI_PICO' })).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'ESP8266' })).not.toBeInTheDocument();

    await user.selectOptions(within(filters).getByLabelText('Stato'), 'active');
    await user.type(within(filters).getByLabelText('Cerca'), 'inesistente');
    expect(screen.getByRole('heading', { name: 'Nessun hardware trovato' })).toBeInTheDocument();
    expect(
      screen.getByText('Nessun hardware corrisponde ai filtri selezionati.'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(within(filters).getByText(/0 di 3 hardware/)).toHaveTextContent(
      '0 di 3 hardware · 2 filtri attivi',
    );

    await user.click(within(filters).getByRole('button', { name: 'Azzera filtri' }));
    expect(screen.getByRole('cell', { name: 'ESP8266' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'ESP32_C3' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'RPI_PICO' })).toBeInTheDocument();
    expect(within(filters).getByText('3 hardware')).toBeInTheDocument();
    expect(within(filters).getByLabelText('Cerca')).toHaveValue('');
    expect(within(filters).getByLabelText('Stato')).toHaveValue('');
  });
});

describe('HardwarePage load error state', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows the error with retry instead of a misleading empty state', async () => {
    let fail = true;
    const fetchMock = vi.fn(() => {
      if (fail) {
        fail = false;
        return Promise.resolve(
          jsonResponse(
            { status: 503, title: 'Errore', detail: 'Servizio non disponibile', code: 'unavailable' },
            503,
          ),
        );
      }
      return Promise.resolve(jsonResponse({ items: [], total: 0 }));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(<HardwarePage />);
    expect(await screen.findByText('Servizio non disponibile')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Nessun hardware' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Riprova' }));
    expect(await screen.findByRole('heading', { name: 'Nessun hardware' })).toBeInTheDocument();
  });
});

async function openHardwareActions(
  user: ReturnType<typeof userEvent.setup>,
  code: string,
) {
  await user.click(screen.getByRole('button', { name: `Azioni hardware ${code}` }));
  return screen.getByRole('menu', { name: `Azioni per hardware ${code}` });
}

describe('HardwarePage full CRUD', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  const existing = {
    id: '11111111-1111-4111-8111-111111111111',
    code: 'ESP8266',
    description: 'ESP8266 board',
    active: true,
  };
  const second = {
    id: '22222222-2222-4222-8222-222222222222',
    code: 'RPI_PICO',
    description: 'Pico board',
    active: true,
  };

  function setupFetch(overrides?: {
    deleteResponse?: () => Response;
    patchBehavior?: (body: Record<string, unknown>) => Response;
  }) {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/v1/hardware') && (!init?.method || init.method === 'GET')) {
        return Promise.resolve(jsonResponse({ items: [existing, second], total: 2 }));
      }
      if (url.includes(`/api/v1/hardware/${existing.id}`) && init?.method === 'PATCH') {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        if (overrides?.patchBehavior) {
          return Promise.resolve(overrides.patchBehavior(body));
        }
        return Promise.resolve(jsonResponse({ ...existing, ...body }));
      }
      if (url.includes(`/api/v1/hardware/${existing.id}`) && init?.method === 'DELETE') {
        if (overrides?.deleteResponse) {
          return Promise.resolve(overrides.deleteResponse());
        }
        return Promise.resolve(new Response(null, { status: 204 }));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    return fetchMock;
  }

  it('edits description and active through the inline form and protects unsaved edits', async () => {
    const fetchMock = setupFetch();
    const user = userEvent.setup();
    render(<HardwarePage />);

    expect(await screen.findByRole('cell', { name: 'ESP8266' })).toBeInTheDocument();
    expect(screen.getAllByRole('columnheader').map((header) => header.textContent)).toEqual([
      'Codice',
      'Descrizione',
      'Attivo',
      'Azioni',
    ]);
    const trigger = screen.getByRole('button', { name: 'Azioni hardware ESP8266' });
    expect(trigger).toHaveAttribute('aria-haspopup', 'menu');
    // Row trigger is a gear icon only: the column header already says "Azioni".
    expect(trigger).toHaveTextContent('');
    expect(trigger).toHaveClass('is-icon');
    expect(trigger.querySelector('.action-menu-gear')).not.toBeNull();
    expect(trigger).toHaveAttribute('title', 'Azioni');
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: /Modifica hardware/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Elimina hardware/ })).not.toBeInTheDocument();
    const menu = await openHardwareActions(user, 'ESP8266');
    expect(within(menu).getAllByRole('menuitem').map((item) => item.textContent)).toEqual([
      'Modifica',
      'Elimina',
    ]);
    await user.keyboard('{Escape}');
    await openHardwareActions(user, 'ESP8266');
    await user.click(screen.getByRole('menuitem', { name: 'Modifica' }));
    expect(screen.getByRole('form', { name: 'Modifica hardware ESP8266' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Modifica hardware · ESP8266' })).toBeInTheDocument();
    expect(screen.getByLabelText('Codice')).toHaveAttribute('readonly');
    expect(screen.getByText('Codice immutabile dopo la creazione.')).toBeInTheDocument();
    expect(screen.getByRole('switch', { name: 'Disattiva hardware ESP8266' })).toBeDisabled();
    const description = screen.getByLabelText('Descrizione');
    expect(description).toHaveFocus();
    await openHardwareActions(user, 'ESP8266');
    expect(screen.getByRole('menuitem', { name: 'Modifica' })).toBeDisabled();
    expect(screen.getByRole('menuitem', { name: 'Elimina' })).toBeDisabled();
    await user.keyboard('{Escape}');
    description.focus();
    await user.clear(description);
    await user.type(description, 'Nuova descrizione');
    expect(screen.getByText('Modifiche non salvate')).toBeInTheDocument();

    // Attempting to edit another row opens the unsaved-changes guard.
    await openHardwareActions(user, 'RPI_PICO');
    await user.click(screen.getByRole('menuitem', { name: 'Modifica' }));
    expect(
      screen.getByRole('heading', { name: 'Hai modifiche non salvate su questo elemento.' }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Continua la modifica' }));
    expect(description).toHaveFocus();
    expect(screen.getByRole('heading', { name: 'Modifica hardware · ESP8266' })).toBeInTheDocument();

    await openHardwareActions(user, 'RPI_PICO');
    await user.click(screen.getByRole('menuitem', { name: 'Modifica' }));
    await user.click(screen.getByRole('button', { name: 'Scarta modifiche' }));
    expect(screen.getByRole('heading', { name: 'Modifica hardware · RPI_PICO' })).toBeInTheDocument();
    expect(screen.getByLabelText('Descrizione')).toHaveValue('Pico board');

    await user.click(screen.getByRole('button', { name: 'Annulla' }));
    expect(screen.getByRole('form', { name: 'Nuovo hardware' })).toBeInTheDocument();

    await openHardwareActions(user, 'ESP8266');
    await user.click(screen.getByRole('menuitem', { name: 'Modifica' }));
    const editDescription = screen.getByLabelText('Descrizione');
    await user.clear(editDescription);
    await user.type(editDescription, 'Nuova descrizione');
    await user.click(screen.getByRole('switch', { name: 'Attivo' }));
    await user.click(screen.getByRole('button', { name: 'Salva modifiche' }));
    expect(await screen.findByText('Hardware ESP8266 aggiornato.')).toBeInTheDocument();
    const patchCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PATCH');
    expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({
      description: 'Nuova descrizione',
      active: false,
    });
    expect(screen.getByRole('form', { name: 'Nuovo hardware' })).toBeInTheDocument();

    await openHardwareActions(user, 'ESP8266');
    await user.click(screen.getByRole('menuitem', { name: 'Modifica' }));
    await user.click(screen.getByRole('button', { name: 'Annulla' }));
    expect(screen.getByRole('form', { name: 'Nuovo hardware' })).toBeInTheDocument();
  });

  it('deletes an unused hardware row after inline confirmation', async () => {
    const fetchMock = setupFetch();
    const user = userEvent.setup();
    render(<HardwarePage />);

    expect(await screen.findByRole('cell', { name: 'ESP8266' })).toBeInTheDocument();
    await openHardwareActions(user, 'ESP8266');
    await user.click(screen.getByRole('menuitem', { name: 'Elimina' }));
    const dialog = screen.getByRole('alertdialog');
    expect(within(dialog).getByRole('heading', { name: 'Eliminare hardware ESP8266?' })).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Annulla' })).toHaveFocus();
    await user.click(within(dialog).getByRole('button', { name: 'Elimina definitivamente' }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(true);
    });
    expect(await screen.findByText('Hardware ESP8266 eliminato dal catalogo.')).toBeInTheDocument();
    expect(screen.queryByRole('cell', { name: 'ESP8266' })).not.toBeInTheDocument();
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('shows the 409 in-use error and offers Disattiva invece', async () => {
    const fetchMock = setupFetch({
      deleteResponse: () =>
        jsonResponse(
          {
            status: 409,
            title: 'Hardware in use',
            detail: 'Hardware ESP8266 è in uso da 1 firmware e 1 dispositivo. Disattivalo invece di eliminarlo.',
            code: 'hardware_in_use',
          },
          409,
        ),
      patchBehavior: (body) => jsonResponse({ ...existing, ...body }),
    });
    const user = userEvent.setup();
    render(<HardwarePage />);

    expect(await screen.findByRole('cell', { name: 'ESP8266' })).toBeInTheDocument();
    await openHardwareActions(user, 'ESP8266');
    await user.click(screen.getByRole('menuitem', { name: 'Elimina' }));
    await user.click(screen.getByRole('button', { name: 'Elimina definitivamente' }));
    const dialog = await screen.findByRole('alertdialog');
    expect(await within(dialog).findByText(/è in uso da 1 firmware e 1 dispositivo/)).toBeInTheDocument();
    const deactivate = within(dialog).getByRole('button', { name: 'Disattiva invece' });
    await waitFor(() => expect(deactivate).toHaveFocus());
    await user.click(deactivate);
    expect(
      await screen.findByText('Hardware ESP8266 disattivato: compatibilità dispositivi ricalcolata.'),
    ).toBeInTheDocument();
    const patchCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PATCH');
    expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({ active: false });
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });
});
