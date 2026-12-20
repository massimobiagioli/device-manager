import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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
    let failDevices = true;
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/v1/hardware')) {
        return Promise.resolve(jsonResponse({ items: [], total: 0 }));
      }
      if (failDevices) {
        failDevices = false;
        return Promise.resolve(
          jsonResponse(
            {
              title: 'Errore',
              status: 503,
              detail: 'Servizio non disponibile',
              code: 'unavailable',
            },
            503,
          ),
        );
      }
      return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 10, offset: 0 }));
    });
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

describe('DevicesPage filters and labels', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('uses human hardware labels and resets active filters from the toolbar', async () => {
    const device = {
      id: '11111111-1111-4111-8111-111111111111',
      hardware_uid: 'pico-ui-0001',
      name: 'Pico laboratorio',
      hardware: 'rpi_pico',
      firmware_version: '1.0.0',
      status: 'active',
      online: true,
      state: 'online',
      last_seen_at: '2026-12-17T12:00:00Z',
      last_heartbeat_at: '2026-12-17T12:00:00Z',
      enrolled_at: '2026-12-17T11:00:00Z',
      updated_at: '2026-12-17T12:00:00Z',
      active_descriptor_id: null,
      descriptor_version: null,
    };
    const fetchMock = vi.fn().mockImplementation(async () =>
      jsonResponse({ items: [device], total: 1, limit: 10, offset: 0 }),
    );
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Pico laboratorio')).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Raspberry Pi Pico' })).toBeInTheDocument();
    expect(screen.getByText('1 dispositivo')).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText('Stato'), 'active');
    expect(await screen.findByText(/1 filtro attivo/)).toBeInTheDocument();
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      expect(urls.some((url) => url.includes('status=active'))).toBe(true);
    });

    await user.click(screen.getByRole('button', { name: 'Azzera filtri' }));
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      const latest = urls[urls.length - 1];
      expect(latest).not.toContain('status=active');
    });
  });
});


describe('DevicesPage firmware filter debounce', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('waits 300ms before sending the firmware query', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/v1/hardware')) {
        return Promise.resolve(jsonResponse({ items: [], total: 0 }));
      }
      return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 10, offset: 0 }));
    });
    vi.stubGlobal('fetch', fetchMock);
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.filter((call) => String(call[0]).includes('/api/v1/devices'))
          .length,
      ).toBe(1),
    );
    fireEvent.change(screen.getByLabelText('Firmware'), { target: { value: '1.2.3' } });
    expect(
      fetchMock.mock.calls.some((call) => String(call[0]).includes('firmware_version=1.2.3')),
    ).toBe(false);
    await waitFor(
      () => {
        const urls = fetchMock.mock.calls.map((call) => String(call[0]));
        expect(urls.some((url) => url.includes('firmware_version=1.2.3'))).toBe(true);
      },
      { timeout: 1500 },
    );
  });
});

describe('DevicesPage grid, sorting and pagination', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  const device = {
    id: '11111111-1111-4111-8111-111111111111',
    hardware_uid: 'pico-grid-0001',
    name: 'Pico laboratorio',
    hardware: 'rpi_pico',
    firmware_version: '1.2.0',
    status: 'active',
    online: true,
    state: 'online',
    last_seen_at: '2026-12-17T12:00:00Z',
    last_heartbeat_at: '2026-12-17T12:00:00Z',
    enrolled_at: '2026-12-17T11:00:00Z',
    updated_at: '2026-12-17T12:00:00Z',
    active_descriptor_id: null,
    descriptor_version: 1,
  };

  it('sorts columns server-side and exposes aria-sort state', async () => {
    const fetchMock = vi.fn().mockImplementation(async () =>
      jsonResponse({ items: [device], total: 1, limit: 10, offset: 0 }),
    );
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Pico laboratorio')).toBeInTheDocument();
    expect(String(fetchMock.mock.calls[0][0])).toContain('sort=name');
    expect(String(fetchMock.mock.calls[0][0])).toContain('order=asc');
    expect(screen.getByRole('columnheader', { name: /Dispositivo/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    );

    await user.click(screen.getByRole('button', { name: /Ordina per Firmware/ }));
    await waitFor(() =>
      expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain('sort=firmware_version'),
    );
    expect(screen.getByRole('columnheader', { name: /Firmware/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    );

    await user.click(screen.getByRole('button', { name: /Ordina per Firmware/ }));
    await waitFor(() =>
      expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain('order=desc'),
    );
    expect(screen.getByRole('columnheader', { name: /Firmware/ })).toHaveAttribute(
      'aria-sort',
      'descending',
    );

    await user.click(screen.getByRole('button', { name: /Ordina per Ultimo contatto/ }));
    await waitFor(() => {
      const url = String(fetchMock.mock.calls.at(-1)?.[0]);
      expect(url).toContain('sort=last_seen_at');
      expect(url).toContain('order=desc');
    });
  });

  it('renders the standard refresh icon and block pagination on one page', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse({ items: [device], total: 1, limit: 10, offset: 0 }),
      ),
    );
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Pico laboratorio')).toBeInTheDocument();
    const refreshButton = screen.getByRole('button', { name: 'Aggiorna' });
    expect(refreshButton.querySelector('svg.refresh-icon')).not.toBeNull();
    const nav = screen.getByRole('navigation', { name: 'Paginazione dispositivi' });
    expect(within(nav).getByText(/Mostrando/)).toHaveTextContent('Mostrando 1–1 di 1');
    expect(within(nav).getByRole('button', { name: 'Pagina 1' })).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(within(nav).getByRole('button', { name: 'Pagina precedente' })).toBeDisabled();
    expect(within(nav).getByRole('button', { name: 'Pagina successiva' })).toBeDisabled();
  });

  it('renders compact numbered pagination for multiple pages and navigates by offset', async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string) => {
      const offset = Number(new URL(url, 'http://localhost').searchParams.get('offset') ?? 0);
      return jsonResponse({ items: [device], total: 25, limit: 10, offset });
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Pico laboratorio')).toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'Paginazione dispositivi' });
    expect(within(nav).getByRole('button', { name: 'Pagina 1' })).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(within(nav).getByRole('button', { name: 'Pagina 3' })).toBeInTheDocument();

    await user.click(within(nav).getByRole('button', { name: 'Pagina 2' }));
    await waitFor(() =>
      expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain('offset=10'),
    );
    expect(within(nav).getByRole('button', { name: 'Pagina 2' })).toHaveAttribute(
      'aria-current',
      'page',
    );

    await user.click(within(nav).getByRole('button', { name: 'Pagina successiva' }));
    await waitFor(() =>
      expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain('offset=20'),
    );
    expect(within(nav).getByRole('button', { name: 'Pagina successiva' })).toBeDisabled();
    expect(within(nav).getByRole('button', { name: 'Pagina precedente' })).toBeEnabled();
  });
});

