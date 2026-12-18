import { useCallback, useEffect, useState } from 'react';
import { ApiError, createHardware, listHardware, updateHardware } from '../api';
import type { HardwareItem } from '../types';

export function HardwarePage() {
  const [items, setItems] = useState<HardwareItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [description, setDescription] = useState('');
  const [active, setActive] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const response = await listHardware();
      setItems(response.items);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Errore nel caricamento degli hardware.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleCreate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    setMessage(null);
    try {
      const created = await createHardware({
        code: code.trim(),
        description: description.trim(),
        active,
      });
      setItems((previous) => [...previous, created].sort((a, b) => a.code.localeCompare(b.code)));
      setCode('');
      setDescription('');
      setActive(true);
      setMessage(`Hardware ${created.code} aggiunto al catalogo.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Errore nel salvataggio dell’hardware.');
    } finally {
      setSubmitting(false);
    }
  }

  async function toggleActive(item: HardwareItem) {
    setBusyId(item.id);
    setError(null);
    setMessage(null);
    try {
      const updated = await updateHardware(item.id, { active: !item.active });
      setItems((previous) => previous.map((row) => (row.id === updated.id ? updated : row)));
      setMessage(
        `Hardware ${updated.code} ${updated.active ? 'attivato' : 'disattivato'}: compatibilità dispositivi ricalcolata.`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Errore nell’aggiornamento dell’hardware.');
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section aria-labelledby="hardware-heading" className="stack">
      <div className="page-header">
        <div>
          <p className="eyebrow">Catalogo piattaforma</p>
          <h1 id="hardware-heading">Hardware</h1>
          <p className="muted">
            Tipi di hardware accettati dal sistema. Solo il flag Attivo è modificabile; la
            compatibilità è calcolata dal sistema.
          </p>
        </div>
      </div>

      <form className="panel catalog-form" aria-label="Nuovo hardware" onSubmit={handleCreate}>
        <h2>Nuovo hardware</h2>
        <div className="filters-grid">
          <div className="field">
            <label htmlFor="hardware-code">Codice</label>
            <input
              id="hardware-code"
              value={code}
              onChange={(event) => setCode(event.target.value)}
              placeholder="es. ESP32_2018"
              required
              autoComplete="off"
            />
          </div>
          <div className="field">
            <label htmlFor="hardware-description">Descrizione</label>
            <input
              id="hardware-description"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Descrizione hardware"
              autoComplete="off"
            />
          </div>
          <div className="field field-checkbox">
            <label htmlFor="hardware-active">
              <input
                id="hardware-active"
                type="checkbox"
                checked={active}
                onChange={(event) => setActive(event.target.checked)}
              />
              Attivo
            </label>
          </div>
        </div>
        <div className="button-row">
          <button type="submit" className="primary" disabled={submitting}>
            {submitting ? 'Salvataggio...' : 'Aggiungi hardware'}
          </button>
        </div>
      </form>

      {error && (
        <div className="error-banner" role="alert">
          <p>{error}</p>
          <button type="button" className="secondary" onClick={() => void load()}>
            Riprova
          </button>
        </div>
      )}
      {message && (
        <div className="success-banner" role="status">
          {message}
        </div>
      )}

      {loading ? (
        <p className="loading" role="status">
          Caricamento hardware...
        </p>
      ) : items.length === 0 ? (
        <div className="empty-state">
          <h2>Nessun hardware</h2>
          <p>Carica il primo hardware con il modulo qui sopra.</p>
        </div>
      ) : (
        <div className="table-wrap" role="region" aria-label="Catalogo hardware" tabIndex={0}>
          <table className="devices-table catalog-table">
            <caption className="sr-only">Catalogo hardware</caption>
            <thead>
              <tr>
                <th scope="col">Codice</th>
                <th scope="col">Descrizione</th>
                <th scope="col">Attivo</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <span className="fw-version">{item.code}</span>
                  </td>
                  <td>{item.description || '—'}</td>
                  <td>
                    <button
                      type="button"
                      className={`secondary catalog-toggle ${item.active ? 'is-active' : ''}`}
                      onClick={() => void toggleActive(item)}
                      disabled={busyId === item.id}
                      aria-label={`${item.active ? 'Disattiva' : 'Attiva'} hardware ${item.code}`}
                    >
                      {item.active ? 'Attivo' : 'Disattivato'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
