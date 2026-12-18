import { useEffect, useRef, useState } from 'react';
import { apiErrorMessage, apiUrl, createSimulatorPlaybook } from '../api';
import { hardwareLabel } from '../lib/format';
import type {
  SimulatorPlaybookResponse,
  SimulatorProject,
} from './types';

interface PlaybookPanelProps {
  open: boolean;
  project: SimulatorProject;
  onClose: () => void;
}

export function PlaybookPanel({ open, project, onClose }: PlaybookPanelProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SimulatorPlaybookResponse | null>(null);
  const [retryTick, setRetryTick] = useState(0);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const empty = project.components.length === 0;

  useEffect(() => {
    if (!open) {
      return;
    }
    headingRef.current?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [onClose, open]);

  useEffect(() => {
    if (!open) {
      setResult(null);
      setError(null);
      setLoading(false);
      return;
    }
    if (project.components.length === 0) {
      setResult(null);
      setError(null);
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setResult(null);
    createSimulatorPlaybook({
      name: project.name.trim() || 'Progetto simulatore',
      hardware: project.hardware,
      firmware_version: project.firmwareVersion,
      language: project.language,
      code: project.code,
      components: project.components,
      wires: project.wires,
      simulator_device_id: project.virtualDeviceId || null,
    })
      .then((response) => {
        if (!cancelled) {
          setResult(response);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(
            apiErrorMessage(err, 'Impossibile preparare il Playbook del circuito.'),
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
    // Regenerate when the dialog opens or the user explicitly retries.
    // The current project snapshot is captured at that moment.
  }, [open, retryTick]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="flash-overlay playbook-overlay"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        className="flash-dialog playbook-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="playbook-panel-title"
      >
        <div className="flash-header">
          <div>
            <p className="eyebrow">Libretto di montaggio</p>
            <h2 id="playbook-panel-title" ref={headingRef} tabIndex={-1}>
              Playbook del circuito
            </h2>
          </div>
          <button
            type="button"
            className="secondary"
            onClick={onClose}
            aria-label="Chiudi Playbook"
          >
            Chiudi
          </button>
        </div>

        <p className="muted playbook-lead">
          Generiamo la distinta dei componenti e le istruzioni passo passo in stile LEGO.
          Puoi aprire il libretto in una nuova scheda o scaricarlo in PDF.
        </p>

        {empty && (
          <p className="warning-banner" role="status">
            Aggiungi almeno un componente per generare il Playbook.
          </p>
        )}

        {loading && (
          <p className="loading" role="status">
            Preparo il Playbook...
          </p>
        )}

        {error && (
          <div className="error-banner" role="alert">
            <p>{error}</p>
            <button
              type="button"
              className="secondary"
              onClick={() => setRetryTick((value) => value + 1)}
            >
              Riprova
            </button>
          </div>
        )}

        {result && (
          <>
            <dl className="summary-grid playbook-summary">
              <div>
                <dt>Progetto</dt>
                <dd>{result.project_name}</dd>
              </div>
              <div>
                <dt>Scheda</dt>
                <dd>{result.hardware_label || hardwareLabel(result.hardware)}</dd>
              </div>
              <div>
                <dt>Firmware</dt>
                <dd>{result.firmware_version}</dd>
              </div>
              <div>
                <dt>Kit</dt>
                <dd>
                  {result.kit_count} pezzi · {result.steps_count} passi
                </dd>
              </div>
            </dl>

            {result.warnings.length > 0 && (
              <p className="warning-banner" role="status">
                {result.warnings.join(' ')}
              </p>
            )}

            <div className="playbook-kit" aria-label="Distinta dei componenti">
              {result.kit.map((group) => (
                <section key={group.id} className="playbook-kit-group">
                  <h3>{group.title}</h3>
                  <ul>
                    {group.items.map((item) => (
                      <li key={`${group.id}-${item.id}`} className={item.extra ? 'is-extra' : ''}>
                        <span>
                          <strong>{item.label}</strong> ×{item.quantity}
                          <small>{item.detail}</small>
                        </span>
                        {item.extra && <span className="badge badge-neutral">extra</span>}
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </div>

            <p className="muted playbook-meta">
              Revisione {result.revision} · salvato in MagicBox storage · {result.kit_count}{' '}
              pezzi · {result.steps_count} passi
            </p>

            <div className="button-row playbook-actions">
              <a
                className="button-link secondary"
                href={apiUrl(result.pdf_url)}
                download={result.pdf_filename}
              >
                Scarica PDF
              </a>
              <a
                className="button-link primary"
                href={apiUrl(result.html_url)}
                target="_blank"
                rel="noopener noreferrer"
              >
                Apri in nuova scheda
              </a>
            </div>
            <p className="muted playbook-note">
              Il Playbook si aggiorna automaticamente quando cambi circuito o firmware:
              alla prossima apertura viene creata una nuova revisione.
            </p>
          </>
        )}
      </div>
    </div>
  );
}
