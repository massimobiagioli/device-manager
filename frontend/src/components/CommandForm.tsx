import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, createCommand } from '../api';
import type { CommandDefinition, FieldDefinition } from '../types';

interface CommandFormProps {
  deviceId: string;
  command: CommandDefinition;
  onSubmitted: () => void;
}

interface ValidationResult {
  payload: Record<string, unknown>;
  errors: Record<string, string>;
}

function paramKey(param: FieldDefinition): string {
  return param.name || param.key || '';
}

function initialValue(param: FieldDefinition): string | boolean {
  if (param.type === 'boolean') {
    return false;
  }
  if (param.type === 'enum' && param.values && param.values.length > 0) {
    return String(param.values[0]);
  }
  return '';
}

function validate(
  command: CommandDefinition,
  values: Record<string, string | boolean>,
): ValidationResult {
  const payload: Record<string, unknown> = {};
  const errors: Record<string, string> = {};
  for (const param of command.params) {
    const key = paramKey(param);
    const raw = values[key];
    if (param.type === 'boolean') {
      payload[key] = Boolean(raw);
      continue;
    }
    const text = typeof raw === 'string' ? raw.trim() : '';
    if (!text) {
      if (param.required) {
        errors[key] = 'Campo obbligatorio';
      }
      continue;
    }
    if (param.type === 'integer') {
      const parsed = Number(text);
      if (!Number.isInteger(parsed)) {
        errors[key] = 'Inserisci un numero intero';
        continue;
      }
      if (param.min !== undefined && parsed < param.min) {
        errors[key] = `Valore minimo: ${param.min}`;
        continue;
      }
      if (param.max !== undefined && parsed > param.max) {
        errors[key] = `Valore massimo: ${param.max}`;
        continue;
      }
      payload[key] = parsed;
    } else if (param.type === 'number') {
      const parsed = Number(text);
      if (!Number.isFinite(parsed)) {
        errors[key] = 'Inserisci un numero valido';
        continue;
      }
      if (param.min !== undefined && parsed < param.min) {
        errors[key] = `Valore minimo: ${param.min}`;
        continue;
      }
      if (param.max !== undefined && parsed > param.max) {
        errors[key] = `Valore massimo: ${param.max}`;
        continue;
      }
      payload[key] = parsed;
    } else if (param.type === 'string') {
      if (param.min_length !== undefined && text.length < param.min_length) {
        errors[key] = `Lunghezza minima: ${param.min_length}`;
        continue;
      }
      if (param.max_length !== undefined && text.length > param.max_length) {
        errors[key] = `Lunghezza massima: ${param.max_length}`;
        continue;
      }
      payload[key] = text;
    } else if (param.type === 'enum') {
      const match = (param.values || []).find((item) => String(item) === text);
      if (match === undefined) {
        errors[key] = 'Valore non ammesso';
        continue;
      }
      payload[key] = match;
    }
  }
  return { payload, errors };
}

