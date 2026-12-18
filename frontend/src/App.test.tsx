import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const EMPTY_DEVICES = jsonResponse({ items: [], total: 0, limit: 10, offset: 0 });

function mockFetch(health: Response | Promise<Response> | (() => Promise<Response>)) {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith('/health')) {
      return typeof health === 'function' ? health() : Promise.resolve(health);
    }
    if (url.includes('/api/v1/devices')) {
      return Promise.resolve(EMPTY_DEVICES.clone());
    }
    if (url.includes('/api/v1/hardware') || url.includes('/api/v1/firmware')) {
      return Promise.resolve(jsonResponse({ items: [], total: 0 }));
    }
    return Promise.resolve(jsonResponse({ detail: 'not found', code: 'http_404' }, 404));
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('App health indicator', () => {
  beforeEach(() => {
    window.history.pushState({}, '', '/');
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows a neutral checking state before health resolves, then healthy', async () => {
    let resolveHealth!: (response: Response) => void;
    const pending = new Promise<Response>((resolve) => {
      resolveHealth = resolve;
    });
    mockFetch(pending);
    render(<App />);

    const checking = await screen.findByText('Verifica servizio...');
    expect(checking).toHaveClass('badge-neutral');

    resolveHealth(
      jsonResponse({
        status: 'ok',
        checks: { database: { status: 'ok' }, queue: { status: 'ok' } },
        worker: { alive: true, status: 'ok' },
        auth: { enabled: true },
      }),
    );
    const healthy = await screen.findByText('Servizio ok');
    expect(healthy).toHaveClass('badge-online');
  });

  it('shows an amber warning when the API is healthy but the worker is stale', async () => {
    mockFetch(
      jsonResponse({
        status: 'ok',
        checks: { database: { status: 'ok' }, queue: { status: 'ok' } },
        worker: { alive: false, status: 'stale' },
        auth: { enabled: true },
      }),
    );
    render(<App />);
    const warning = await screen.findByText('Worker non disponibile');
    expect(warning).toHaveClass('badge-warning');
  });

  it('shows an error only when the health request fails', async () => {
    mockFetch(() => Promise.reject(new TypeError('offline')));
    render(<App />);
    const failed = await screen.findByText('Servizio non disponibile');
    expect(failed).toHaveClass('badge-error');
  });
});

describe('App responsive side menu', () => {
  beforeEach(() => {
    window.history.pushState({}, '', '/');
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('renders left sidebar navigation and toggles the mobile drawer accessibly', async () => {
    mockFetch(
      jsonResponse({
        status: 'ok',
        checks: { database: { status: 'ok' }, queue: { status: 'ok' } },
        worker: { alive: true, status: 'ok' },
      }),
    );
    render(<App />);
    const sidebar = screen.getByRole('complementary', { name: 'Navigazione laterale' });
    expect(sidebar).toHaveClass('app-sidebar');
    const devicesLink = within(sidebar).getByRole('link', { name: 'Dispositivi' });
    expect(devicesLink).toHaveAttribute('aria-current', 'page');
    expect(within(sidebar).getByRole('link', { name: 'Hardware' })).toHaveAttribute(
      'href',
      '/hardware',
    );
    expect(within(sidebar).getByRole('link', { name: 'Firmware' })).toHaveAttribute(
      'href',
      '/firmware',
    );
    expect(within(sidebar).getByRole('link', { name: 'Simulatore' })).toHaveAttribute(
      'href',
      '/simulator',
    );
    expect(within(sidebar).getByText('Operatività')).toBeInTheDocument();
    expect(within(sidebar).getByText('Catalogo')).toBeInTheDocument();

    const toggle = screen.getByRole('button', { name: 'Apri menu' });
    expect(toggle).toHaveAttribute('aria-controls', 'app-sidebar');
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(toggle);
    expect(sidebar).toHaveClass('is-open');
    expect(screen.getByRole('button', { name: 'Chiudi menu' })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(sidebar).not.toHaveClass('is-open');
    expect(screen.getByRole('button', { name: 'Apri menu' })).toHaveAttribute(
      'aria-expanded',
      'false',
    );

    fireEvent.click(screen.getByRole('button', { name: 'Apri menu' }));
    fireEvent.click(within(sidebar).getByRole('link', { name: 'Hardware' }));
    await waitFor(() => expect(window.location.pathname).toBe('/hardware'));
    expect(sidebar).not.toHaveClass('is-open');
  });
});


describe('App simulator route', () => {
  beforeEach(() => {
    window.history.pushState({}, '', '/simulator');
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('opens the circuit simulator from the new menu entry', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/health')) {
        return Promise.resolve(
          jsonResponse({
            status: 'ok',
            checks: { database: { status: 'ok' }, queue: { status: 'ok' } },
            worker: { alive: true, status: 'ok' },
          }),
        );
      }
      if (url.endsWith('/api/v1/simulator/templates')) {
        return Promise.resolve(jsonResponse({ items: [], total: 0 }));
      }
      if (url.endsWith('/api/v1/simulator/devices')) {
        return Promise.resolve(jsonResponse({ items: [], total: 0 }));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<App />);
    expect(
      await screen.findByRole('heading', { name: 'Simulatore di circuiti' }),
    ).toBeInTheDocument();
    const sidebar = screen.getByRole('complementary', { name: 'Navigazione laterale' });
    expect(within(sidebar).getByRole('link', { name: 'Simulatore' })).toHaveAttribute(
      'aria-current',
      'page',
    );
  });
});
