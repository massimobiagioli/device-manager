import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  ApiError,
  apiUrl,
  createCommand,
  getCommand,
  getSimulatorAssistantStatus,
  listDevices,
  proposeSimulatorAssistant,
  retryCommand,
} from './api';

describe('api client', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('builds same-origin URLs with the configured base path', () => {
    expect(apiUrl('/api/v1/devices')).toBe('/api/v1/devices');
  });

  it('passes filters and parses device lists', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ items: [], total: 0, limit: 10, offset: 0 }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );
    vi.stubGlobal('fetch', fetchMock);
    const response = await listDevices({
      status: 'active',
      online: true,
      hardware: 'esp32',
      limit: 10,
      offset: 0,
    });
    expect(response.total).toBe(0);
    const calledUrl = fetchMock.mock.calls[0][0] as string;
    expect(calledUrl).toContain('/api/v1/devices?');
    expect(calledUrl).toContain('status=active');
    expect(calledUrl).toContain('online=true');
    expect(calledUrl).toContain('hardware=esp32');
  });

  it('turns RFC 7807 problems into ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            title: 'Device offline',
            status: 409,
            detail: 'Device is offline; command not queued.',
            code: 'device_offline',
          }),
          { status: 409, headers: { 'Content-Type': 'application/problem+json' } },
        ),
      ),
    );
    await expect(
      createCommand('11111111-1111-4111-8111-111111111111', {
        name: 'set_relay',
        params: { on: true },
      }),
    ).rejects.toMatchObject({
      name: 'ApiError',
      status: 409,
      code: 'device_offline',
      message: 'Device is offline; command not queued.',
    });
  });

  it('surfaces network errors with a readable problem', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')));
    await expect(getCommand('abc')).rejects.toBeInstanceOf(ApiError);
  });

  it('calls the explicit command retry endpoint with POST', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          command_id: '44444444-4444-4444-8444-444444444444',
          status: 'pending',
          expires_at: '2026-12-17T12:00:10Z',
        }),
        { status: 202, headers: { 'Content-Type': 'application/json' } },
      ),
    );
    vi.stubGlobal('fetch', fetchMock);
    const result = await retryCommand('33333333-3333-4333-8333-333333333333');
    expect(result.command_id).toBe('44444444-4444-4444-8444-444444444444');
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/commands/33333333-3333-4333-8333-333333333333/retry',
      expect.objectContaining({ method: 'POST', credentials: 'same-origin' }),
    );
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    const headers = init.headers as Headers;
    expect(headers.get('X-Device-Manager-CSRF')).toBe('1');
  });

  it('adds the CSRF header on unsafe requests but not on reads', async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
    );
    vi.stubGlobal('fetch', fetchMock);
    await listDevices();
    const getHeaders = (fetchMock.mock.calls[0][1] as RequestInit).headers as Headers;
    expect(getHeaders.get('X-Device-Manager-CSRF')).toBeNull();

    await createCommand('11111111-1111-4111-8111-111111111111', {
      name: 'set_relay',
      params: { on: true },
    });
    const postHeaders = (fetchMock.mock.calls[1][1] as RequestInit).headers as Headers;
    expect(postHeaders.get('X-Device-Manager-CSRF')).toBe('1');
  });
});


describe('simulator assistant api', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('reads status and posts multipart proposals with CSRF but no JSON content type', async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string) => {
      if (url.endsWith('/status')) {
        return new Response(
          JSON.stringify({
            provider: 'deepseek',
            model: 'deepseek-flash',
            ready: true,
            api_key_configured: true,
            error: null,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(
        JSON.stringify({
          provider: 'deepseek',
          model: 'deepseek-flash',
          summary: 'ok',
          notes: [],
          proposal: {
            name: 'p',
            hardware: 'ESP8266',
            firmware_version: '1.0.0',
            language: 'c',
            code: 'static const char ROBOTFILE_YAML[] = "robotfile: \\"1\\"";',
            circuit: { components: [], wires: [] },
          },
          compile: {
            success: true,
            language: 'c',
            artifact_id: 'a',
            checksum: 'b'.repeat(64),
            size_bytes: 1,
            compiler: 'simc',
            simulated: true,
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    });
    vi.stubGlobal('fetch', fetchMock);
    const status = await getSimulatorAssistantStatus();
    expect(status.model).toBe('deepseek-flash');
    const form = new FormData();
    form.append('prompt', 'Crea un LED');
    form.append('project', '{}');
    const response = await proposeSimulatorAssistant(form);
    expect(response.summary).toBe('ok');
    const [url, init] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(url).toBe('/api/v1/simulator/assistant/propose');
    expect(init.method).toBe('POST');
    expect(init.body).toBe(form);
    const headers = init.headers as Headers;
    expect(headers.get('X-Device-Manager-CSRF')).toBe('1');
    expect(headers.get('Content-Type')).toBeNull();
  });
});
