import { useState, type FormEvent } from 'react';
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

function validate(command: CommandDefinition, values: Record<string, string | boolean>): ValidationResult {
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
    <form className="command-form" onSubmit={submitForm} aria-label={`Comando ${command.name}`}>
      <p className="muted">
        {command.description || 'Comando dichiarato dal descriptor attivo.'} Timeout:{' '}
        {command.timeout_s}s.
      </p>
      {command.params.length === 0 ? (
        <p>Questo comando non richiede parametri.</p>
      ) : (
        <div className="form-grid">
          {command.params.map((param) => {
            const key = paramKey(param);
            const label = `${key}${param.required ? ' *' : ''}`;
            const error = fieldErrors[key];
            const value = values[key];
            return (
              <div className="field" key={key}>
                <label htmlFor={`param-${key}`}>{label}</label>
                {param.type === 'boolean' ? (
                  <input
                    id={`param-${key}`}
                    type="checkbox"
                    checked={Boolean(value)}
                    onChange={(event) =>
                      setValues((current) => ({ ...current, [key]: event.target.checked }))
                    }
                    aria-invalid={Boolean(error)}
                  />
                ) : param.type === 'enum' ? (
                  <select
                    id={`param-${key}`}
                    value={String(value)}
                    onChange={(event) =>
                      setValues((current) => ({ ...current, [key]: event.target.value }))
                    }
                    aria-invalid={Boolean(error)}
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
                    onChange={(event) =>
                      setValues((current) => ({ ...current, [key]: event.target.value }))
                    }
                    aria-invalid={Boolean(error)}
                    aria-describedby={error ? `error-${key}` : undefined}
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
      )}

      {confirmPayload && (
        <section className="confirm-panel" role="alertdialog" aria-label="Conferma comando">
          <p>
            Confermi l'invio del comando <strong>{command.name}</strong> con parametri{' '}
            <code>{JSON.stringify(confirmPayload)}</code>?
          </p>
          <div className="button-row">
            <button type="button" className="primary" onClick={confirmSend} disabled={submitting}>
              {submitting ? 'Invio...' : 'Conferma invio'}
            </button>
            <button type="button" onClick={() => setConfirmPayload(null)} disabled={submitting}>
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
        <div className="button-row">
          <button type="submit">Prepara comando</button>
        </div>
      )}
    </form>
  );
}
