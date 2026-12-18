import { useCallback, useEffect, useState } from 'react';
import { apiErrorMessage, createHardware, listHardware, updateHardware } from '../api';
import { DataTable, type DataTableColumn } from '../components/DataTable';
import { ToggleSwitch } from '../components/ToggleSwitch';
import { sortTableRows, type TableSortDirection, type TableSortValue } from '../lib/table';
import type { HardwareItem } from '../types';

const PAGE_SIZE = 10;

function hardwareSortValue(item: HardwareItem, key: string): TableSortValue {
  switch (key) {
    case 'description':
      return item.description;
    case 'active':
      return item.active;
    default:
      return item.code;
  }
}

export function HardwarePage() {
  const [items, setItems] = useState<HardwareItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [description, setDescription] = useState('');
  const [active, setActive] = useState(true);
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [sort, setSort] = useState<{ key: string; direction: TableSortDirection }>({
    key: 'code',
    direction: 'asc',
  });
  const [page, setPage] = useState(1);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const response = await listHardware();
      setItems(response.items);
      setError(null);
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nel caricamento degli hardware.'));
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
      setItems((previous) => [...previous, created]);
      setPage(1);
      setCode('');
      setDescription('');
      setActive(true);
      setMessage(`Hardware ${created.code} aggiunto al catalogo.`);
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nel salvataggio dell’hardware.'));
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
      setError(apiErrorMessage(err, 'Errore nell’aggiornamento dell’hardware.'));
    } finally {
      setBusyId(null);
    }
  }

  const normalizedQuery = query.trim().toLowerCase();
  const activeFilterCount = [normalizedQuery, statusFilter].filter(Boolean).length;
  const filteredItems = items.filter((item) => {
    if (statusFilter === 'active' && !item.active) {
      return false;
    }
    if (statusFilter === 'inactive' && item.active) {
      return false;
    }
    if (!normalizedQuery) {
      return true;
    }
    return `${item.code} ${item.description}`.toLowerCase().includes(normalizedQuery);
  });
  const sortedItems = sortTableRows(filteredItems, sort.key, sort.direction, hardwareSortValue);
  const pageCount = Math.max(1, Math.ceil(sortedItems.length / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount);
  const pageItems = sortedItems.slice(
    (currentPage - 1) * PAGE_SIZE,
    currentPage * PAGE_SIZE,
  );

  function clearFilters() {
    setQuery('');
    setStatusFilter('');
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

  const columns: Array<DataTableColumn<HardwareItem>> = [
    {
      key: 'code',
      label: 'Codice',
      width: '22%',
      render: (item) => <span className="fw-version">{item.code}</span>,
    },
    {
      key: 'description',
      label: 'Descrizione',
      width: '56%',
      render: (item) => item.description || '—',
    },
    {
      key: 'active',
      label: 'Attivo',
      width: '22%',
      render: (item) => (
        <button
          type="button"
          className={`secondary catalog-toggle ${item.active ? 'is-active' : ''}`}
          onClick={() => void toggleActive(item)}
          disabled={busyId === item.id}
          aria-label={`${item.active ? 'Disattiva' : 'Attiva'} hardware ${item.code}`}
        >
          {item.active ? 'Attivo' : 'Disattivato'}
        </button>
      ),
    },
  ];

  return (
    <section aria-labelledby="hardware-heading" className="stack">
      <div className="page-header">
        <div>
          <p className="eyebrow">Catalogo piattaforma</p>
          <h1 id="hardware-heading">Hardware</h1>
          <p className="muted">
            Tipi di hardware accettati dal sistema. Il codice è immutabile; il flag Attivo è
            l’unico campo modificabile dalla console e la compatibilità è calcolata dal sistema.
          </p>
        </div>
      </div>

      <form className="panel catalog-form" aria-label="Nuovo hardware" onSubmit={handleCreate}>
        <h2>Nuovo hardware</h2>
        <div className="catalog-form-grid catalog-form-grid-hardware">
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
          <div className="field field-switch">
            <span className="field-label">Stato</span>
            <ToggleSwitch
              id="hardware-active"
              checked={active}
              onChange={setActive}
              activeLabel="Attivo"
              inactiveLabel="Disattivato"
            />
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

      <form
        className="filters"
        aria-label="Filtri hardware"
        onSubmit={(event) => event.preventDefault()}
      >
        <div className="filters-toolbar">
          <span className="filter-count" role="status" aria-live="polite">
            {loading
              ? 'Caricamento hardware...'
              : activeFilterCount > 0
                ? `${filteredItems.length} di ${items.length} hardware`
                : `${items.length} hardware`}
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
            <label htmlFor="filter-hardware-status">Stato</label>
            <select
              id="filter-hardware-status"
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
            <label htmlFor="filter-hardware-query">Cerca</label>
            <input
              id="filter-hardware-query"
              type="search"
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setPage(1);
              }}
              placeholder="Codice o descrizione"
              autoComplete="off"
            />
          </div>
        </div>
      </form>

      {loading ? (
        <p className="loading" role="status">
          Caricamento hardware...
        </p>
      ) : error && items.length === 0 ? null : items.length === 0 ? (
        <div className="empty-state">
          <h2>Nessun hardware</h2>
          <p>Carica il primo hardware con il modulo qui sopra.</p>
        </div>
      ) : filteredItems.length === 0 ? (
        <div className="empty-state">
          <h2>Nessun hardware trovato</h2>
          <p>Nessun hardware corrisponde ai filtri selezionati.</p>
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
          ariaLabel="Catalogo hardware"
          caption="Catalogo hardware, colonne ordinabili. Usa le intestazioni per ordinare."
          paginationLabel="Paginazione hardware"
          loading={loading}
        />
      )}
    </section>
  );
}
