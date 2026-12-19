import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MqttMonitor } from './MqttMonitor';

class MockEventSource {
  static instances: MockEventSource[] = [];
  url: string;
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  closed = false;
  private listeners = new Map<string, Set<(event: Event) => void>>();

  constructor(url: string) {
    this.url = url;
    MockEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: (event: Event) => void) {
    const current = this.listeners.get(type) ?? new Set();
    current.add(listener);
    this.listeners.set(type, current);
  }

  removeEventListener(type: string, listener: (event: Event) => void) {
    this.listeners.get(type)?.delete(listener);
  }

  close() {
    this.closed = true;
  }

  emitOpen() {
    this.onopen?.(new Event('open'));
  }

  emitMqtt(data: unknown) {
    const event = { data: JSON.stringify(data) } as MessageEvent;
    this.listeners.get('mqtt')?.forEach((listener) => listener(event));
    this.onmessage?.(event);
  }

  emitError() {
    this.onerror?.(new Event('error'));
  }
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const HISTORY = {
  items: [
    {
      id: '101',
      direction: 'in',
      topic: 'dm/v1/dev/up/channel/telemetry',
      kind: 'channel_data',
      channel: 'telemetry',
      payload: { temperature: 24.5, relay_on: false },
      outcome: 'ok',
      error: null,
      message_id: '11111111-1111-4111-8111-111111111111',
      command_id: null,
      recorded_at: '2026-12-19T10:42:01.320Z',
    },
    {
      id: '102',
      direction: 'out',
      topic: 'dm/v1/dev/down/command',
      kind: 'command',
      channel: null,
      payload: { name: 'set_relay', params: { on: true } },
      outcome: 'sent',
      error: null,
      message_id: null,
      command_id: '33333333-3333-4333-8333-333333333333',
      recorded_at: '2026-12-19T10:42:02.000Z',
    },
  ],
  has_more: false,
};

describe('MqttMonitor terminal', () => {
  beforeEach(() => {
    MockEventSource.instances = [];
    vi.stubGlobal('EventSource', MockEventSource);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('loads history, opens SSE after history and renders IN/OUT entries with filters', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(HISTORY));
    vi.stubGlobal('fetch', fetchMock);
    render(
      <MqttMonitor
        deviceId="dev-1"
        deviceCode="esp-001"
        deviceName="Serra"
        hardware="ESP8266"
      />,
    );
    expect(await screen.findByText(/dm\/v1\/dev\/up\/channel\/telemetry/)).toBeInTheDocument();
    expect(screen.getByText(/dm\/v1\/dev\/down\/command/)).toBeInTheDocument();
    expect(screen.getByText('ESP8266 · esp-001')).toBeInTheDocument();
    expect(screen.getByText('MQTT MONITOR')).toBeInTheDocument();
    expect(screen.getByText('CONNESSIONE…')).toBeInTheDocument();
    expect(
      screen.getByRole('log', {
        name: 'Messaggi MQTT in tempo reale per Serra, dal dispositivo e verso il dispositivo',
      }),
    ).toHaveAttribute('tabindex', '0');

    expect(MockEventSource.instances).toHaveLength(1);
    expect(MockEventSource.instances[0].url).toContain(
      '/api/v1/devices/dev-1/mqtt-monitor/stream?after_id=102',
    );
    act(() => MockEventSource.instances[0].emitOpen());
    expect(screen.getByText('LIVE')).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'IN' }));
    expect(screen.queryByText(/dm\/v1\/dev\/down\/command/)).not.toBeInTheDocument();
    expect(screen.getByText(/dm\/v1\/dev\/up\/channel\/telemetry/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'IN' })).toHaveAttribute('aria-pressed', 'true');

