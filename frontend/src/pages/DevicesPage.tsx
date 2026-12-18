import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, listDevices } from '../api';
import { DeviceStatusBadge } from '../components/Badges';
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  RefreshIcon,
  SortIcon,
} from '../components/Icons';
import { formatDate, formatTime, hardwareLabel } from '../lib/format';
import type { DeviceSortField, DeviceListResponse, SortOrder } from '../types';

const PAGE_SIZE = 10;
type PageItem = number | 'ellipsis';

const COLUMNS: Array<{ key: DeviceSortField; label: string; className: string }> = [
  { key: 'name', label: 'Dispositivo', className: 'col-device' },
  { key: 'hardware', label: 'Hardware', className: 'col-hardware' },
  { key: 'firmware_version', label: 'Firmware', className: 'col-firmware' },
  { key: 'status', label: 'Stato', className: 'col-status' },
  { key: 'last_seen_at', label: 'Ultimo contatto', className: 'col-last-seen' },
];

function paginationSequence(current: number, total: number): PageItem[] {
  if (total <= 7) {
    return Array.from({ length: total }, (_, index) => index + 1);
  }
  const pages = new Set<number>([1, total, current - 1, current, current + 1]);
  if (current <= 3) {
    [2, 3, 4].forEach((page) => pages.add(page));
  }
  if (current >= total - 2) {
    [total - 3, total - 2, total - 1].forEach((page) => pages.add(page));
  }
  const sorted = [...pages].filter((page) => page >= 1 && page <= total).sort((a, b) => a - b);
  const sequence: PageItem[] = [];
  let previous = 0;
  for (const page of sorted) {
    if (page - previous > 1) {
      sequence.push('ellipsis');
    }
    sequence.push(page);
    previous = page;
  }
  return sequence;
}