export function CommandForm({ deviceId, command, onSubmitted }: CommandFormProps) {
  const [values, setValues] = useState<Record<string, string | boolean>>(() => {
    const initial: Record<string, string | boolean> = {};
    for (const param of command.params) {
      initial[paramKey(param)] = initialValue(param);
    }
    return initial;
  });
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [confirmPayload, setConfirmPayload] = useState<Record<string, unknown> | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [acceptedId, setAcceptedId] = useState<string | null>(null);
  const confirmButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (confirmPayload) {
      confirmButtonRef.current?.focus();
    }
  }, [confirmPayload]);

  function submitForm(event: FormEvent) {
    event.preventDefault();
    setServerError(null);
    setAcceptedId(null);
    const result = validate(command, values);
    setFieldErrors(result.errors);
    if (Object.keys(result.errors).length > 0) {
      setConfirmPayload(null);
      return;
    }
    setConfirmPayload(result.payload);
  }

  async function confirmSend() {
    if (!confirmPayload) {
      return;
    }
    setSubmitting(true);
    setServerError(null);
    try {
      const accepted = await createCommand(deviceId, {
        name: command.name,
        params: confirmPayload,
      });
      setAcceptedId(accepted.command_id);
      setConfirmPayload(null);
      onSubmitted();
    } catch (error) {
      if (error instanceof ApiError) {
        setServerError(error.message);
        const mapped: Record<string, string> = {};
        for (const item of error.problem.errors || []) {
          const path = item.path || (item.loc || []).join('.');
          const key = path.split('.').pop();
          if (key) {
            mapped[key] = item.message || item.msg || 'Parametro non valido';
          }
        }
        if (Object.keys(mapped).length > 0) {
          setFieldErrors(mapped);
        }
      } else {
        setServerError('Errore nello stato del dispositivo.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form
      className="command-form"
      onSubmit={submitForm}
      aria-label={`Comando ${command.name}`}
      aria-busy={submitting}
      autoComplete="off"
    >
      <p className="muted command-description">
        {command.description || 'Comando dichiarato dal descriptor attivo.'} Timeout:{' '}
        {command.timeout_s}s.
      </p>
      {command.params.some((param) => param.required) && (
        <p className="muted form-hint">
          I campi contrassegnati con <span aria-hidden="true">*</span>
          <span className="sr-only">asterisco</span> sono obbligatori.
        </p>
      )}
      {command.params.length === 0 ? (
        <p className="no-params">Questo comando non richiede parametri.</p>
      ) : (
        <>
          <div className="form-grid">
            {command.params.map((param) => {
              const key = paramKey(param);
              const label = param.name || param.key || key;
              const error = fieldErrors[key];
              const value = values[key];
              const describedBy = error ? `error-${key}` : undefined;
              return (
                <div className="field" key={key}>
                  <label htmlFor={`param-${key}`}>
                    {label}
                    {param.required && (
                      <>
                        <span className="required-mark" aria-hidden="true">
                          {' '}
                          *
                        </span>
                        <span className="sr-only"> obbligatorio</span>
                      </>
                    )}
                  </label>
                  {param.type === 'boolean' ? (
                    <input
                      id={`param-${key}`}
                      className="checkbox-input"
                      type="checkbox"
                      checked={Boolean(value)}
                      aria-required={param.required || undefined}
                      onChange={(event) =>
                        setValues((current) => ({ ...current, [key]: event.target.checked }))
                      }
                      aria-invalid={Boolean(error)}
                      aria-describedby={describedBy}
                    />
                  ) : param.type === 'enum' ? (
                    <select
                      id={`param-${key}`}
                      value={String(value)}
                      required={param.required}
                      aria-required={param.required || undefined}
                      onChange={(event) =>
                        setValues((current) => ({ ...current, [key]: event.target.value }))
                      }
                      aria-invalid={Boolean(error)}
                      aria-describedby={describedBy}
                    >
                      {(param.values || []).map((option) => (
                        <option key={String(option)} value={String(option)}>
                          {String(option)}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      id={`param-${key}`}
                      type={param.type === 'string' ? 'text' : 'number'}
                      step={param.type === 'integer' ? 1 : 'any'}
                      min={param.min}
                      max={param.max}
                      value={String(value)}
                      required={param.required}
                      aria-required={param.required || undefined}
                      onChange={(event) =>
                        setValues((current) => ({ ...current, [key]: event.target.value }))
                      }
                      aria-invalid={Boolean(error)}
                      aria-describedby={describedBy}
                    />
                  )}
                  {param.unit && <span className="muted">Unità: {param.unit}</span>}
                  {error && (
                    <span className="field-error" id={`error-${key}`} role="alert">
                      {error}
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}

      {confirmPayload && (
        <section
          className="confirm-panel"
          role="alertdialog"
          aria-labelledby="command-confirm-title"
          onKeyDown={(event) => {
            if (event.key === 'Escape' && !submitting) {
              setConfirmPayload(null);
            }
          }}
        >
          <h3 id="command-confirm-title">Conferma invio</h3>
          <p>
            Confermi l'invio del comando <strong>{command.name}</strong>?
          </p>
          {Object.keys(confirmPayload).length > 0 && (
            <p className="confirm-params">
              Parametri:{' '}
              <code>
                {Object.entries(confirmPayload)
                  .map(([key, value]) => `${key}: ${String(value)}`)
                  .join(' · ')}
              </code>
            </p>
          )}
          <div className="button-row">
            <button
              type="button"
              className="primary"
              ref={confirmButtonRef}
              onClick={() => void confirmSend()}
              disabled={submitting}
            >
              {submitting ? 'Invio...' : 'Conferma invio'}
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => setConfirmPayload(null)}
              disabled={submitting}
            >
              Annulla
            </button>
          </div>
        </section>
      )}

      {serverError && (
        <p className="error-banner" role="alert">
          {serverError}
        </p>
      )}
      {acceptedId && (
        <p className="success-banner" role="status">
          Comando accettato:{' '}
          <Link to={`/commands/${acceptedId}`}>{acceptedId}</Link>
        </p>
      )}
      {!confirmPayload && (
        <div className="button-row form-actions">
          <button type="submit" className="primary">
            Prepara comando
          </button>
        </div>
      )}
    </form>
  );
}