    await user.click(screen.getByRole('button', { name: 'OUT' }));
    expect(screen.getByText(/dm\/v1\/dev\/down\/command/)).toBeInTheDocument();
    expect(screen.queryByText(/dm\/v1\/dev\/up\/channel\/telemetry/)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'TUTTI' }));
    expect(screen.getByText(/dm\/v1\/dev\/up\/channel\/telemetry/)).toBeInTheDocument();
    expect(screen.getByText(/dm\/v1\/dev\/down\/command/)).toBeInTheDocument();
  });

  it('deduplicates events, pauses into a buffer, resumes, clears and downloads a log', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(HISTORY));
    vi.stubGlobal('fetch', fetchMock);
    const createObjectURL = vi.fn(() => 'blob:mqtt');
    const revokeObjectURL = vi.fn();
    vi.stubGlobal('URL', {
      ...URL,
      createObjectURL,
      revokeObjectURL,
    });
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => undefined);

    render(
      <MqttMonitor
        deviceId="dev-1"
        deviceCode="esp-001"
        deviceName="Serra"
        hardware="ESP8266"
      />,
    );
    await screen.findByText(/dm\/v1\/dev\/up\/channel\/telemetry/);
    const source = MockEventSource.instances[0];
    act(() => {
      source.emitOpen();
      source.emitMqtt({
        ...HISTORY.items[0],
        id: '103',
        direction: 'in',
        topic: 'dm/v1/dev/up/channel/events',
        payload: { severity: 'info' },
        error: null,
      });
      // Same id must not create a duplicate row.
      source.emitMqtt({
        ...HISTORY.items[0],
        id: '103',
        direction: 'in',
        topic: 'dm/v1/dev/up/channel/events',
      });
    });
    expect(screen.getAllByText(/dm\/v1\/dev\/up\/channel\/events/)).toHaveLength(1);
    expect(screen.getByText('3 messaggi')).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'PAUSA FLUSSO' }));
    expect(screen.getByText('IN PAUSA')).toBeInTheDocument();
    act(() => {
      source.emitMqtt({
        ...HISTORY.items[0],
        id: '104',
        direction: 'out',
        topic: 'dm/v1/dev/down/command',
        kind: 'command',
        payload: { name: 'set_relay' },
        outcome: 'sent',
      });
    });
    expect(screen.getByRole('button', { name: 'RIPRENDI (1)' })).toBeInTheDocument();
    expect(screen.queryByText('4 messaggi')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'RIPRENDI (1)' }));
    expect(screen.getByText('LIVE')).toBeInTheDocument();
    expect(screen.getByText('4 messaggi')).toBeInTheDocument();
    expect(screen.getAllByText(/dm\/v1\/dev\/down\/command/).length).toBeGreaterThanOrEqual(2);

    await user.click(screen.getByRole('button', { name: 'SCARICA LOG' }));
    expect(createObjectURL).toHaveBeenCalled();
    expect(clickSpy).toHaveBeenCalled();
    expect(screen.getByText('Log MQTT scaricato')).toBeInTheDocument();
    expect(screen.getByText('mqtt-monitor-esp-001.log · 4 messaggi')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'PULISCI' }));
    expect(
      screen.getByText('Nessun messaggio per questo dispositivo.'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/dm\/v1\/dev\/up\/channel\/telemetry/)).not.toBeInTheDocument();
  });

  it('renders rejected messages with ERR and amber error text without hiding them', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        items: [
          {
            ...HISTORY.items[0],
            id: '200',
            outcome: 'rejected',
            error: 'invalid_payload: Payload invalid (payload.temperature)',
            payload: { temperature: 'bad', secret: '********' },
          },
        ],
        has_more: true,
      }),
    );
    vi.stubGlobal('fetch', fetchMock);
    render(
      <MqttMonitor
        deviceId="dev-1"
        deviceCode="esp-001"
        deviceName="Serra"
        hardware="ESP8266"
      />,
    );
    expect(await screen.findByText(/rejected/)).toBeInTheDocument();
    expect(screen.getAllByText(/ERR/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/invalid_payload: Payload invalid/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Carica precedenti' })).toBeInTheDocument();
  });

  it('shows device not found without opening a stream', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ title: 'Not found', status: 404, code: 'device_not_found' }, 404),
    );
    vi.stubGlobal('fetch', fetchMock);
    render(
      <MqttMonitor
        deviceId="missing"
        deviceCode="esp-404"
        deviceName="Sconosciuto"
        hardware="ESP8266"
      />,
    );
    expect(await screen.findByText('Dispositivo non trovato.')).toBeInTheDocument();
    expect(MockEventSource.instances).toHaveLength(0);
    expect(screen.queryByRole('button', { name: 'Riprova' })).not.toBeInTheDocument();
  });
});


describe('MqttMonitor reconnect and polling fallback', () => {
  beforeEach(() => {
    MockEventSource.instances = [];
    vi.stubGlobal('EventSource', MockEventSource);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('shows the error bar after three stream failures and Riprova replays without duplicates', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(HISTORY));
    vi.stubGlobal('fetch', fetchMock);
    render(
      <MqttMonitor
        deviceId="dev-1"
        deviceCode="esp-001"
        deviceName="Serra"
        hardware="ESP8266"
      />,
    );
    await screen.findByText(/dm\/v1\/dev\/up\/channel\/telemetry/);
    act(() => MockEventSource.instances[0].emitError());
    await waitFor(() => expect(MockEventSource.instances).toHaveLength(2), { timeout: 1500 });
    act(() => MockEventSource.instances[1].emitError());
    await waitFor(() => expect(MockEventSource.instances).toHaveLength(3), { timeout: 2500 });
    act(() => MockEventSource.instances[2].emitError());
    expect(
      await screen.findByText('Connessione al flusso interrotta. Riconnessione automatica…'),
    ).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Riprova' }));
    await waitFor(() => expect(MockEventSource.instances).toHaveLength(4));
    expect(MockEventSource.instances[3].url).toContain('after_id=102');
    expect(
      screen.queryByText('Connessione al flusso interrotta. Riconnessione automatica…'),
    ).not.toBeInTheDocument();
    act(() => {
      MockEventSource.instances[3].emitOpen();
      MockEventSource.instances[3].emitMqtt(HISTORY.items[1]);
      MockEventSource.instances[3].emitMqtt({
        ...HISTORY.items[0],
        id: '103',
        topic: 'dm/v1/dev/up/channel/events',
      });
    });
    expect(screen.getByText('LIVE')).toBeInTheDocument();
    expect(screen.getAllByText(/dm\/v1\/dev\/down\/command/)).toHaveLength(1);
    expect(screen.getByText(/dm\/v1\/dev\/up\/channel\/events/)).toBeInTheDocument();
    expect(screen.getByText('3 messaggi')).toBeInTheDocument();
  });

  it('falls back to REST polling when EventSource is unavailable', async () => {
    vi.stubGlobal('EventSource', undefined);
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(HISTORY))
      .mockResolvedValueOnce(
        jsonResponse({
          ...HISTORY,
          items: [
            ...HISTORY.items,
            {
              ...HISTORY.items[0],
              id: '103',
              topic: 'dm/v1/dev/up/heartbeat',
              kind: 'heartbeat',
              payload: { uptime_s: 10 },
            },
          ],
        }),
      );
    vi.stubGlobal('fetch', fetchMock);
    render(
      <MqttMonitor
        deviceId="dev-1"
        deviceCode="esp-001"
        deviceName="Serra"
        hardware="ESP8266"
      />,
    );
    expect(await screen.findByText(/dm\/v1\/dev\/up\/heartbeat/)).toBeInTheDocument();
    expect(screen.getByText('LIVE')).toBeInTheDocument();
    expect(screen.getByText('3 messaggi')).toBeInTheDocument();
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2);
  });
});
