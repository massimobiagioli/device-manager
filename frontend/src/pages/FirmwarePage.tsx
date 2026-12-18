import { useCallback, useEffect, useState } from 'react';
import { apiErrorMessage, createFirmware, listFirmware, listHardware, updateFirmware } from '../api';
import { DataTable, type DataTableColumn } from '../components/DataTable';
import { ToggleSwitch } from '../components/ToggleSwitch';
import { sortTableRows, type TableSortDirection, type TableSortValue } from '../lib/table';
import type { FirmwareItem, HardwareItem } from '../types';

const PAGE_SIZE = 10;

function firmwareSortValue(item: FirmwareItem, key: string): TableSortValue {
  switch (key) {
    case 'code':
      return item.code;
    case 'version':
      return item.version;
    case 'description':
      return item.description;
    case 'active':
      return item.active;
    default:
      return item.hardware_code;
  }
}

export function FirmwarePage() {
  const [items, setItems] = useState<FirmwareItem[]>([]);
  const [hardware, setHardware] = useState<HardwareItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [hardwareId, setHardwareId] = useState('');
  const [code, setCode] = useState('');
  const [version, setVersion] = useState('');
  const [description, setDescription] = useState('');
  const [active, setActive] = useState(true);
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [hardwareFilter, setHardwareFilter] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [sort, setSort] = useState<{ key: string; direction: TableSortDirection }>({
    key: 'hardware_code',
    direction: 'asc',
  });
  const [page, setPage] = useState(1);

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
      setError(apiErrorMessage(err, 'Errore nel caricamento dei firmware.'));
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
        code: code.trim().toUpperCase(),
        version: version.trim(),
        description: description.trim(),
        active,
      });
      setItems((previous) => [...previous, created]);
      setPage(1);
      setCode('');
      setVersion('');
      setDescription('');
      setActive(true);
      setMessage(`Firmware ${created.version} per ${created.hardware_code} aggiunto al catalogo.`);
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nel salvataggio del firmware.'));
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
      setError(apiErrorMessage(err, 'Errore nell’aggiornamento del firmware.'));
    } finally {
      setBusyId(null);
    }
  }

  const normalizedQuery = query.trim().toLowerCase();
  const activeFilterCount = [normalizedQuery, statusFilter, hardwareFilter].filter(Boolean).length;
  const filteredItems = items.filter((item) => {
    if (hardwareFilter && item.hardware_id !== hardwareFilter) {
      return false;
    }
    if (statusFilter === 'active' && !item.active) {
      return false;
    }
    if (statusFilter === 'inactive' && item.active) {
      return false;
    }
    if (!normalizedQuery) {
      return true;
    }
    return `${item.hardware_code} ${item.code} ${item.version} ${item.description}`
      .toLowerCase()
      .includes(normalizedQuery);
  });
  const sortedItems = sortTableRows(filteredItems, sort.key, sort.direction, firmwareSortValue);
  const pageCount = Math.max(1, Math.ceil(sortedItems.length / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount);
  const pageItems = sortedItems.slice(
    (currentPage - 1) * PAGE_SIZE,
    currentPage * PAGE_SIZE,
  );

  function clearFilters() {
    setQuery('');
    setStatusFilter('');
    setHardwareFilter('');
    setPage(1);
  }

  function handleSort(key: string) {
    setSort((previous) => {
      if (previous.key === key) {
        return { key, direction: previous.direction === 'asc' ? 'desc' : 'asc' };
      }
      return { key, direction: 'asc' };
    });
    setPage(1);
  }

  const columns: Array<DataTableColumn<FirmwareItem>> = [
    {
      key: 'hardware_code',
      label: 'Hardware',
      width: '17%',
      render: (item) => <span className="fw-version">{item.hardware_code}</span>,
    },
    {
      key: 'code',
      label: 'Codice',
      width: '14%',
      render: (item) => <span className="fw-version fw-code">{item.code}</span>,
    },
    {
      key: 'version',
      label: 'Versione',
      width: '12%',
      render: (item) => item.version,
    },
    {
      key: 'description',
      label: 'Descrizione',
      width: '37%',
      render: (item) => item.description || '—',
    },
    {
      key: 'active',
      label: 'Attivo',
      width: '20%',
      render: (item) => (
        <button
          type="button"
          className={`secondary catalog-toggle ${item.active ? 'is-active' : ''}`}
          onClick={() => void toggleActive(item)}
          disabled={busyId === item.id}
          aria-label={`${item.active ? 'Disattiva' : 'Attiva'} firmware ${item.version} per ${item.hardware_code}`}
        >
          {item.active ? 'Attivo' : 'Disattivato'}
        </button>
      ),
    },
  ];

  return (
    <section aria-labelledby="firmware-heading" className="stack">
      <div className="page-header">
        <div>
          <p className="eyebrow">Catalogo piattaforma</p>
          <h1 id="firmware-heading">Firmware</h1>
          <p className="muted">
            Versioni firmware accettate per ciascun hardware. Codice, hardware e versione sono
            immutabili; il flag Attivo è l’unico campo modificabile dalla console e la compatibilità
            è calcolata dal sistema. Il Codice è un mnemonico di 6 caratteri alfanumerici.
          </p>
        </div>
      </div>

      <form className="panel catalog-form" aria-label="Nuovo firmware" onSubmit={handleCreate}>
        <h2>Nuovo firmware</h2>
        <div className="catalog-form-grid catalog-form-grid-firmware">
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
            <label htmlFor="firmware-code">Codice</label>
            <input
              id="firmware-code"
              value={code}
              onChange={(event) => setCode(event.target.value.toUpperCase())}
              placeholder="es. ESP826"
              required
              minLength={6}
              maxLength={6}
              pattern="[A-Za-z0-9]{6}"
              title="6 caratteri alfanumerici (A-Z, 0-9)"
              autoComplete="off"
              aria-describedby="firmware-code-help"
            />
            <small id="firmware-code-help" className="field-help">
              6 caratteri alfanumerici (A-Z, 0-9)
            </small>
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
          <div className="field field-switch">
            <span className="field-label">Stato</span>
            <ToggleSwitch
              id="firmware-active"
              checked={active}
              onChange={setActive}
              activeLabel="Attivo"
              inactiveLabel="Disattivato"
            />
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

      <form
        className="filters"
        aria-label="Filtri firmware"
        onSubmit={(event) => event.preventDefault()}
      >
        <div className="filters-toolbar">
          <span className="filter-count" role="status" aria-live="polite">
            {loading
              ? 'Caricamento firmware...'
              : activeFilterCount > 0
                ? `${filteredItems.length} di ${items.length} firmware`
                : `${items.length} firmware`}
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
            <label htmlFor="filter-firmware-status">Stato</label>
            <select
              id="filter-firmware-status"
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value);
                setPage(1);
              }}
            >
              <option value="">Tutti</option>
              <option value="active">Attivo</option>
              <option value="inactive">Disattivato</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="filter-firmware-hardware">Hardware</label>
            <select
              id="filter-firmware-hardware"
              value={hardwareFilter}
              onChange={(event) => {
                setHardwareFilter(event.target.value);
                setPage(1);
              }}
            >
              <option value="">Tutti</option>
              {hardware.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.code}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="filter-firmware-query">Cerca</label>
            <input
              id="filter-firmware-query"
              type="search"
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setPage(1);
              }}
              placeholder="Versione, descrizione o hardware"
              autoComplete="off"
            />
          </div>
        </div>
      </form>

      {loading ? (
        <p className="loading" role="status">
          Caricamento firmware...
        </p>
      ) : error && items.length === 0 ? null : items.length === 0 ? (
        <div className="empty-state">
          <h2>Nessun firmware</h2>
          <p>Carica il primo firmware con il modulo qui sopra.</p>
        </div>
      ) : filteredItems.length === 0 ? (
        <div className="empty-state">
          <h2>Nessun firmware trovato</h2>
          <p>Nessun firmware corrisponde ai filtri selezionati.</p>
          <div className="button-row empty-actions">
            <button type="button" className="secondary" onClick={clearFilters}>
              Azzera filtri
            </button>
          </div>
        </div>
      ) : (
        <DataTable
          columns={columns}
          rows={pageItems}
          rowKey={(item) => item.id}
          sortKey={sort.key}
          sortDirection={sort.direction}
          onSort={handleSort}
          page={currentPage}
          pageSize={PAGE_SIZE}
          total={filteredItems.length}
          onPageChange={setPage}
          ariaLabel="Catalogo firmware"
          caption="Catalogo firmware, colonne ordinabili. Usa le intestazioni per ordinare."
          paginationLabel="Paginazione firmware"
          loading={loading}
        />
      )}
    </section>
  );
}