describe('DevicesPage compatibility filter', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows read-only compatibility and filters incompatible devices', async () => {
    const device = {
      id: '11111111-1111-4111-8111-111111111111',
      hardware_uid: 'esp32-incompat-01',
      name: 'Non compatibile',
      hardware: 'ESP32_2018',
      firmware_version: '1.0.0',
      status: 'disabled',
      compatible: false,
      online: false,
      state: 'offline',
      last_seen_at: null,
      last_heartbeat_at: null,
      enrolled_at: '2026-12-17T11:00:00Z',
      updated_at: '2026-12-17T12:00:00Z',
      active_descriptor_id: null,
      descriptor_version: null,
    };
    const fetchMock = vi.fn().mockImplementation(async () =>
      jsonResponse({ items: [device], total: 1, limit: 10, offset: 0 }),
    );
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Non compatibile', { selector: '.compat-meta' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: /Disabilitato/ })).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Compatibilità'), 'false');
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      expect(urls.some((url) => url.includes('compatible=false'))).toBe(true);
    });
  });
});


describe('DevicesPage hardware filter options', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('loads catalog hardware codes and keeps observed device codes selectable', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/v1/hardware')) {
        return Promise.resolve(
          jsonResponse({
            items: [
              { id: 'hw-1', code: 'ESP8266', description: '', active: true },
              { id: 'hw-2', code: 'RPI_PICO', description: '', active: true },
            ],
            total: 2,
          }),
        );
      }
      return Promise.resolve(
        jsonResponse({
          items: [
            {
              id: '11111111-1111-4111-8111-111111111111',
              hardware_uid: 'esp32-legacy-01',
              name: 'Legacy',
              hardware: 'esp32',
              firmware_version: '1.0.0',
              status: 'disabled',
              compatible: false,
              online: false,
              state: 'offline',
              last_seen_at: null,
              last_heartbeat_at: null,
              enrolled_at: '2026-12-17T11:00:00Z',
              updated_at: '2026-12-17T12:00:00Z',
              active_descriptor_id: null,
              descriptor_version: null,
            },
          ],
          total: 1,
          limit: 10,
          offset: 0,
        }),
      );
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Legacy')).toBeInTheDocument();
    const select = screen.getByLabelText('Hardware') as HTMLSelectElement;
    await waitFor(() => {
      const values = Array.from(select.options).map((option) => option.value);
      expect(values).toEqual(expect.arrayContaining(['', 'ESP8266', 'RPI_PICO', 'esp32']));
      expect(values).not.toContain('rpi_pico');
    });
    await user.selectOptions(select, 'esp32');
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((call) => String(call[0]).includes('hardware=esp32')),
      ).toBe(true);
    });
  });
});


