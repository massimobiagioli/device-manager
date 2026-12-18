import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { apiErrorMessage, getCommand, getDevice, retryCommand } from '../api';
import { CommandStatusBadge } from '../components/Badges';
import { formatDate, payloadPreview, statusLabel } from '../lib/format';
import { commandBlockMessage, deviceCommandBlockReason } from '../lib/deviceCommands';
import type { CommandDetail, DeviceDetail } from '../types';

const TIMELINE_STEPS: Array<{ key: string; label: string }> = [
  { key: 'pending', label: 'In attesa' },
  { key: 'sent', label: 'Inviato' },
  { key: 'acked', label: 'Confermato dal dispositivo' },
  { key: 'terminal', label: 'Esito finale' },
];

function stepDone(command: CommandDetail, key: string): boolean {
  if (key === 'pending') {
    return true;
  }
  if (key === 'sent') {
    return Boolean(command.sent_at);
  }
  if (key === 'acked') {
    return Boolean(command.acked_at);
  }
  return ['succeeded', 'failed', 'timeout'].includes(command.status);
}

function stepTime(command: CommandDetail, key: string): string | null {
  if (key === 'pending') {
    return command.issued_at;
  }
  if (key === 'sent') {
    return command.sent_at;
  }
  if (key === 'acked') {
    return command.acked_at;
  }
  return command.completed_at;
}