export function DevicesPage() {
  const [status, setStatus] = useState('');
  const [online, setOnline] = useState('');
  const [hardware, setHardware] = useState('');
  const [firmware, setFirmware] = useState('');
  const [debouncedFirmware, setDebouncedFirmware] = useState('');
  const [compatibility, setCompatibility] = useState('');
  const [hardwareOptions, setHardwareOptions] = useState<string[]>(['esp32', 'rpi_pico']);
  const [offset, setOffset] = useState(0);
  const [sort, setSort] = useState<{ key: DeviceSortField; direction: SortOrder }>({
    key: 'name',
    direction: 'asc',
  });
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
        compatible: compatibility === '' ? undefined : compatibility === 'true',
        sort: sort.key,
        order: sort.direction,
        limit: PAGE_SIZE,
        offset,
      });
      if (requestId !== requestIdRef.current) {
        return;
      }
      setData(response);
      setHardwareOptions((previous) => {
        const merged = new Set(previous);
        response.items.forEach((item) => merged.add(item.hardware));
        return [...merged].filter(Boolean).sort((a, b) => a.localeCompare(b));
      });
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
  }, [status, online, hardware, debouncedFirmware, compatibility, sort, offset]);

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

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const activeFilterCount = [status, online, hardware, firmware.trim(), compatibility].filter(Boolean).length;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const currentPage = Math.min(pageCount, Math.floor(offset / PAGE_SIZE) + 1);
  const rangeStart = total === 0 ? 0 : offset + 1;
  const rangeEnd = Math.min(offset + PAGE_SIZE, total);

  useEffect(() => {
    if (offset > 0 && offset >= total) {
      setOffset(Math.max(0, (Math.max(1, Math.ceil(total / PAGE_SIZE)) - 1) * PAGE_SIZE));
    }
  }, [offset, total]);

  function handleSort(key: DeviceSortField) {
    setSort((previous) => {
      if (previous.key === key) {
        return { key, direction: previous.direction === 'asc' ? 'desc' : 'asc' };
      }
      return { key, direction: key === 'last_seen_at' ? 'desc' : 'asc' };
    });
    setOffset(0);
  }

  function goToPage(page: number) {
    const clamped = Math.min(Math.max(1, page), pageCount);
    setOffset((clamped - 1) * PAGE_SIZE);
  }

  function clearFilters() {
    setStatus('');
    setOnline('');
    setHardware('');
    setFirmware('');
    setDebouncedFirmware('');
    setCompatibility('');
    setOffset(0);
  }

  const busy = loading || refreshing;

  return (
    <section aria-labelledby="devices-heading" className="stack" aria-busy={busy}>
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
        <div className="page-actions">
          <button
            type="button"
            className="secondary refresh-button"
            onClick={() => void load()}
            disabled={busy}
            title="Aggiorna elenco dispositivi"
          >
            <RefreshIcon className={`refresh-icon${busy ? ' is-spinning' : ''}`} />
            <span>{refreshing ? 'Aggiornamento...' : loading ? 'Caricamento...' : 'Aggiorna'}</span>
          </button>
        </div>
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
              {hardwareOptions.map((code) => (
                <option key={code} value={code}>
                  {hardwareLabel(code)}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="filter-compatibility">Compatibilità</label>
            <select
              id="filter-compatibility"
              value={compatibility}
              onChange={(event) => {
                setCompatibility(event.target.value);
                setOffset(0);
              }}
            >
              <option value="">Tutti</option>
              <option value="true">Compatibili</option>
              <option value="false">Non compatibili</option>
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
            <table className="devices-table">
              <caption className="sr-only">
                Elenco dispositivi, colonne ordinabili. Usa le intestazioni per ordinare.
              </caption>
              <thead>
                <tr>
                  {COLUMNS.map((column) => {
                    const active = sort.key === column.key;
                    return (
                      <th
                        key={column.key}
                        scope="col"
                        className={column.className}
                        aria-sort={
                          active
                            ? sort.direction === 'asc'
                              ? 'ascending'
                              : 'descending'
                            : 'none'
                        }
                      >
                        <button
                          type="button"
                          className={`sort-button${active ? ' is-sorted' : ''}`}
                          onClick={() => handleSort(column.key)}
                          aria-label={`Ordina per ${column.label}`}
                          title={`Ordina per ${column.label}`}
                        >
                          <span>{column.label}</span>
                          <SortIcon direction={active ? sort.direction : null} />
                        </button>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {items.map((device) => (
                  <tr key={device.id}>
                    <td>
                      <Link className="entity-link" to={`/devices/${device.id}`}>
                        {device.name}
                      </Link>
                      <div>
                        <span className="uid-chip mono">{device.hardware_uid}</span>
                      </div>
                    </td>
                    <td>
                      <span className="hardware-label">{hardwareLabel(device.hardware)}</span>
                    </td>
                    <td>
                      <span className="fw-version">{device.firmware_version}</span>
                      {device.descriptor_version ? (
                        <div className="cell-meta muted">descriptor v{device.descriptor_version}</div>
                      ) : null}
                    </td>
                    <td>
                      <DeviceStatusBadge device={device} />
                      <div className={`cell-meta compat-meta ${device.compatible === false ? 'is-incompatible' : 'is-compatible'}`}>
                        {device.compatible === false ? 'Non compatibile' : 'Compatibile'}
                      </div>
                    </td>
                    <td className="nowrap">
                      <time dateTime={device.last_seen_at ?? undefined}>
                        {formatDate(device.last_seen_at)}
                      </time>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {pageCount > 1 && (
            <nav className="pagination" aria-label="Paginazione dispositivi">
              <p className="pagination-summary" aria-live="polite">
                Mostrando <strong>{rangeStart}–{rangeEnd}</strong> di <strong>{total}</strong>
              </p>
              <div className="pagination-controls">
                <button
                  type="button"
                  className="pagination-arrow"
                  aria-label="Pagina precedente"
                  title="Pagina precedente"
                  onClick={() => goToPage(currentPage - 1)}
                  disabled={currentPage === 1 || loading}
                >
                  <ChevronLeftIcon />
                </button>
                {paginationSequence(currentPage, pageCount).map((item, index) =>
                  item === 'ellipsis' ? (
                    <span
                      className="pagination-ellipsis"
                      key={`ellipsis-${index}`}
                      aria-hidden="true"
                    >
                      …
                    </span>
                  ) : (
                    <button
                      type="button"
                      key={item}
                      aria-label={`Pagina ${item}`}
                      aria-current={item === currentPage ? 'page' : undefined}
                      onClick={() => goToPage(item)}
                      disabled={loading}
                    >
                      {item}
                    </button>
                  ),
                )}
                <button
                  type="button"
                  className="pagination-arrow"
                  aria-label="Pagina successiva"
                  title="Pagina successiva"
                  onClick={() => goToPage(currentPage + 1)}
                  disabled={currentPage === pageCount || loading}
                >
                  <ChevronRightIcon />
                </button>
              </div>
            </nav>
          )}
        </>
      ) : null}
    </section>
  );
}
