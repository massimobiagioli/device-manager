import { useCallback, useEffect, useState } from 'react';
import { ApiError, createFirmware, listFirmware, listHardware, updateFirmware } from '../api';
import type { FirmwareItem, HardwareItem } from '../types';

export function FirmwarePage() {
  const [items, setItems] = useState<FirmwareItem[]>([]);
  const [hardware, setHardware] = useState<HardwareItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [hardwareId, setHardwareId] = useState('');
  const [version, setVersion] = useState('');
  const [description, setDescription] = useState('');
  const [active, setActive] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [firmwareResponse, hardwareResponse] = await Promise.all([
        listFirmware(),
        listHardware(),
      ]);
      setItems(firmwareResponse.items);
      setHardware(hardwareResponse.items);
      setHardwareId((current) => current || hardwareResponse.items[0]?.id || '');
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Errore nel caricamento dei firmware.');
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
      const created = await createFirmware({
        hardware_id: hardwareId,
        version: version.trim(),
        description: description.trim(),
        active,
      });
      setItems((previous) => [...previous, created]);
      setVersion('');
      setDescription('');
      setActive(true);
      setMessage(`Firmware ${created.version} per ${created.hardware_code} aggiunto al catalogo.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Errore nel salvataggio del firmware.');
    } finally {
      setSubmitting(false);
    }
  }

  async function toggleActive(item: FirmwareItem) {
    setBusyId(item.id);
    setError(null);
    setMessage(null);
    try {
      const updated = await updateFirmware(item.id, { active: !item.active });
      setItems((previous) => previous.map((row) => (row.id === updated.id ? updated : row)));
      setMessage(
        `Firmware ${updated.version} ${updated.active ? 'attivato' : 'disattivato'}: compatibilità dispositivi ricalcolata.`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Errore nell’aggiornamento del firmware.');
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section aria-labelledby="firmware-heading" className="stack">
      <div className="page-header">
        <div>
          <p className="eyebrow">Catalogo piattaforma</p>
          <h1 id="firmware-heading">Firmware</h1>
          <p className="muted">
            Versioni firmware accettate per ciascun hardware. Solo il flag Attivo è modificabile;
            la compatibilità è calcolata dal sistema.
          </p>
        </div>
      </div>

      <form className="panel catalog-form" aria-label="Nuovo firmware" onSubmit={handleCreate}>
        <h2>Nuovo firmware</h2>
        <div className="filters-grid">
          <div className="field">
            <label htmlFor="firmware-hardware">Hardware</label>
            <select
              id="firmware-hardware"
              value={hardwareId}
              onChange={(event) => setHardwareId(event.target.value)}
              required
            >
              <option value="">Seleziona hardware</option>
              {hardware.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.code}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="firmware-version">Versione</label>
            <input
              id="firmware-version"
              value={version}
              onChange={(event) => setVersion(event.target.value)}
              placeholder="es. 1.0.0"
              required
              autoComplete="off"
            />
          </div>
          <div className="field">
            <label htmlFor="firmware-description">Descrizione</label>
            <input
              id="firmware-description"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Descrizione firmware"
              autoComplete="off"
            />
          </div>
          <div className="field field-checkbox">
            <label htmlFor="firmware-active">
              <input
                id="firmware-active"
                type="checkbox"
                checked={active}
                onChange={(event) => setActive(event.target.checked)}
              />
              Attivo
            </label>
          </div>
        </div>
        <div className="button-row">
          <button type="submit" className="primary" disabled={submitting || !hardwareId}>
            {submitting ? 'Salvataggio...' : 'Aggiungi firmware'}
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
          Caricamento firmware...
        </p>
      ) : items.length === 0 ? (
        <div className="empty-state">
          <h2>Nessun firmware</h2>
          <p>Carica il primo firmware con il modulo qui sopra.</p>
        </div>
      ) : (
        <div className="table-wrap" role="region" aria-label="Catalogo firmware" tabIndex={0}>
          <table className="devices-table catalog-table">
            <caption className="sr-only">Catalogo firmware</caption>
            <thead>
              <tr>
                <th scope="col">Hardware</th>
                <th scope="col">Versione</th>
                <th scope="col">Descrizione</th>
                <th scope="col">Attivo</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <span className="fw-version">{item.hardware_code}</span>
                  </td>
                  <td>{item.version}</td>
                  <td>{item.description || '—'}</td>
                  <td>
                    <button
                      type="button"
                      className={`secondary catalog-toggle ${item.active ? 'is-active' : ''}`}
                      onClick={() => void toggleActive(item)}
                      disabled={busyId === item.id}
                      aria-label={`${item.active ? 'Disattiva' : 'Attiva'} firmware ${item.version} per ${item.hardware_code}`}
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
