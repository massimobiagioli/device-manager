import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DevicePage } from './DevicePage';
import { DevicesPage } from './DevicesPage';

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
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const DEVICE_A = {
  id: '11111111-1111-4111-8111-111111111111',
  hardware_uid: 'esp-a-00000001',
  name: 'Serra',
  hardware: 'ESP8266',
  firmware_version: '1.0.0',
  firmware_code: 'ESP826',
  is_virtual: false,
  status: 'active',
  online: true,
  state: 'online',
  compatible: true,
  last_seen_at: '2026-12-19T10:00:00Z',
  last_heartbeat_at: '2026-12-19T10:00:00Z',
  enrolled_at: '2026-12-19T09:00:00Z',
  updated_at: '2026-12-19T10:00:00Z',
  active_descriptor_id: null,
  descriptor_version: null,
};

const DEVICE_B = {
  ...DEVICE_A,
  id: '22222222-2222-4222-8222-222222222222',
  hardware_uid: 'mock-b-00000001',
  name: 'Banco MOCK',
  hardware: 'MOCK',
  firmware_code: 'MOCK01',
  is_virtual: true,
};

function historyFor(deviceId: string, topic: string) {
  return {
    items: [
      {
        id: `${deviceId.slice(0, 5)}101`,
        direction: 'in',
        topic,
        kind: 'channel_data',
        channel: 'telemetry',
        payload: { temperature: 24.5 },
        outcome: 'ok',
        error: null,
        message_id: '33333333-3333-4333-8333-333333333333',
        command_id: null,
        recorded_at: '2026-12-19T10:42:01.320Z',
      },
    ],
    has_more: false,
  };
}

