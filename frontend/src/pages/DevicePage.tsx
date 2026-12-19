import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import {
  apiErrorMessage,
  getDevice,
  getRobotfile,
  listCommands,
  listMessages,
  patchDeviceStatus,
  robotfileDownloadUrl,
} from '../api';
import { ActionMenu } from '../components/ActionMenu';
import { CommandForm } from '../components/CommandForm';
import { CommandStatusBadge, DeviceStatusBadge, DeviceTypeBadge } from '../components/Badges';
import { MessageDetails } from '../components/MessageDetails';
import { MqttMonitor } from '../components/MqttMonitor';
import { commandBlockMessage, deviceCommandBlockReason } from '../lib/deviceCommands';
import { CheckIcon, ChevronRightIcon, DownloadIcon, LockIcon, RefreshIcon, SimulatorIcon } from '../components/Icons';
import {
  fieldTypeLabel,
  formatDate,
  hardwareLabel,
  messageKindLabel,
  messageOutcomeLabel,
  statusLabel,
} from '../lib/format';
import type {
  CommandDetail,
  DeviceDetail,
  MessageItem,
  ParsedRobotFile,
} from '../types';

function outcomeBadgeClass(outcome: string): string {
  if (outcome === 'ok') {
    return 'badge-online';
  }
  if (outcome === 'duplicate') {
    return 'badge-neutral';
  }
  return 'badge-error';
}

