import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, apiUrl, createCommand, getCommand, listDevices } from './api';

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
});