describe('MQTT monitor integration', () => {
  beforeEach(() => {
    MockEventSource.instances = [];
    vi.stubGlobal('EventSource', MockEventSource);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('expands one device row at a time, aborts streams and closes on filter change', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/v1/hardware')) {
        return Promise.resolve(jsonResponse({ items: [], total: 0 }));
      }
      if (url.includes('/mqtt-monitor?')) {
        if (url.includes(DEVICE_A.id)) {
          return Promise.resolve(
            jsonResponse(historyFor(DEVICE_A.id, 'dm/v1/a/up/channel/telemetry')),
          );
        }
        if (url.includes(DEVICE_B.id)) {
          return Promise.resolve(
            jsonResponse(historyFor(DEVICE_B.id, 'dm/v1/b/up/channel/telemetry')),
          );
        }
      }
      if (url.includes('/api/v1/devices')) {
        return Promise.resolve(
          jsonResponse({ items: [DEVICE_A, DEVICE_B], total: 2, limit: 10, offset: 0 }),
        );
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <DevicesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Serra')).toBeInTheDocument();
    const toggleA = screen.getByRole('button', { name: 'MQTT monitor: Serra' });
    const toggleB = screen.getByRole('button', { name: 'MQTT monitor: Banco MOCK' });
    expect(toggleA).toHaveAttribute('aria-expanded', 'false');
    expect(toggleA).toHaveAttribute('aria-controls', `mqtt-monitor-${DEVICE_A.id}`);

    await user.click(toggleA);
    expect(await screen.findByText(/dm\/v1\/a\/up\/channel\/telemetry/)).toBeInTheDocument();
    expect(document.getElementById(`mqtt-monitor-${DEVICE_A.id}`)).not.toBeNull();
    expect(toggleA).toHaveAttribute('aria-expanded', 'true');
    expect(MockEventSource.instances).toHaveLength(1);
    expect(MockEventSource.instances[0].url).toContain(
      `/api/v1/devices/${DEVICE_A.id}/mqtt-monitor/stream`,
    );
    act(() => MockEventSource.instances[0].emitOpen());
    expect(screen.getByText('LIVE')).toBeInTheDocument();

    await user.click(toggleB);
    expect(await screen.findByText(/dm\/v1\/b\/up\/channel\/telemetry/)).toBeInTheDocument();
    expect(MockEventSource.instances).toHaveLength(2);
    expect(MockEventSource.instances[0].closed).toBe(true);
    expect(document.getElementById(`mqtt-monitor-${DEVICE_A.id}`)).toBeNull();
    expect(toggleA).toHaveAttribute('aria-expanded', 'false');
    expect(toggleB).toHaveAttribute('aria-expanded', 'true');

    await user.click(toggleB);
    expect(document.getElementById(`mqtt-monitor-${DEVICE_B.id}`)).toBeNull();
    expect(MockEventSource.instances[1].closed).toBe(true);
    expect(toggleB).toHaveAttribute('aria-expanded', 'false');

    await user.click(toggleA);
    await screen.findByText(/dm\/v1\/a\/up\/channel\/telemetry/);
    expect(MockEventSource.instances).toHaveLength(3);
    await user.selectOptions(screen.getByLabelText('Stato'), 'disabled');
    await waitFor(() => {
      expect(document.getElementById(`mqtt-monitor-${DEVICE_A.id}`)).toBeNull();
    });
    expect(MockEventSource.instances[2].closed).toBe(true);
    expect(toggleA).toHaveAttribute('aria-expanded', 'false');
  });

  it('keeps the detail accordion collapsed initially, closes with Esc and reconnects with cursor', async () => {
    const monitorUrl = `/api/v1/devices/${DEVICE_A.id}/mqtt-monitor?limit=200`;
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith(`/api/v1/devices/${DEVICE_A.id}`)) {
        return Promise.resolve(
          jsonResponse({
            ...DEVICE_A,
            active_descriptor: {
              id: '44444444-4444-4444-8444-444444444444',
              version: 1,
              schema_version: '1',
              hardware: 'ESP8266',
              firmware_version: '1.0.0',
              content_hash: 'abc',
              created_at: '2026-12-19T09:00:00Z',
              is_active: true,
              parsed: {
                robotfile: '1',
                name: 'serra',
                hardware: 'ESP8266',
                firmware_version: '1.0.0',
                heartbeat_interval_s: 30,
                channels: [],
                commands: [],
              },
            },
            last_command: null,
            simulator_device_id: null,
          }),
        );
      }
      if (url.includes(`/api/v1/devices/${DEVICE_A.id}/commands`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      if (url.includes(`/api/v1/devices/${DEVICE_A.id}/messages`)) {
        return Promise.resolve(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
      }
      if (url.includes('/mqtt-monitor?')) {
        return Promise.resolve(
          jsonResponse(historyFor(DEVICE_A.id, 'dm/v1/a/up/channel/telemetry')),
        );
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={[`/devices/${DEVICE_A.id}`]}>
        <Routes>
          <Route path="/devices/:id" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: 'Serra' })).toBeInTheDocument();
    const summary = screen.getByRole('button', { name: /MQTT monitor/ });
    expect(summary).toHaveAttribute('aria-expanded', 'false');
    expect(summary).toHaveTextContent('Mostra flusso');
    expect(screen.getByText('Flusso MQTT in tempo reale · tutti i messaggi IN/OUT del dispositivo.')).not.toBeVisible();
    expect(MockEventSource.instances).toHaveLength(0);
    expect(fetchMock.mock.calls.some((call) => String(call[0]) === monitorUrl)).toBe(false);

    await user.click(summary);
    expect(summary).toHaveAttribute('aria-expanded', 'true');
    expect(summary).toHaveTextContent('Nascondi flusso');
    expect(
      await screen.findByText(/dm\/v1\/a\/up\/channel\/telemetry/),
    ).toBeInTheDocument();
    expect(MockEventSource.instances).toHaveLength(1);
    expect(MockEventSource.instances[0].url).toContain('after_id=11111101');
    act(() => MockEventSource.instances[0].emitOpen());
    expect(screen.getByText('LIVE')).toBeInTheDocument();

    // Escape inside the terminal collapses and restores focus to the summary.
    fireEvent.keyDown(screen.getByRole('log'), { key: 'Escape' });
    expect(summary).toHaveAttribute('aria-expanded', 'false');
    expect(document.activeElement).toBe(summary);
    expect(MockEventSource.instances[0].closed).toBe(true);

    fetchMock.mockClear();
    await user.click(summary);
    expect(MockEventSource.instances).toHaveLength(2);
    expect(MockEventSource.instances[1].url).toContain('after_id=11111101');
    expect(fetchMock.mock.calls.some((call) => String(call[0]) === monitorUrl)).toBe(false);
    expect(screen.getByText(/dm\/v1\/a\/up\/channel\/telemetry/)).toBeInTheDocument();
    act(() => {
      MockEventSource.instances[1].emitOpen();
      MockEventSource.instances[1].emitMqtt({
        id: '11111101',
        direction: 'in',
        topic: 'dm/v1/a/up/channel/telemetry',
        kind: 'channel_data',
        channel: 'telemetry',
        payload: { temperature: 24.5 },
        outcome: 'ok',
        error: null,
        message_id: null,
        command_id: null,
        recorded_at: '2026-12-19T10:42:01.320Z',
      });
      MockEventSource.instances[1].emitMqtt({
        id: '11111102',
        direction: 'in',
        topic: 'dm/v1/a/up/heartbeat',
        kind: 'heartbeat',
        channel: null,
        payload: { uptime_s: 10 },
        outcome: 'ok',
        error: null,
        message_id: null,
        command_id: null,
        recorded_at: '2026-12-19T10:42:05.000Z',
      });
    });
    expect(screen.getAllByText(/dm\/v1\/a\/up\/channel\/telemetry/)).toHaveLength(1);
    expect(screen.getByText(/dm\/v1\/a\/up\/heartbeat/)).toBeInTheDocument();
    expect(screen.getByText('2 messaggi')).toBeInTheDocument();
  });
});
