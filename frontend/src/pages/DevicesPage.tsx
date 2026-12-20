import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiErrorMessage, listDevices, listHardware } from '../api';
import { DeviceStatusBadge, DeviceTypeBadge } from '../components/Badges';
import { DataTable, type DataTableColumn } from '../components/DataTable';
import { ChevronRightIcon, RefreshIcon } from '../components/Icons';
import { MqttMonitor } from '../components/MqttMonitor';
import { formatDate, formatTime, hardwareLabel } from '../lib/format';
import type {
  DeviceListItem,
  DeviceSortField,
  DeviceListResponse,
  SortOrder,
} from '../types';

const PAGE_SIZE = 10;

const DEVICE_CODE_HELP =
  'Codice dispositivo: identificativo unico della scheda, usato per enrollment e MQTT. ' +
  'Virtuale: lo scegli alla creazione nel Simulatore, se lo lasci vuoto il server genera sim-… ' +
  'Reale: lo invia il firmware al primo collegamento. Non sta nel RobotFile.';

export function DevicesPage() {
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [status, setStatus] = useState('');
  const [online, setOnline] = useState('');
  const [hardware, setHardware] = useState('');
  const [firmware, setFirmware] = useState('');
  const [debouncedFirmware, setDebouncedFirmware] = useState('');
  const [compatibility, setCompatibility] = useState('');
  const [isVirtual, setIsVirtual] = useState('');
  const [hardwareOptions, setHardwareOptions] = useState<string[]>([]);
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
  const [openMonitorId, setOpenMonitorId] = useState<string | null>(null);
  const hasLoadedRef = useRef(false);
  const requestIdRef = useRef(0);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedFirmware(firmware.trim());
    }, 300);
    return () => window.clearTimeout(timer);
  }, [firmware]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
    }, 300);
    return () => window.clearTimeout(timer);
  }, [search]);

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
        is_virtual: isVirtual === '' ? undefined : isVirtual === 'true',
        compatible: compatibility === '' ? undefined : compatibility === 'true',
        q: debouncedSearch || undefined,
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
        response.items.forEach((item) => {
          if (item.hardware) {
            merged.add(item.hardware);
          }
        });
        return [...merged].sort((a, b) => a.localeCompare(b));
      });
      hasLoadedRef.current = true;
      setLastUpdated(new Date().toISOString());
    } catch (err) {
      if (requestId !== requestIdRef.current) {
        return;
      }
      setError(apiErrorMessage(err, 'Errore nel caricamento dei dispositivi.'));
    } finally {
      if (requestId === requestIdRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [
    status,
    online,
    hardware,
    debouncedFirmware,
    compatibility,
    isVirtual,
    debouncedSearch,
    sort,
    offset,
  ]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    let cancelled = false;
    listHardware()
      .then((response) => {
        if (cancelled) {
          return;
        }
        setHardwareOptions((previous) => {
          const merged = new Set(previous);
          response.items.forEach((item) => {
            if (typeof item.code === 'string' && item.code) {
              merged.add(item.code);
            }
          });
          return [...merged].sort((a, b) => a.localeCompare(b));
        });
      })
      .catch(() => {
        // Catalog options are a convenience; device filtering stays usable.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'hidden') {
        void load();
      }
    }, 30000);
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    setOpenMonitorId(null);
  }, [
    status,
    online,
    hardware,
    firmware,
    debouncedFirmware,
    compatibility,
    isVirtual,
    search,
    debouncedSearch,
    sort.key,
    sort.direction,
    offset,
  ]);

  useEffect(() => {
    if (
      openMonitorId &&
      data &&
      !data.items.some((device) => device.id === openMonitorId)
    ) {
      setOpenMonitorId(null);
    }
  }, [data, openMonitorId]);

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const activeFilterCount = [
    search.trim(),
    status,
    online,
    hardware,
    firmware.trim(),
    compatibility,
    isVirtual,
  ].filter(Boolean).length;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const currentPage = Math.min(pageCount, Math.floor(offset / PAGE_SIZE) + 1);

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
    setSearch('');
    setDebouncedSearch('');
    setStatus('');
    setOnline('');
    setHardware('');
    setFirmware('');
    setDebouncedFirmware('');
    setCompatibility('');
    setIsVirtual('');
    setOffset(0);
  }

  const busy = loading || refreshing;
  const columns: Array<DataTableColumn<DeviceListItem>> = [
    {
      key: 'name',
      label: 'Dispositivo',
      width: '32%',
      className: 'col-device',
      render: (device) => (
        <>
          <Link className="entity-link" to={`/devices/${device.id}`}>
            {device.name}
          </Link>
          <div className="device-meta-row">
            <DeviceTypeBadge isVirtual={Boolean(device.is_virtual)} />
            <div className="uid-row" title={DEVICE_CODE_HELP}>
              <span className="uid-label" aria-hidden="true">
                Codice
              </span>
              <span
                className="uid-chip mono"
                title={device.hardware_uid}
                aria-label={`Codice dispositivo ${device.hardware_uid}`}
              >
                {device.hardware_uid}
              </span>
            </div>
          </div>
          <button
            type="button"
            className="monitor-toggle"
            aria-expanded={openMonitorId === device.id}
            aria-controls={`mqtt-monitor-${device.id}`}
            aria-label={`MQTT monitor: ${device.name}`}
            onClick={(event) => {
              event.stopPropagation();
              setOpenMonitorId((current) =>
                current === device.id ? null : device.id,
              );
            }}
          >
            <span className="monitor-toggle-chev" aria-hidden="true">
              <ChevronRightIcon />
            </span>
            <span>MQTT monitor</span>
            {openMonitorId === device.id && (
              <span className="monitor-live-dot" aria-hidden="true" />
            )}
          </button>
        </>
      ),
    },
    {
      key: 'hardware',
      label: 'Hardware',
      width: '16%',
      className: 'col-hardware',
      render: (device) => <span className="hardware-label">{hardwareLabel(device.hardware)}</span>,
    },
    {
      key: 'firmware_version',
      label: 'Firmware',
      width: '15%',
      className: 'col-firmware',
      render: (device) => (
        <>
          <span className="fw-version">{device.firmware_version}</span>
          {device.firmware_code ? (
            <div className="cell-meta muted">Codice firmware {device.firmware_code}</div>
          ) : null}
        </>
      ),
    },
    {
      key: 'status',
      label: 'Stato',
      width: '14%',
      className: 'col-status',
      render: (device) => (
        <>
          <DeviceStatusBadge device={device} />
          <div
            className={`cell-meta compat-meta ${
              device.compatible === false ? 'is-incompatible' : 'is-compatible'
            }`}
          >
            {device.compatible === false ? 'Non compatibile' : 'Compatibile'}
          </div>
        </>
      ),
    },
    {
      key: 'last_seen_at',
      label: 'Ultimo contatto',
      width: '23%',
      className: 'col-last-seen',
      render: (device) => (
        <time dateTime={device.last_seen_at ?? undefined}>
          {formatDate(device.last_seen_at)}
        </time>
      ),
    },
  ];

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
          <div className="field field-search">
            <label htmlFor="filter-search">Cerca</label>
            <input
              id="filter-search"
              type="search"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setOffset(0);
              }}
              placeholder="Nome o codice dispositivo"
              maxLength={64}
              autoComplete="off"
              spellCheck={false}
              title="Cerca per nome o codice dispositivo (anche parziale, es. sim-f1a6)"
            />
          </div>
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
            <label htmlFor="filter-type">Tipo</label>
            <select
              id="filter-type"
              value={isVirtual}
              onChange={(event) => {
                setIsVirtual(event.target.value);
                setOffset(0);
              }}
            >
              <option value="">Tutti</option>
              <option value="false">Reali</option>
              <option value="true">Virtuali</option>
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
        <DataTable
          columns={columns}
          rows={items}
          rowKey={(device) => device.id}
          sortKey={sort.key}
          sortDirection={sort.direction}
          onSort={(key) => handleSort(key as DeviceSortField)}
          page={currentPage}
          pageSize={PAGE_SIZE}
          total={total}
          onPageChange={goToPage}
          ariaLabel="Elenco dispositivi"
          caption="Elenco dispositivi, colonne ordinabili. Usa le intestazioni per ordinare."
          paginationLabel="Paginazione dispositivi"
          loading={loading}
          isRowExpanded={(device) => openMonitorId === device.id}
          renderExpandedRow={(device) => (
            <div
              id={`mqtt-monitor-${device.id}`}
              className="mqtt-expanded-panel"
            >
              <MqttMonitor
                deviceId={device.id}
                deviceCode={device.hardware_uid}
                deviceName={device.name}
                hardware={device.hardware}
                variant="inline"
                enabled
              />
            </div>
          )}
        />
      ) : null}
    </section>
  );
}