export function DevicePage() {
  const { id = '' } = useParams();
  const [searchParams] = useSearchParams();
  const requestedCommand = searchParams.get('command') || '';
  const [device, setDevice] = useState<DeviceDetail | null>(null);
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [messageTotal, setMessageTotal] = useState(0);
  const [commands, setCommands] = useState<CommandDetail[]>([]);
  const [channelFilter, setChannelFilter] = useState('');
  const [outcomeFilter, setOutcomeFilter] = useState('');
  const [selectedCommand, setSelectedCommand] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [messagesError, setMessagesError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [statusConfirm, setStatusConfirm] = useState(false);
  const confirmStatusRef = useRef<HTMLButtonElement>(null);
  const activeDescriptorId = device?.active_descriptor?.id ?? null;
  const [robotfileText, setRobotfileText] = useState<string | null>(null);
  const [robotfileError, setRobotfileError] = useState<string | null>(null);
  const [robotfileLoading, setRobotfileLoading] = useState(false);
  const [monitorOpen, setMonitorOpen] = useState(false);
  const monitorTriggerRef = useRef<HTMLButtonElement>(null);

  const loadDevice = useCallback(async () => {
    try {
      const response = await getDevice(id);
      setDevice(response);
      setError(null);
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nel caricamento del dispositivo.'));
    } finally {
      setLoading(false);
    }
  }, [id]);

  const loadCommands = useCallback(async () => {
    try {
      const response = await listCommands(id, { limit: 20 });
      setCommands(response.items);
      setHistoryError(null);
    } catch (err) {
      setHistoryError(
        apiErrorMessage(err, 'Errore nel caricamento della cronologia comandi.'),
      );
    }
  }, [id]);

  const loadMessages = useCallback(async () => {
    try {
      const response = await listMessages(id, {
        channel: channelFilter || undefined,
        outcome: outcomeFilter || undefined,
        limit: 20,
      });
      setMessages(response.items);
      setMessageTotal(response.total);
      setMessagesError(null);
    } catch (err) {
      setMessagesError(
        apiErrorMessage(err, 'Errore nel caricamento dei messaggi recenti.'),
      );
    }
  }, [id, channelFilter, outcomeFilter]);

  useEffect(() => {
    setLoading(true);
    setDevice(null);
    setError(null);
    setActionError(null);
    setActionMessage(null);
    setStatusConfirm(false);
    setMonitorOpen(false);
    void loadDevice();
    void loadCommands();
  }, [id, loadDevice, loadCommands]);

  useEffect(() => {
    void loadMessages();
  }, [loadMessages]);

  useEffect(() => {
    setRobotfileText(null);
    setRobotfileError(null);
    setRobotfileLoading(false);
  }, [id, activeDescriptorId]);

  useEffect(() => {
    if (statusConfirm) {
      confirmStatusRef.current?.focus();
    }
  }, [statusConfirm]);

  useEffect(() => {
    setStatusConfirm(false);
  }, [device?.status, device?.compatible]);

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

  const loadRobotfile = useCallback(async () => {
    const descriptorId = device?.active_descriptor?.id;
    if (!device || !descriptorId) {
      return;
    }
    setRobotfileLoading(true);
    setRobotfileError(null);
    try {
      const content = await getRobotfile(device.id, descriptorId);
      setRobotfileText(content);
    } catch (err) {
      setRobotfileError(
        apiErrorMessage(err, 'Errore nel caricamento del RobotFile.'),
      );
    } finally {
      setRobotfileLoading(false);
    }
  }, [device]);

  function requestStatusChange() {
    if (!device || (device.compatible === false && device.status === 'disabled')) {
      return;
    }
    setActionError(null);
    setActionMessage(null);
    setStatusConfirm(true);
  }

  async function confirmStatusChange() {
    if (!device) {
      return;
    }
    setBusy(true);
    setActionError(null);
    try {
      const nextStatus = device.status === 'disabled' ? 'active' : 'disabled';
      const updated = await patchDeviceStatus(device.id, nextStatus);
      setDevice(updated);
      setStatusConfirm(false);
      setActionMessage(
        nextStatus === 'disabled' ? 'Dispositivo disabilitato.' : 'Dispositivo abilitato.',
      );
    } catch (err) {
      setActionError(apiErrorMessage(err, 'Modifica stato non riuscita.'));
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
        <button type="button" className="secondary" onClick={() => void loadDevice()}>
          Riprova
        </button>
      </div>
    );
  }

  if (!device) {
    return (
      <div className="empty-state">
        <h1>Dispositivo non trovato</h1>
        <p>Il dispositivo richiesto non esiste o non è più disponibile.</p>
        <Link className="button-link" to="/devices">
          Torna ai dispositivi
        </Link>
      </div>
    );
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
  const nextStatusLabel = device.status === 'disabled' ? 'Abilita' : 'Disabilita';
  const incompatible = device.compatible === false;
  const messagesFiltersActive = Boolean(channelFilter || outcomeFilter);
  const activeDescriptor = device.active_descriptor;
  const commandBlockReason = deviceCommandBlockReason(device) ?? (
    availableCommands.length === 0 ? 'no_commands' : null
  );
  const canSendCommands = commandBlockReason === null;

  return (
    <section aria-labelledby="device-heading" className="stack">
      <nav className="breadcrumbs" aria-label="Percorso">
        <Link to="/devices">Dispositivi</Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{device.name}</span>
      </nav>

      <div className="page-header">
        <div>
          <p className="eyebrow">Dettaglio dispositivo</p>
          <h1 id="device-heading">{device.name}</h1>
          <p className="muted">
            <code>{device.hardware_uid}</code> · {hardwareLabel(device.hardware)} · firmware{' '}
            {device.firmware_version}
            {device.firmware_code ? ` · codice ${device.firmware_code}` : ''}
          </p>
        </div>
        <div className="button-row page-actions">
          <DeviceTypeBadge isVirtual={Boolean(device.is_virtual)} />
          <DeviceStatusBadge device={device} />
          <ActionMenu
            ariaLabel={`Azioni dispositivo ${device.name}`}
            menuAriaLabel={`Azioni per ${device.name}`}
            items={[
              ...(device.is_virtual && device.simulator_device_id
                ? [
                    {
                      id: 'open-simulator',
                      label: 'Apri nel simulatore',
                      icon: <SimulatorIcon />,
                      to: `/simulator?virtual=${device.simulator_device_id}`,
                    },
                  ]
                : []),
              {
                id: 'status',
                label: busy ? 'Aggiornamento...' : nextStatusLabel,
                icon: device.status === 'disabled' ? <CheckIcon /> : <LockIcon />,
                onSelect: requestStatusChange,
                disabled: busy || (incompatible && device.status === 'disabled'),
                title:
                  incompatible && device.status === 'disabled'
                    ? 'Hardware o firmware non attivo nel catalogo: il dispositivo non può essere abilitato.'
                    : undefined,
              },
              {
                id: 'refresh',
                label: 'Aggiorna',
                icon: <RefreshIcon />,
                dividerBefore: true,
                onSelect: () => {
                  void loadDevice();
                  void loadCommands();
                  void loadMessages();
                },
              },
            ]}
          />
        </div>
      </div>

      {statusConfirm && (
        <section
          className="confirm-panel"
          role="alertdialog"
          aria-labelledby="status-confirm-title"
          onKeyDown={(event) => {
            if (event.key === 'Escape' && !busy) {
              setStatusConfirm(false);
            }
          }}
        >
          <h2 id="status-confirm-title">
            {device.status === 'disabled'
              ? 'Abilitare questo dispositivo?'
              : 'Disabilitare questo dispositivo?'}
          </h2>
          <p>
            {device.status === 'disabled'
              ? 'Il dispositivo tornerà attivo nel registry e potrà ricevere comandi.'
              : 'Il dispositivo non potrà ricevere nuovi comandi finché non verrà riabilitato. I dati storici restano disponibili.'}
          </p>
          <div className="button-row">
            <button
              type="button"
              className={device.status === 'disabled' ? 'primary' : 'danger'}
              ref={confirmStatusRef}
              onClick={() => void confirmStatusChange()}
              disabled={busy || (device.status === 'disabled' && incompatible)}
            >
              {busy
                ? 'Aggiornamento...'
                : device.status === 'disabled'
                  ? 'Conferma abilitazione'
                  : 'Conferma disabilitazione'}
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => setStatusConfirm(false)}
              disabled={busy}
            >
              Annulla
            </button>
          </div>
        </section>
      )}

      {actionError && (
        <p className="error-banner" role="alert">
          {actionError}
        </p>
      )}
      {actionMessage && (
        <p className="success-banner" role="status">
          {actionMessage}
        </p>
      )}
      {error && (
        <p className="error-banner" role="alert">
          {error}
        </p>
      )}

      <section className="panel" aria-labelledby="overview-heading">
        <div className="section-header">
          <h2 id="overview-heading">Stato</h2>
          <span className="muted">Aggiornamento automatico ogni 10s</span>
        </div>
        <dl className="summary-grid">
          <div>
            <dt>Stato registry</dt>
            <dd>{statusLabel(device.status)}</dd>
          </div>
          <div>
            <dt>Tipo</dt>
            <dd>
              <DeviceTypeBadge isVirtual={Boolean(device.is_virtual)} />
            </dd>
          </div>
          <div>
            <dt>Codice dispositivo</dt>
            <dd>
              <code>{device.hardware_uid}</code>
            </dd>
          </div>
          <div>
            <dt>Hardware</dt>
            <dd>{hardwareLabel(device.hardware)}</dd>
          </div>
          <div>
            <dt>Firmware</dt>
            <dd>
              {device.firmware_version}
              {device.firmware_code ? ` · Codice ${device.firmware_code}` : ''}
            </dd>
          </div>
          <div>
            <dt>Online</dt>
            <dd>
              <span className={`inline-status ${device.online ? 'is-online' : 'is-offline'}`}>
                {device.online ? 'Sì' : 'No'}
              </span>
            </dd>
          </div>
          <div>
            <dt>Compatibilità</dt>
            <dd>
              <span className={`badge ${incompatible ? 'badge-error' : 'badge-online'}`}>
                <span className="status-dot" aria-hidden="true" />
                {incompatible ? 'Non compatibile' : 'Compatibile'}
              </span>
            </dd>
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

      {incompatible ? (
        <div className="warning-banner" role="status">
          <strong>Dispositivo non compatibile.</strong> Hardware o firmware non sono attivi nel
          catalogo: il dispositivo è disabilitato dal sistema e non può essere riabilitato a mano
          finché l’hardware e il firmware non tornano attivi.
        </div>
      ) : (
        (device.status === 'disabled' || !device.online) && (
          <div className="warning-banner" role="status">
            <strong>
              {device.status === 'disabled' ? 'Dispositivo disabilitato.' : 'Dispositivo offline.'}
            </strong>{' '}
            {device.status === 'disabled'
              ? 'I nuovi comandi verranno rifiutati finché non viene abilitato dal registry.'
              : 'I nuovi comandi sono bloccati finché il dispositivo non torna online.'}
          </div>
        )
      )}


      <section
        className={`panel mqtt-panel detail-accordion${monitorOpen ? ' is-open' : ''}`}
        aria-labelledby="mqtt-monitor-title"
        onKeyDown={(event) => {
          if (event.key === 'Escape' && monitorOpen) {
            setMonitorOpen(false);
            monitorTriggerRef.current?.focus();
          }
        }}
      >
        <button
          type="button"
          className="mqtt-summary"
          ref={monitorTriggerRef}
          aria-expanded={monitorOpen}
          aria-controls="device-mqtt-monitor-body"
          onClick={() => setMonitorOpen((open) => !open)}
        >
          <span className="mqtt-summary-main">
            <span id="mqtt-monitor-title" className="mqtt-summary-title">
              MQTT monitor
            </span>
            <span className="mqtt-summary-meta">
              Tutti i messaggi IN/OUT del dispositivo in tempo reale
            </span>
          </span>
          <span className="accordion-affordance">
            <span>{monitorOpen ? 'Nascondi flusso' : 'Mostra flusso'}</span>
            <span className="accordion-chevron" aria-hidden="true">
              <ChevronRightIcon />
            </span>
          </span>
        </button>
        <div
          id="device-mqtt-monitor-body"
          className="mqtt-body"
          hidden={!monitorOpen}
        >
          <MqttMonitor
            deviceId={device.id}
            deviceCode={device.hardware_uid}
            deviceName={device.name}
            hardware={device.hardware}
            variant="panel"
            enabled={monitorOpen}
          />
        </div>
      </section>

      <section className="panel robotfile-panel" aria-labelledby="robotfile-heading">
        <div className="section-header robotfile-header">
          <div>
            <h2 id="robotfile-heading">RobotFile</h2>
            {activeDescriptor && descriptor ? (
              <p className="muted robotfile-meta">
                {descriptor.name} · versione {activeDescriptor.version} · hash{' '}
                <code title={activeDescriptor.content_hash}>
                  {activeDescriptor.content_hash.slice(0, 12)}…
                </code>
              </p>
            ) : (
              <p className="muted">Nessun RobotFile attivo per questo dispositivo.</p>
            )}
          </div>
          {activeDescriptor && descriptor && (
            <a
              className="button-link secondary robotfile-download"
              href={robotfileDownloadUrl(device.id, activeDescriptor.id)}
            >
              <DownloadIcon />
              Scarica RobotFile
            </a>
          )}
        </div>
        {activeDescriptor && descriptor && (
          <details
            className="robotfile-details"
            onToggle={(event) => {
              if (event.currentTarget.open && robotfileText === null && !robotfileLoading) {
                void loadRobotfile();
              }
            }}
          >
            <summary className="robotfile-summary">
              <span>Visualizza contenuto</span>
              <ChevronRightIcon className="details-chevron" />
            </summary>
            <div className="robotfile-body">
              {robotfileLoading && (
                <p className="muted" role="status">
                  Caricamento RobotFile...
                </p>
              )}
              {robotfileError && (
                <div className="error-banner" role="alert">
                  <p>{robotfileError}</p>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => void loadRobotfile()}
                  >
                    Riprova
                  </button>
                </div>
              )}
              {robotfileText !== null && (
                <div
                  className="message-payload-wrap robotfile-content"
                  role="region"
                  aria-label={`Contenuto RobotFile ${descriptor.name} versione ${activeDescriptor.version}`}
                  tabIndex={0}
                >
                  <pre className="message-payload">{robotfileText}</pre>
                </div>
              )}
            </div>
          </details>
        )}
      </section>

      <section className="panel command-panel" aria-labelledby="command-heading">
        <div className="section-header">
          <h2 id="command-heading">Invia comando</h2>
          <span className="muted">
            {canSendCommands ? 'Conferma esplicita prima dell’invio' : 'Invio non disponibile'}
          </span>
        </div>
        {commandBlockReason ? (
          <div className="command-blocked" role="status">
            {commandBlockMessage(commandBlockReason)}
          </div>
        ) : currentCommand ? (
          <>
            <div className="field command-select-field">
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
        <div className="section-header">
          <h2 id="history-heading">Cronologia comandi</h2>
          {commands.length > 0 && (
            <span className="muted">{commands.length} comandi recenti</span>
          )}
        </div>
        {historyError && (
          <p className="error-banner" role="alert">
            {historyError}
          </p>
        )}
        {commands.length === 0 ? (
          <div className="empty-inline">
            <p className="muted">Nessun comando inviato a questo dispositivo.</p>
            {canSendCommands && currentCommand && (
              <a className="button-link secondary" href="#command-heading">
                Vai a Invia comando
              </a>
            )}
          </div>
        ) : (
          <div
            className="table-wrap"
            role="region"
            aria-label="Cronologia comandi"
            tabIndex={0}
          >
            <table>
              <caption className="sr-only">Cronologia comandi del dispositivo</caption>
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
                      <Link className="entity-link" to={`/commands/${command.id}`}>
                        {command.name}
                      </Link>
                      <div className="muted mono">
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
        <div className="section-header messages-header">
          <div>
            <h2 id="messages-heading">Messaggi recenti</h2>
            <p className="muted">
              {messages.length > 0
                ? `Mostrati ${messages.length} di ${messageTotal} messaggi`
                : `${messageTotal} messaggi totali`}
            </p>
          </div>
          <div className="filters-inline">
            <div className="field inline-field">
              <label htmlFor="channel-filter">Canale</label>
              <select
                id="channel-filter"
                value={channelFilter}
                onChange={(event) => setChannelFilter(event.target.value)}
              >
                <option value="">Tutti</option>
                {channelNames.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            <div className="field inline-field">
              <label htmlFor="outcome-filter">Esito</label>
              <select
                id="outcome-filter"
                value={outcomeFilter}
                onChange={(event) => setOutcomeFilter(event.target.value)}
              >
                <option value="">Tutti</option>
                <option value="ok">Accettato</option>
                <option value="rejected">Rifiutato</option>
              </select>
            </div>
            {messagesFiltersActive && (
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  setChannelFilter('');
                  setOutcomeFilter('');
                }}
              >
                Azzera filtri
              </button>
            )}
          </div>
        </div>
        {messagesError && (
          <p className="error-banner" role="alert">
            {messagesError}
          </p>
        )}
        {messages.length === 0 ? (
          <p className="muted">
            {messagesFiltersActive
              ? 'Nessun messaggio corrisponde ai filtri selezionati.'
              : 'Nessun messaggio ricevuto da questo dispositivo.'}
          </p>
        ) : (
          <div
            className="table-wrap"
            role="region"
            aria-label="Messaggi recenti"
            tabIndex={0}
          >
            <table className="messages-table">
              <caption className="sr-only">Messaggi recenti del dispositivo</caption>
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
                    <td>{messageKindLabel(message.kind)}</td>
                    <td>{message.channel || '—'}</td>
                    <td>
                      <span className={`badge ${outcomeBadgeClass(message.outcome)}`}>
                        {messageOutcomeLabel(message.outcome)}
                      </span>
                    </td>
                    <td className="message-detail-cell">
                      <MessageDetails message={message} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <details className="panel descriptor-panel">
        <summary className="descriptor-summary">
          <span className="descriptor-title" id="descriptor-heading">
            Descriptor attivo
          </span>
          <span className="muted">
            {device.active_descriptor && descriptor
              ? `v${device.active_descriptor.version} · ${descriptor.channels.length} ${
                  descriptor.channels.length === 1 ? 'canale' : 'canali'
                } · ${availableCommands.length} ${
                  availableCommands.length === 1 ? 'comando' : 'comandi'
                }`
              : 'Nessun descriptor attivo'}
          </span>
        </summary>
        {!device.active_descriptor || !descriptor ? (
          <p className="muted descriptor-body">Nessun descriptor attivo.</p>
        ) : (
          <div className="descriptor-body">
            <p className="muted">
              Versione {device.active_descriptor.version} · hash{' '}
              <code title={device.active_descriptor.content_hash}>
                {device.active_descriptor.content_hash.slice(0, 16)}…
              </code>{' '}
              · heartbeat {descriptor.heartbeat_interval_s}s
            </p>
            <h3>Canali uplink</h3>
            {descriptor.channels.map((channel) => (
              <div className="subpanel" key={channel.name}>
                <h4>
                  {channel.name} <span className="muted">QoS {channel.qos}</span>
                </h4>
                <div
                  className="table-wrap"
                  role="region"
                  aria-label={`Campi canale ${channel.name}`}
                  tabIndex={0}
                >
                  <table>
                    <caption className="sr-only">
                      Campi del canale {channel.name}
                    </caption>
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
                          <td>{fieldTypeLabel(field.type)}</td>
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
                          .map(
                            (param) =>
                              `${param.name || param.key}:${fieldTypeLabel(param.type)}`,
                          )
                          .join(', ')}`
                      : ''}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </details>
    </section>
  );
}
