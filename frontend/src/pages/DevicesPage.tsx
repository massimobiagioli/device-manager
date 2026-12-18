import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, listDevices } from '../api';
import { DeviceStatusBadge } from '../components/Badges';
import { formatDate, formatTime, hardwareLabel } from '../lib/format';
import type { DeviceListResponse } from '../types';

const PAGE_SIZE = 10;

export function DevicesPage() {
  const [status, setStatus] = useState('');
  const [online, setOnline] = useState('');
  const [hardware, setHardware] = useState('');
  const [firmware, setFirmware] = useState('');
  const [debouncedFirmware, setDebouncedFirmware] = useState('');
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<DeviceListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const hasLoadedRef = useRef(false);
  const requestIdRef = useRef(0);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedFirmware(firmware.trim());
    }, 300);
    return () => window.clearTimeout(timer);
  }, [firmware]);

  const load = useCallback(async () => {
    const requestId = ++requestIdRef.current;
    const firstLoad = !hasLoadedRef.current;
    if (firstLoad) {
      setLoading(true);
    } else {
      setRefreshing(true);
    }
    setError(null);
    try {
      const response = await listDevices({
        status: status || undefined,
        online: online === '' ? undefined : online === 'true',
        hardware: hardware || undefined,
        firmware_version: debouncedFirmware || undefined,
        limit: PAGE_SIZE,
        offset,
      });
      if (requestId !== requestIdRef.current) {
        return;
      }
      setData(response);
      hasLoadedRef.current = true;
      setLastUpdated(new Date().toISOString());
    } catch (err) {
      if (requestId !== requestIdRef.current) {
        return;
      }
      setError(err instanceof ApiError ? err.message : 'Errore nel caricamento dei dispositivi.');
    } finally {
      if (requestId === requestIdRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [status, online, hardware, debouncedFirmware, offset]);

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
  const activeFilterCount = [status, online, hardware, firmware.trim()].filter(Boolean).length;

  function clearFilters() {
    setStatus('');
    setOnline('');
    setHardware('');
    setFirmware('');
    setDebouncedFirmware('');
    setOffset(0);
  }

  return (
    <section aria-labelledby="devices-heading" className="stack" aria-busy={loading || refreshing}>
      <div className="page-header">
        <div>
          <p className="eyebrow">Flotta dispositivi</p>
          <h1 id="devices-heading">Dispositivi</h1>
          <p className="muted">
            Fleet registry, stato online/offline e segnali recenti.
            {lastUpdated && (
              <span className="meta-inline"> · Aggiornato alle {formatTime(lastUpdated)}</span>
            )}
          </p>
        </div>
        <button
          type="button"
          className="secondary"
          onClick={() => void load()}
          disabled={loading || refreshing}
        >
          {refreshing ? 'Aggiornamento...' : loading ? 'Caricamento...' : 'Aggiorna'}
        </button>
      </div>

      <form
        className="filters"
        aria-label="Filtri dispositivi"
        onSubmit={(event) => event.preventDefault()}
      >
        <div className="filters-toolbar">
          <span className="filter-count" role="status" aria-live="polite">
            {loading
              ? 'Caricamento dispositivi...'
              : `${total} ${total === 1 ? 'dispositivo' : 'dispositivi'}`}
            {activeFilterCount > 0
              ? ` · ${activeFilterCount} ${activeFilterCount === 1 ? 'filtro attivo' : 'filtri attivi'}`
              : ''}
          </span>
          {activeFilterCount > 0 && (
            <button type="button" className="link-button" onClick={clearFilters}>
              Azzera filtri
            </button>
          )}
        </div>
        <div className="filters-grid">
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
              type="search"
              value={firmware}
              onChange={(event) => {
                setFirmware(event.target.value);
                setOffset(0);
              }}
              placeholder="es. 1.0.0"
              autoComplete="off"
            />
          </div>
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

      {loading && !data ? (
        <p role="status" className="loading">
          Caricamento dispositivi...
        </p>
      ) : items.length === 0 && !error ? (
        <div className="empty-state">
          <h2>Nessun dispositivo</h2>
          <p>
            {activeFilterCount > 0
              ? 'Nessun dispositivo corrisponde ai filtri selezionati.'
              : 'Nessun dispositivo registrato. I dispositivi appariranno qui dopo l’enrollment.'}
          </p>
          {activeFilterCount > 0 && (
            <div className="button-row empty-actions">
              <button type="button" className="secondary" onClick={clearFilters}>
                Azzera filtri
              </button>
            </div>
          )}
        </div>
      ) : items.length > 0 ? (
        <>
          <div
            className="table-wrap"
            role="region"
            aria-label="Elenco dispositivi"
            tabIndex={0}
          >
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
                      <Link className="entity-link" to={`/devices/${device.id}`}>
                        {device.name}
                      </Link>
                      <div className="muted mono">{device.hardware_uid}</div>
                    </td>
                    <td>{hardwareLabel(device.hardware)}</td>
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
          <nav className="pagination" aria-label="Paginazione dispositivi">
            <button
              type="button"
              className="secondary"
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              disabled={offset === 0 || loading}
            >
              Precedente
            </button>
            <span aria-live="polite">
              {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} di {total}
            </span>
            <button
              type="button"
              className="secondary"
              onClick={() => setOffset(offset + PAGE_SIZE)}
              disabled={offset + PAGE_SIZE >= total || loading}
            >
              Successiva
            </button>
          </nav>
        </>
      ) : null}
    </section>
  );
}