export function CommandPage() {
  const { id = '' } = useParams();
  const [command, setCommand] = useState<CommandDetail | null>(null);
  const [device, setDevice] = useState<DeviceDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const [retryConfirm, setRetryConfirm] = useState(false);
  const confirmRetryRef = useRef<HTMLButtonElement>(null);
  const navigate = useNavigate();

  const load = useCallback(async () => {
    try {
      const response = await getCommand(id);
      setCommand(response);
      setError(null);
      try {
        setDevice(await getDevice(response.device_id));
      } catch {
        setDevice(null);
      }
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nel caricamento del comando.'));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    setLoading(true);
    setCommand(null);
    setDevice(null);
    setError(null);
    setRetryConfirm(false);
    void load();
  }, [id, load]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'hidden') {
        void load();
      }
    }, 10000);
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    if (retryConfirm) {
      confirmRetryRef.current?.focus();
    }
  }, [retryConfirm]);

  useEffect(() => {
    if (retryConfirm && (!device || deviceCommandBlockReason(device) !== null)) {
      setRetryConfirm(false);
    }
  }, [retryConfirm, device]);

  if (loading && !command) {
    return (
      <p role="status" className="loading">
        Caricamento comando...
      </p>
    );
  }
  if (error && !command) {
    return (
      <div className="error-banner" role="alert">
        <p>{error}</p>
        <button type="button" className="secondary" onClick={() => void load()}>
          Riprova
        </button>
      </div>
    );
  }
  if (!command) {
    return (
      <div className="empty-state">
        <h1>Comando non trovato</h1>
        <p>Il comando richiesto non esiste o non è più disponibile.</p>
        <Link className="button-link" to="/devices">
          Torna ai dispositivi
        </Link>
      </div>
    );
  }

  const terminal = ['succeeded', 'failed', 'timeout'].includes(command.status);
  const retryable = command.status === 'failed' || command.status === 'timeout';
  const blockReason = device ? deviceCommandBlockReason(device) : null;
  const canSendNewCommand = device !== null && blockReason === null;

  const handleRetry = () => {
    setError(null);
    setRetryConfirm(true);
  };

  const confirmRetry = async () => {
    if (!command) {
      return;
    }
    setRetrying(true);
    setError(null);
    try {
      const accepted = await retryCommand(command.id);
      setRetryConfirm(false);
      navigate(`/commands/${accepted.command_id}`);
    } catch (err) {
      setError(apiErrorMessage(err, 'Impossibile creare il nuovo comando.'));
    } finally {
      setRetrying(false);
    }
  };

  return (
    <section aria-labelledby="command-heading" className="stack">
      <nav className="breadcrumbs" aria-label="Percorso">
        <Link to="/devices">Dispositivi</Link>
        <span aria-hidden="true">/</span>
        <Link to={`/devices/${command.device_id}`}>{device?.name || 'Dispositivo'}</Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{command.name}</span>
      </nav>

      <div className="page-header">
        <div>
          <p className="eyebrow">Dettaglio comando</p>
          <h1 id="command-heading">Comando {command.name}</h1>
          <p className="muted mono">
            <code>{command.id}</code>
          </p>
        </div>
        <div className="button-row page-actions">
          <CommandStatusBadge status={command.status} />
          <button type="button" className="secondary" onClick={() => void load()}>
            Aggiorna
          </button>
        </div>
      </div>
      {error && (
        <p className="error-banner" role="alert">
          {error}
        </p>
      )}

      <section className="panel" aria-labelledby="timeline-heading">
        <div className="section-header">
          <h2 id="timeline-heading">Ciclo di vita</h2>
          <span className="muted">Aggiornamento automatico ogni 10s</span>
        </div>
        <ol className="timeline" aria-label="Avanzamento del comando">
          {TIMELINE_STEPS.map((step) => {
            const done = stepDone(command, step.key);
            const isTerminal = step.key === 'terminal';
            const reached = done || (isTerminal && terminal);
            const failedTerminal =
              isTerminal && (command.status === 'failed' || command.status === 'timeout');
            const stepClass = failedTerminal
              ? 'timeline-failed'
              : reached
                ? 'timeline-done'
                : 'timeline-pending';
            const timeLabel = done
              ? formatDate(stepTime(command, step.key))
              : isTerminal
                ? `Scadenza ${formatDate(command.expires_at)}`
                : 'In attesa';
            return (
              <li key={step.key} className={stepClass}>
                <strong>
                  {isTerminal && terminal ? statusLabel(command.status) : step.label}
                </strong>
                <span className="muted">{timeLabel}</span>
              </li>
            );
          })}
        </ol>
      </section>

      <section className="panel" aria-labelledby="details-heading">
        <h2 id="details-heading">Dettagli</h2>
        <dl className="summary-grid">
          <div>
            <dt>Dispositivo</dt>
            <dd>
              <Link to={`/devices/${command.device_id}`}>
                <code>{command.device_id.slice(0, 8)}…</code>
              </Link>
            </dd>
          </div>
          <div>
            <dt>Emesso da</dt>
            <dd>{command.issued_by || '—'}</dd>
          </div>
          <div>
            <dt>Creato</dt>
            <dd>{formatDate(command.issued_at)}</dd>
          </div>
          <div>
            <dt>Scadenza</dt>
            <dd>{formatDate(command.expires_at)}</dd>
          </div>
          <div>
            <dt>Tentativi di invio</dt>
            <dd>{command.attempts}</dd>
          </div>
          <div>
            <dt>Descriptor usato</dt>
            <dd>
              {command.descriptor_id ? (
                <code title={command.descriptor_id}>{command.descriptor_id.slice(0, 8)}…</code>
              ) : (
                '—'
              )}
            </dd>
          </div>
          {command.retry_of_id && (
            <div>
              <dt>Ripetizione di</dt>
              <dd>
                <Link to={`/commands/${command.retry_of_id}`}>
                  <code>{command.retry_of_id.slice(0, 8)}…</code>
                </Link>
              </dd>
            </div>
          )}
        </dl>
        {Object.keys(command.params).length > 0 && (
          <>
            <h3>Parametri</h3>
            <pre className="code-block">{payloadPreview(command.params)}</pre>
          </>
        )}
        {command.result && (
          <>
            <h3>Risultato</h3>
            <pre className="code-block">{payloadPreview(command.result)}</pre>
          </>
        )}
        {command.error && (
          <>
            <h3>Errore</h3>
            <p className="error-banner">{command.error}</p>
          </>
        )}
        {command.late_result && (
          <div className="warning-banner" role="status">
            <strong>Risultato tardivo registrato</strong> dopo lo stato terminale{' '}
            {statusLabel(command.status)} ({formatDate(command.late_result_at)}). Lo stato
            terminale non è stato modificato.
            <pre className="code-block">{payloadPreview(command.late_result)}</pre>
          </div>
        )}
      </section>

      {terminal && (
        <section className="panel" aria-labelledby="retry-heading">
          <h2 id="retry-heading">Nuovo comando</h2>
          {canSendNewCommand ? (
            <>
              <p className="muted">
                I comandi non vengono ritentati automaticamente. Puoi inviare nuovamente un
                comando dal dispositivo: verrà creato un nuovo command_id.
              </p>
              {retryConfirm && (
                <div
                  className="confirm-panel"
                  role="alertdialog"
                  aria-labelledby="retry-confirm-title"
                  onKeyDown={(event) => {
                    if (event.key === 'Escape' && !retrying) {
                      setRetryConfirm(false);
                    }
                  }}
                >
                  <h3 id="retry-confirm-title">Creare un nuovo comando?</h3>
                  <p>
                    Verrà creato un nuovo comando <strong>{command.name}</strong> con un nuovo
                    command_id. Il comando originale resterà nella cronologia.
                  </p>
                  <div className="button-row">
                    <button
                      type="button"
                      className="primary"
                      ref={confirmRetryRef}
                      onClick={() => void confirmRetry()}
                      disabled={retrying}
                    >
                      {retrying ? 'Creazione...' : 'Crea nuovo comando'}
                    </button>
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => setRetryConfirm(false)}
                      disabled={retrying}
                    >
                      Annulla
                    </button>
                  </div>
                </div>
              )}
              <div className="button-row">
                <Link
                  className="button-link"
                  to={`/devices/${command.device_id}?command=${encodeURIComponent(command.name)}`}
                >
                  Invia nuovo comando
                </Link>
                {retryable && !retryConfirm && (
                  <button type="button" className="secondary" onClick={handleRetry}>
                    Riprova comando
                  </button>
                )}
              </div>
            </>
          ) : (
            <div className="command-blocked" role="status">
              {device && blockReason
                ? commandBlockMessage(blockReason)
                : 'Stato del dispositivo non disponibile: le azioni di invio sono disabilitate.'}
            </div>
          )}
        </section>
      )}
    </section>
  );
}
