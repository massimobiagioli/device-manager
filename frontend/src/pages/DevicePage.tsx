import { useCallback, useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import {
  ApiError,
  getDevice,
  listCommands,
  listMessages,
  patchDeviceStatus,
} from '../api';
import { CommandForm } from '../components/CommandForm';
import { CommandStatusBadge, DeviceStatusBadge } from '../components/Badges';
import { formatDate, payloadPreview, statusLabel } from '../lib/format';
import type {
  CommandDetail,
  DeviceDetail,
  MessageItem,
  ParsedRobotFile,
} from '../types';

export function DevicePage() {
  const { id = '' } = useParams();
  const [searchParams] = useSearchParams();
  const requestedCommand = searchParams.get('command') || '';
  const [device, setDevice] = useState<DeviceDetail | null>(null);
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [messageTotal, setMessageTotal] = useState(0);
  const [commands, setCommands] = useState<CommandDetail[]>([]);
  const [channelFilter, setChannelFilter] = useState('');
  const [selectedCommand, setSelectedCommand] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadDevice = useCallback(async () => {
    try {
      const response = await getDevice(id);
      setDevice(response);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Errore nel caricamento del dispositivo.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  const loadCommands = useCallback(async () => {
    try {
      const response = await listCommands(id, { limit: 20 });
      setCommands(response.items);
    } catch {
      // The device-level error is shown by loadDevice; history failure is non-fatal.
    }
  }, [id]);

  const loadMessages = useCallback(async () => {
    try {
      const response = await listMessages(id, {
        channel: channelFilter || undefined,
        limit: 20,
      });
      setMessages(response.items);
      setMessageTotal(response.total);
    } catch {
      // Device error state covers connectivity; keep previous messages on transient failures.
    }
  }, [id, channelFilter]);

  useEffect(() => {
    setLoading(true);
    setDevice(null);
    void loadDevice();
    void loadCommands();
  }, [id, loadDevice, loadCommands]);

  useEffect(() => {
    void loadMessages();
  }, [loadMessages]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'hidden') {
        void loadDevice();
        void loadCommands();
        void loadMessages();
      }
    }, 10000);
    return () => window.clearInterval(timer);
  }, [loadDevice, loadCommands, loadMessages]);

  // Avoid refetching when only the cached device changes due to loadDevice's guard.
  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === 'visible') {
        void loadDevice();
        void loadCommands();
        void loadMessages();
      }
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, [loadDevice, loadCommands, loadMessages]);

  async function toggleStatus() {
    if (!device) {
      return;
    }
    setBusy(true);
    setActionError(null);
    try {
      const nextStatus = device.status === 'disabled' ? 'active' : 'disabled';
      const updated = await patchDeviceStatus(device.id, nextStatus);
      setDevice(updated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Modifica stato non riuscita.');
    } finally {
      setBusy(false);
    }
  }

  if (loading && !device) {
    return (
      <p role="status" className="loading">
        Caricamento dispositivo...
      </p>
    );
  }

  if (error && !device) {
    return (
      <div className="error-banner" role="alert">
        <p>{error}</p>
        <button type="button" onClick={() => void loadDevice()}>
          Riprova
        </button>
      </div>
    );
  }

  if (!device) {
    return <div className="empty-state">Dispositivo non trovato.</div>;
  }

  const descriptor: ParsedRobotFile | null = device.active_descriptor?.parsed || null;
  const channelNames = descriptor?.channels.map((channel) => channel.name) || [];
  const availableCommands = descriptor?.commands || [];
  const effectiveName =
    selectedCommand ||
    (availableCommands.some((item) => item.name === requestedCommand)
      ? requestedCommand
      : availableCommands[0]?.name || '');
  const currentCommand =
    availableCommands.find((item) => item.name === effectiveName) || availableCommands[0];

  return (
    <section aria-labelledby="device-heading" className="stack">
      <p>
        <Link to="/devices">← Tutti i dispositivi</Link>
      </p>
      <div className="page-header">
        <div>
          <h1 id="device-heading">{device.name}</h1>
          <p className="muted">
            {device.hardware_uid} · {device.hardware} · firmware {device.firmware_version}
          </p>
        </div>
        <div className="button-row">
          <DeviceStatusBadge device={device} />
          <button type="button" onClick={() => void toggleStatus()} disabled={busy}>
            {busy ? 'Aggiornamento...' : device.status === 'disabled' ? 'Abilita' : 'Disabilita'}
          </button>
          <button
            type="button"
            onClick={() => {
              void loadDevice();
              void loadCommands();
              void loadMessages();
            }}
          >
            Aggiorna
          </button>
        </div>
      </div>
      {actionError && (
        <p className="error-banner" role="alert">
          {actionError}
        </p>
      )}
      {error && (
        <p className="error-banner" role="alert">
          {error}
        </p>
      )}

      <section className="panel" aria-labelledby="overview-heading">
        <h2 id="overview-heading">Stato</h2>
        <dl className="summary-grid">
          <div>
            <dt>Stato registry</dt>
            <dd>{statusLabel(device.status)}</dd>
          </div>
          <div>
            <dt>Online</dt>
            <dd>{device.online ? 'Sì' : 'No'}</dd>
          </div>
          <div>
            <dt>Ultimo contatto</dt>
            <dd>{formatDate(device.last_seen_at)}</dd>
          </div>
          <div>
            <dt>Ultimo heartbeat</dt>
            <dd>{formatDate(device.last_heartbeat_at)}</dd>
          </div>
          <div>
            <dt>Descriptor attivo</dt>
            <dd>
              {device.active_descriptor
                ? `v${device.active_descriptor.version}`
                : 'Nessuno'}
            </dd>
          </div>
          <div>
            <dt>Ultimo comando</dt>
            <dd>
              {device.last_command ? (
                <Link to={`/commands/${device.last_command.id}`}>
                  {device.last_command.name} ({statusLabel(device.last_command.status)})
                </Link>
              ) : (
                '—'
              )}
            </dd>
          </div>
        </dl>
      </section>

      <section className="panel" aria-labelledby="descriptor-heading">
        <h2 id="descriptor-heading">Descriptor attivo</h2>
        {!device.active_descriptor || !descriptor ? (
          <p className="muted">Nessun descriptor attivo.</p>
        ) : (
          <>
            <p className="muted">
              Versione {device.active_descriptor.version} · hash{' '}
              <code>{device.active_descriptor.content_hash.slice(0, 16)}…</code> · heartbeat{' '}
              {descriptor.heartbeat_interval_s}s
            </p>
            <h3>Canali uplink</h3>
            {descriptor.channels.map((channel) => (
              <div className="subpanel" key={channel.name}>
                <h4>
                  {channel.name} <span className="muted">QoS {channel.qos}</span>
                </h4>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">Campo</th>
                        <th scope="col">Tipo</th>
                        <th scope="col">Obbligatorio</th>
                        <th scope="col">Vincoli</th>
                      </tr>
                    </thead>
                    <tbody>
                      {channel.fields.map((field) => (
                        <tr key={field.key}>
                          <td>{field.key}</td>
                          <td>{field.type}</td>
                          <td>{field.required ? 'Sì' : 'No'}</td>
                          <td>
                            {[
                              field.min !== undefined ? `min ${field.min}` : '',
                              field.max !== undefined ? `max ${field.max}` : '',
                              field.min_length !== undefined ? `min len ${field.min_length}` : '',
                              field.max_length !== undefined ? `max len ${field.max_length}` : '',
                              field.values ? `valori: ${field.values.join(', ')}` : '',
                              field.unit ? `unità ${field.unit}` : '',
                            ]
                              .filter(Boolean)
                              .join(' · ') || '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ))}
            <h3>Comandi dichiarati</h3>
            {availableCommands.length === 0 ? (
              <p className="muted">Nessun comando dichiarato.</p>
            ) : (
              <ul className="plain-list">
                {availableCommands.map((command) => (
                  <li key={command.name}>
                    <strong>{command.name}</strong> ({command.timeout_s}s){' '}
                    {command.description || ''}
                    {command.params.length > 0
                      ? ` · parametri: ${command.params
                          .map((param) => `${param.name || param.key}:${param.type}`)
                          .join(', ')}`
                      : ' · senza parametri'}
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </section>

      <section className="panel" aria-labelledby="command-heading">
        <h2 id="command-heading">Invia comando</h2>
        {currentCommand ? (
          <>
            <div className="field">
              <label htmlFor="command-select">Comando</label>
              <select
                id="command-select"
                value={currentCommand.name}
                onChange={(event) => setSelectedCommand(event.target.value)}
              >
                {availableCommands.map((command) => (
                  <option key={command.name} value={command.name}>
                    {command.name}
                  </option>
                ))}
              </select>
            </div>
            <CommandForm
              key={currentCommand.name}
              deviceId={device.id}
              command={currentCommand}
              onSubmitted={() => {
                void loadCommands();
                void loadDevice();
              }}
            />
          </>
        ) : (
          <p className="muted">Il descriptor attivo non dichiara comandi.</p>
        )}
      </section>

      <section className="panel" aria-labelledby="history-heading">
        <h2 id="history-heading">Cronologia comandi</h2>
        {commands.length === 0 ? (
          <p className="muted">Nessun comando inviato a questo dispositivo.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Comando</th>
                  <th scope="col">Stato</th>
                  <th scope="col">Creato</th>
                  <th scope="col">Inviato</th>
                  <th scope="col">Completato</th>
                </tr>
              </thead>
              <tbody>
                {commands.map((command) => (
                  <tr key={command.id}>
                    <td>
                      <Link to={`/commands/${command.id}`}>{command.name}</Link>
                      <div className="muted">
                        <code>{command.id.slice(0, 8)}…</code>
                      </div>
                    </td>
                    <td>
                      <CommandStatusBadge status={command.status} />
                    </td>
                    <td>{formatDate(command.issued_at)}</td>
                    <td>{formatDate(command.sent_at)}</td>
                    <td>{formatDate(command.completed_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel" aria-labelledby="messages-heading">
        <div className="section-header">
          <h2 id="messages-heading">Messaggi recenti</h2>
          <div className="field inline-field">
            <label htmlFor="channel-filter">Filtra canale</label>
            <select
              id="channel-filter"
              value={channelFilter}
              onChange={(event) => setChannelFilter(event.target.value)}
            >
              <option value="">Tutti i canali</option>
              {channelNames.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </div>
        </div>
        <p className="muted">{messageTotal} messaggi totali</p>
        {messages.length === 0 ? (
          <p className="muted">Nessun messaggio per questo filtro.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Quando</th>
                  <th scope="col">Tipo</th>
                  <th scope="col">Canale</th>
                  <th scope="col">Esito</th>
                  <th scope="col">Payload / errore</th>
                </tr>
              </thead>
              <tbody>
                {messages.map((message) => (
                  <tr key={message.id}>
                    <td>{formatDate(message.received_at)}</td>
                    <td>{message.kind}</td>
                    <td>{message.channel || '—'}</td>
                    <td>
                      <span
                        className={`badge ${
                          message.outcome === 'ok' ? 'badge-online' : 'badge-error'
                        }`}
                      >
                        {message.outcome}
                      </span>
                    </td>
                    <td>
                      <code className="payload">
                        {message.error || payloadPreview(message.payload)}
                      </code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </section>
  );
}