describe('DevicesPage tipo dispositivo, codice e codice firmware', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('mostra Reale/Virtuale, codice dispositivo e codice firmware e filtra per tipo', async () => {
    const virtual = {
      id: '11111111-1111-4111-8111-111111111111',
      hardware_uid: 'virt-code-01',
      name: 'Serra virtuale',
      hardware: 'MOCK',
      firmware_version: '1.0.0',
      is_virtual: true,
      firmware_code: 'MOCK01',
      status: 'active',
      compatible: true,
      online: true,
      state: 'online',
      last_seen_at: '2026-12-17T12:00:00Z',
      last_heartbeat_at: '2026-12-17T12:00:00Z',
      enrolled_at: '2026-12-17T11:00:00Z',
      updated_at: '2026-12-17T12:00:00Z',
      active_descriptor_id: null,
      descriptor_version: 1,
    };
    const real = {
      ...virtual,
      id: '22222222-2222-4222-8222-222222222222',
      hardware_uid: 'real-code-01',
      name: 'Serra reale',
      hardware: 'ESP8266',
      firmware_code: 'ESP826',
      is_virtual: false,
    };
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/v1/hardware')) {
        return Promise.resolve(jsonResponse({ items: [], total: 0 }));
      }
      return Promise.resolve(
        jsonResponse({ items: [virtual, real], total: 2, limit: 10, offset: 0 }),
      );
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Serra virtuale')).toBeInTheDocument();
    const virtualRow = screen.getByRole('row', { name: /Serra virtuale/ });
    expect(within(virtualRow).getByText('Virtuale')).toBeInTheDocument();
    expect(within(virtualRow).getByText('virt-code-01')).toHaveAttribute(
      'aria-label',
      'Codice dispositivo virt-code-01',
    );
    expect(within(virtualRow).getByText('Codice firmware MOCK01')).toBeInTheDocument();
    const realRow = screen.getByRole('row', { name: /Serra reale/ });
    expect(within(realRow).getByText('Reale')).toBeInTheDocument();
    expect(within(realRow).getByText('Codice firmware ESP826')).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText('Tipo'), 'true');
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      expect(urls.some((url) => url.includes('is_virtual=true'))).toBe(true);
    });
    await user.selectOptions(screen.getByLabelText('Tipo'), 'false');
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      expect(urls.some((url) => url.includes('is_virtual=false'))).toBe(true);
    });
    expect(screen.getByText(/1 filtro attivo/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Azzera filtri' }));
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      const latest = urls[urls.length - 1];
      expect(latest).not.toContain('is_virtual=');
    });
  });
});

describe('DevicesPage ricerca per nome o codice dispositivo', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('spiega il codice dispositivo e cerca per nome o codice con debounce', async () => {
    const device = {
      id: '33333333-3333-4333-8333-333333333333',
      hardware_uid: 'sim-f1a6f4bcaf27',
      name: 'Banco prova C bare-metal',
      hardware: 'ESP8266',
      firmware_version: '1.0.0',
      is_virtual: true,
      firmware_code: 'ESP826',
      status: 'active',
      compatible: true,
      online: false,
      state: 'offline',
      last_seen_at: null,
      last_heartbeat_at: null,
      enrolled_at: '2026-12-17T11:00:00Z',
      updated_at: '2026-12-17T12:00:00Z',
      active_descriptor_id: null,
      descriptor_version: 1,
    };
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/v1/hardware')) {
        return Promise.resolve(jsonResponse({ items: [], total: 0 }));
      }
      return Promise.resolve(jsonResponse({ items: [device], total: 1, limit: 10, offset: 0 }));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Banco prova C bare-metal')).toBeInTheDocument();
    const row = screen.getByRole('row', { name: /Banco prova C bare-metal/ });
    const chip = within(row).getByText('sim-f1a6f4bcaf27');
    expect(chip).toHaveAttribute('aria-label', 'Codice dispositivo sim-f1a6f4bcaf27');
    expect(within(row).getByText('Codice')).toBeInTheDocument();
    const help = chip.closest('.uid-row');
    expect(help?.getAttribute('title')).toMatch(/genera sim-/);
    expect(help?.getAttribute('title')).toMatch(/Non sta nel RobotFile/);
    // Type badge and device code share one line.
    const metaRow = chip.closest('.device-meta-row');
    expect(metaRow).not.toBeNull();
    expect(within(metaRow as HTMLElement).getByText('Virtuale')).toBeInTheDocument();
    expect(chip).toHaveAttribute('title', 'sim-f1a6f4bcaf27');

    const searchBox = screen.getByLabelText('Cerca');
    expect(searchBox).toHaveAttribute('placeholder', 'Nome o codice dispositivo');
    fireEvent.change(searchBox, { target: { value: '  sim-f1a6 ' } });
    expect(fetchMock.mock.calls.some((call) => String(call[0]).includes('q='))).toBe(false);
    await waitFor(
      () => {
        const urls = fetchMock.mock.calls.map((call) => String(call[0]));
        expect(urls.some((url) => url.includes('q=sim-f1a6&') || url.endsWith('q=sim-f1a6'))).toBe(
          true,
        );
      },
      { timeout: 1500 },
    );
    expect(screen.getByText(/1 filtro attivo/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Azzera filtri' }));
    expect(screen.getByLabelText('Cerca')).toHaveValue('');
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      expect(urls[urls.length - 1]).not.toContain('q=');
    });
  });
});
