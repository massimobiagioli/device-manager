import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ApiError, getCommand, retryCommand } from '../api';
import { CommandStatusBadge } from '../components/Badges';
import { formatDate, payloadPreview, statusLabel } from '../lib/format';
import type { CommandDetail } from '../types';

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
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const navigate = useNavigate();

  const load = useCallback(async () => {
    try {
      const response = await getCommand(id);
      setCommand(response);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Errore nel caricamento del comando.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    setLoading(true);
    setCommand(null);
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
        <button type="button" onClick={() => void load()}>
          Riprova
        </button>
      </div>
    );
  }
  if (!command) {
    return <div className="empty-state">Comando non trovato.</div>;
  }

  const terminal = ['succeeded', 'failed', 'timeout'].includes(command.status);
  const retryable = command.status === 'failed' || command.status === 'timeout';

  const handleRetry = async () => {
    if (
      !window.confirm(
        `Creare un nuovo comando ${command.name} per questo dispositivo? Verrà generato un nuovo command_id.`,
      )
    ) {
      return;
    }
    setRetrying(true);
    setError(null);
    try {
      const accepted = await retryCommand(command.id);
      navigate(`/commands/${accepted.command_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Impossibile creare il nuovo comando.');
    } finally {
      setRetrying(false);
    }
  };

  return (
    <section aria-labelledby="command-heading" className="stack">
      <p>
        <Link to={`/devices/${command.device_id}`}>← Torna al dispositivo</Link>
      </p>
      <div className="page-header">
        <div>
          <h1 id="command-heading">Comando {command.name}</h1>
          <p className="muted">
            <code>{command.id}</code>
          </p>
        </div>
        <div className="button-row">
          <CommandStatusBadge status={command.status} />
          <button type="button" onClick={() => void load()}>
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
        <h2 id="timeline-heading">Ciclo di vita</h2>
        <ol className="timeline">
          {TIMELINE_STEPS.map((step) => {
            const done = stepDone(command, step.key);
            const reached = done || (step.key === 'terminal' && terminal);
            return (
              <li key={step.key} className={reached ? 'timeline-done' : 'timeline-pending'}>
                <strong>
                  {step.key === 'terminal' && terminal
                    ? statusLabel(command.status)
                    : step.label}
                </strong>
                <span className="muted">
                  {done ? formatDate(stepTime(command, step.key)) : step.key === 'terminal' ? formatDate(command.expires_at) + ' (scadenza)' : 'In attesa'}
                </span>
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
              <Link to={`/devices/${command.device_id}`}>{command.device_id}</Link>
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
            <dd>{command.descriptor_id || '—'}</dd>
          </div>
          {command.retry_of_id && (
            <div>
              <dt>Ripetizione di</dt>
              <dd>
                <Link to={`/commands/${command.retry_of_id}`}>{command.retry_of_id}</Link>
              </dd>
            </div>
          )}
        </dl>
        <h3>Parametri</h3>
        <pre className="code-block">{payloadPreview(command.params)}</pre>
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
          <p className="muted">
            I comandi non vengono ritentati automaticamente. Puoi inviare nuovamente un comando
            dal dispositivo: verrà creato un nuovo command_id.
          </p>
          <div className="button-row">
            {retryable && (
              <button type="button" onClick={() => void handleRetry()} disabled={retrying}>
                {retrying ? 'Creazione...' : 'Riprova comando'}
              </button>
            )}
            <Link
              className="button-link"
              to={`/devices/${command.device_id}?command=${encodeURIComponent(command.name)}`}
            >
              Invia nuovo comando
            </Link>
          </div>
        </section>
      )}
    </section>
  );
}
