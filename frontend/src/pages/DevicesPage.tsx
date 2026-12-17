import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, listDevices } from '../api';
import { DeviceStatusBadge } from '../components/Badges';
import { formatDate } from '../lib/format';
import type { DeviceListResponse } from '../types';

const PAGE_SIZE = 10;

export function DevicesPage() {
  const [status, setStatus] = useState('');
  const [online, setOnline] = useState('');
  const [hardware, setHardware] = useState('');
  const [firmware, setFirmware] = useState('');
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<DeviceListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await listDevices({
        status: status || undefined,
        online: online === '' ? undefined : online === 'true',
        hardware: hardware || undefined,
        firmware_version: firmware || undefined,
        limit: PAGE_SIZE,
        offset,
      });
      setData(response);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Errore nel caricamento dei dispositivi.');
    } finally {
      setLoading(false);
    }
  }, [status, online, hardware, firmware, offset]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'hidden') {
        void load();
      }
    }, 30000);
    return () => window.clearInterval(timer);
  }, [load]);

  const total = data?.total ?? 0;
  const items = data?.items ?? [];

  return (
    <section aria-labelledby="devices-heading">
      <div className="page-header">
        <div>
          <h1 id="devices-heading">Dispositivi</h1>
          <p className="muted">Fleet registry e stato online/offline.</p>
        </div>
        <button type="button" onClick={() => void load()} disabled={loading}>
          {loading ? 'Aggiornamento...' : 'Aggiorna'}
        </button>
      </div>

      <form className="filters" aria-label="Filtri dispositivi" onSubmit={(event) => event.preventDefault()}>
        <div className="field">
          <label htmlFor="filter-status">Stato</label>
          <select
            id="filter-status"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setOffset(0);
            }}
          >
            <option value="">Tutti</option>
            <option value="active">Attivo</option>
            <option value="disabled">Disabilitato</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="filter-online">Connessione</label>
          <select
            id="filter-online"
            value={online}
            onChange={(event) => {
              setOnline(event.target.value);
              setOffset(0);
            }}
          >
            <option value="">Tutti</option>
            <option value="true">Online</option>
            <option value="false">Offline</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="filter-hardware">Hardware</label>
          <select
            id="filter-hardware"
            value={hardware}
            onChange={(event) => {
              setHardware(event.target.value);
              setOffset(0);
            }}
          >
            <option value="">Tutti</option>
            <option value="esp32">ESP32</option>
            <option value="rpi_pico">Raspberry Pi Pico</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="filter-firmware">Firmware</label>
          <input
            id="filter-firmware"
            type="text"
            value={firmware}
            onChange={(event) => {
              setFirmware(event.target.value);
              setOffset(0);
            }}
            placeholder="es. 1.0.0"
          />
        </div>
      </form>

      {error && (
        <div className="error-banner" role="alert">
          <p>{error}</p>
          <button type="button" onClick={() => void load()}>
            Riprova
          </button>
        </div>
      )}

      {loading && !data ? (
        <p role="status" className="loading">
          Caricamento dispositivi...
        </p>
      ) : items.length === 0 && !error ? (
        <div className="empty-state">
          <h2>Nessun dispositivo</h2>
          <p>Nessun dispositivo corrisponde ai filtri selezionati.</p>
        </div>
      ) : items.length > 0 ? (
        <>
          <div className="table-wrap">
            <table>
              <caption className="sr-only">Elenco dispositivi</caption>
              <thead>
                <tr>
                  <th scope="col">Dispositivo</th>
                  <th scope="col">Hardware</th>
                  <th scope="col">Firmware</th>
                  <th scope="col">Stato</th>
                  <th scope="col">Ultimo contatto</th>
                </tr>
              </thead>
              <tbody>
                {items.map((device) => (
                  <tr key={device.id}>
                    <td>
                      <Link to={`/devices/${device.id}`}>{device.name}</Link>
                      <div className="muted">{device.hardware_uid}</div>
                    </td>
                    <td>{device.hardware}</td>
                    <td>
                      {device.firmware_version}
                      {device.descriptor_version ? (
                        <div className="muted">descriptor v{device.descriptor_version}</div>
                      ) : null}
                    </td>
                    <td>
                      <DeviceStatusBadge device={device} />
                    </td>
                    <td>{formatDate(device.last_seen_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="pagination" aria-label="Paginazione dispositivi">
            <button
              type="button"
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              disabled={offset === 0 || loading}
            >
              Precedente
            </button>
            <span>
              {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} di {total}
            </span>
            <button
              type="button"
              onClick={() => setOffset(offset + PAGE_SIZE)}
              disabled={offset + PAGE_SIZE >= total || loading}
            >
              Successiva
            </button>
          </div>
        </>
      ) : null}
    </section>
  );
}
