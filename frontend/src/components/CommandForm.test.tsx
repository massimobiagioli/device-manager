import { render, screen, waitFor, within } from '@testing-library/react';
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
    const toggle = screen.getByRole('switch', { name: /on/ });
    expect(toggle).toHaveAttribute('aria-required', 'true');
    expect(toggle.closest('.switch-control')).not.toBeNull();
    await user.click(toggle);
    await user.click(screen.getByRole('button', { name: 'Prepara comando' }));
    const dialog = screen.getByRole('alertdialog', { name: 'Conferma invio' });
    expect(dialog).toBeInTheDocument();
    expect(dialog).toHaveTextContent("Confermi l'invio del comando set_led?");
    expect(dialog).not.toHaveTextContent('con parametri');
    expect(within(dialog).getByText(/Parametri/)).toHaveTextContent('on: true');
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

describe('CommandForm confirmation without parameters', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('does not mention empty or braces for a command with no parameters', async () => {
    const command: CommandDefinition = {
      name: 'read_sensor',
      description: 'Request an immediate sensor reading.',
      timeout_s: 5,
      params: [],
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          command_id: '55555555-5555-4555-8555-555555555555',
          status: 'pending',
          expires_at: '2026-12-17T12:00:10Z',
        }),
        { status: 202, headers: { 'Content-Type': 'application/json' } },
      ),
    );
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <CommandForm deviceId={DEVICE_ID} command={command} onSubmitted={vi.fn()} />
      </MemoryRouter>,
    );

    expect(screen.getByText('Questo comando non richiede parametri.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Prepara comando' }));
    const dialog = screen.getByRole('alertdialog', { name: 'Conferma invio' });
    expect(dialog).toHaveTextContent("Confermi l'invio del comando read_sensor?");
    expect(dialog).not.toHaveTextContent('con parametri');
    expect(dialog).not.toHaveTextContent('{}');
    expect(within(dialog).queryByText(/Parametri/)).not.toBeInTheDocument();
  });
});

describe('CommandForm validation and server error handling', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('uses custom validation without native browser popups and closes confirmation on server error', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          status: 409,
          title: 'Device offline',
          detail: 'Device is offline; command not queued.',
          code: 'device_offline',
        }),
        { status: 409, headers: { 'Content-Type': 'application/problem+json' } },
      ),
    );
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <CommandForm deviceId={DEVICE_ID} command={COMMAND} onSubmitted={vi.fn()} />
      </MemoryRouter>,
    );
    const form = screen.getByRole('form', { name: 'Comando set_led' });
    expect(form).toHaveAttribute('novalidate');
    await user.click(screen.getByRole('switch', { name: 'on' }));
    await user.click(screen.getByRole('button', { name: 'Prepara comando' }));
    expect(screen.getByRole('alertdialog', { name: 'Conferma invio' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Conferma invio' }));
    expect(
      await screen.findByText('Il dispositivo è offline.'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Prepara comando' })).toBeInTheDocument();
  });
});
