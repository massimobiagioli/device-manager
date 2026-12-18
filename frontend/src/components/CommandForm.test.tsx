import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CommandForm } from './CommandForm';
import type { CommandDefinition } from '../types';

const DEVICE_ID = '11111111-1111-4111-8111-111111111111';

const COMMAND: CommandDefinition = {
  name: 'set_led',
  description: 'Accende o spegne il LED.',
  timeout_s: 10,
  params: [{ name: 'on', type: 'boolean', required: true }],
};

describe('CommandForm confirmation', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('focuses the confirmation panel, supports Escape and sends with CSRF header', async () => {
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
    const onSubmitted = vi.fn();
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <CommandForm deviceId={DEVICE_ID} command={COMMAND} onSubmitted={onSubmitted} />
      </MemoryRouter>,
    );

    expect(screen.queryByText('Questo comando non richiede parametri.')).not.toBeInTheDocument();
    expect(screen.getByText(/I campi contrassegnati con/)).toBeInTheDocument();
    const checkbox = screen.getByRole('checkbox', { name: /on/ });
    expect(checkbox).toHaveAttribute('aria-required', 'true');
    await user.click(checkbox);
    await user.click(screen.getByRole('button', { name: 'Prepara comando' }));
    const dialog = screen.getByRole('alertdialog', { name: 'Conferma invio' });
    expect(dialog).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Conferma invio' })).toHaveFocus();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Prepara comando' }));
    await user.click(screen.getByRole('button', { name: 'Conferma invio' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain(`/api/v1/devices/${DEVICE_ID}/commands`);
    expect(init.method).toBe('POST');
    expect(JSON.parse(String(init.body))).toEqual({ name: 'set_led', params: { on: true } });
    expect((init.headers as Headers).get('X-Device-Manager-CSRF')).toBe('1');
    expect(onSubmitted).toHaveBeenCalledTimes(1);
    expect(
      await screen.findByText('44444444-4444-4444-8444-444444444444'),
    ).toBeInTheDocument();
  });
});
