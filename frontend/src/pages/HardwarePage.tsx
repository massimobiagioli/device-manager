import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ApiError,
  apiErrorMessage,
  createHardware,
  deleteHardware,
  listHardware,
  updateHardware,
} from '../api';
import { DataTable, type DataTableColumn } from '../components/DataTable';
import { EditIcon, PlusIcon, TrashIcon, CheckIcon, LockIcon } from '../components/Icons';
import { ActionMenu } from '../components/ActionMenu';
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
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDescription, setEditDescription] = useState('');
  const [editActive, setEditActive] = useState(true);
  const [editSubmitting, setEditSubmitting] = useState(false);
  const [guardTargetId, setGuardTargetId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<HardwareItem | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleteInUse, setDeleteInUse] = useState(false);
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [sort, setSort] = useState<{ key: string; direction: TableSortDirection }>({
    key: 'code',
    direction: 'asc',
  });
  const [page, setPage] = useState(1);
  const [focusEditId, setFocusEditId] = useState<string | null>(null);
  const [focusBanner, setFocusBanner] = useState(false);

  const descriptionInputRef = useRef<HTMLInputElement | null>(null);
  const bannerRef = useRef<HTMLDivElement | null>(null);
  const deleteCancelRef = useRef<HTMLButtonElement | null>(null);
  const deactivateRef = useRef<HTMLButtonElement | null>(null);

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

  const editingItem = editingId ? items.find((item) => item.id === editingId) ?? null : null;
  const editDirty = editingItem
    ? editDescription.trim() !== editingItem.description || editActive !== editingItem.active
    : false;

  useEffect(() => {
    if (editingId) {
      descriptionInputRef.current?.focus();
    }
  }, [editingId]);

  useEffect(() => {
    if (focusEditId && !editingId) {
      const button = document.querySelector<HTMLButtonElement>(
        `[data-hardware-actions="${focusEditId}"]`,
      );
      button?.focus();
      setFocusEditId(null);
    }
  }, [focusEditId, editingId]);

  useEffect(() => {
    if (focusBanner && bannerRef.current) {
      bannerRef.current.focus();
      setFocusBanner(false);
    }
  }, [focusBanner, message]);

  useEffect(() => {
    if (!deleteTarget) {
      return;
    }
    if (deleteError && deleteTarget.active) {
      deactivateRef.current?.focus();
    } else {
      deleteCancelRef.current?.focus();
    }
  }, [deleteTarget, deleteError]);

  useEffect(() => {
    if (!deleteTarget && !editingId && !guardTargetId) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') {
        return;
      }
      if (deleteTarget && !deleteBusy) {
        const targetId = deleteTarget.id;
        setDeleteTarget(null);
        setDeleteError(null);
        setDeleteInUse(false);
        window.setTimeout(() => {
          document.querySelector<HTMLButtonElement>(`[data-hardware-actions="${targetId}"]`)?.focus();
        }, 0);
        return;
      }
      if (guardTargetId) {
        setGuardTargetId(null);
        return;
      }
      if (editingId && !editSubmitting) {
        cancelEdit();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  });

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
      setQuery('');
      setStatusFilter('');
      setSort({ key: 'code', direction: 'asc' });
      setPage(1);
      setCode('');
      setDescription('');
      setActive(true);
      setMessage(`Hardware ${created.code} aggiunto al catalogo.`);
      setFocusBanner(true);
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nel salvataggio dell’hardware.'));
    } finally {
      setSubmitting(false);
    }
  }

  function beginEdit(item: HardwareItem) {
    setEditingId(item.id);
    setEditDescription(item.description);
    setEditActive(item.active);
    setGuardTargetId(null);
    setError(null);
    setMessage(null);
    setDeleteTarget(null);
  }

  function requestEdit(item: HardwareItem) {
    if (editingId === item.id) {
      return;
    }
    if (editingId && editDirty) {
      setGuardTargetId(item.id);
      return;
    }
    beginEdit(item);
  }

  function cancelEdit() {
    const previousId = editingId;
    setEditingId(null);
    setEditDescription('');
    setEditActive(true);
    setGuardTargetId(null);
    if (previousId) {
      setFocusEditId(previousId);
    }
  }

  async function handleEdit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editingItem) {
      return;
    }
    setEditSubmitting(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await updateHardware(editingItem.id, {
        description: editDescription.trim(),
        active: editActive,
      });
      setItems((previous) => previous.map((row) => (row.id === updated.id ? updated : row)));
      setEditingId(null);
      setGuardTargetId(null);
      setMessage(`Hardware ${updated.code} aggiornato.`);
      setFocusEditId(updated.id);
      setFocusBanner(true);
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nell’aggiornamento dell’hardware.'));
    } finally {
      setEditSubmitting(false);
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

  function openDelete(item: HardwareItem) {
    setDeleteTarget(item);
    setDeleteError(null);
    setDeleteInUse(false);
    setGuardTargetId(null);
  }

  function closeDelete() {
    const targetId = deleteTarget?.id;
    if (targetId) {
      document.querySelector<HTMLButtonElement>(`[data-hardware-actions="${targetId}"]`)?.focus();
    }
    setDeleteTarget(null);
    setDeleteError(null);
    setDeleteInUse(false);
  }

  async function confirmDelete() {
    if (!deleteTarget) {
      return;
    }
    setDeleteBusy(true);
    setDeleteError(null);
    try {
      await deleteHardware(deleteTarget.id);
      const removed = deleteTarget;
      setItems((previous) => previous.filter((row) => row.id !== removed.id));
      setDeleteTarget(null);
      setDeleteInUse(false);
      setMessage(`Hardware ${removed.code} eliminato dal catalogo.`);
      setFocusBanner(true);
    } catch (err) {
      if (err instanceof ApiError && err.code === 'hardware_in_use') {
        setDeleteInUse(true);
      }
      if (err instanceof ApiError && err.code === 'hardware_in_use') {
        setDeleteError(err.problem.detail || 'Hardware in uso: disattivalo invece di eliminarlo.');
      } else {
        setDeleteError(apiErrorMessage(err, 'Errore nell’eliminazione dell’hardware.'));
      }
    } finally {
      setDeleteBusy(false);
    }
  }

  async function deactivateInstead() {
    if (!deleteTarget) {
      return;
    }
    setDeleteBusy(true);
    setDeleteError(null);
    try {
      const updated = await updateHardware(deleteTarget.id, { active: false });
      setItems((previous) => previous.map((row) => (row.id === updated.id ? updated : row)));
      setDeleteTarget(null);
      setDeleteInUse(false);
      setMessage(
        `Hardware ${updated.code} disattivato: compatibilità dispositivi ricalcolata.`,
      );
      setFocusBanner(true);
    } catch (err) {
      setDeleteError(apiErrorMessage(err, 'Errore nell’aggiornamento dell’hardware.'));
    } finally {
      setDeleteBusy(false);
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
      width: '48%',
      render: (item) => (
        <span className="catalog-description" title={item.description || undefined}>
          {item.description || '—'}
        </span>
      ),
    },
    {
      key: 'active',
      label: 'Attivo',
      width: '20%',
      render: (item) => {
        const editing = editingId === item.id;
        return (
          <div className="catalog-status-cell">
            <button
              type="button"
              role="switch"
              aria-checked={item.active}
              className={`secondary catalog-toggle ${item.active ? 'is-active' : ''}`}
              onClick={() => void toggleActive(item)}
              disabled={busyId === item.id || editing || editSubmitting}
              aria-busy={busyId === item.id}
              title={editing ? 'Salva o annulla la modifica in corso' : undefined}
              aria-label={`${item.active ? 'Disattiva' : 'Attiva'} hardware ${item.code}`}
            >
              {busyId === item.id ? 'Aggiornamento…' : item.active ? 'Attivo' : 'Disattivato'}
            </button>
            {editing && <span className="edit-note">In modifica</span>}
          </div>
        );
      },
    },
    {
      key: 'actions',
      label: 'Azioni',
      width: '10%',
      className: 'col-actions',
      sortable: false,
      render: (item) => {
        const editing = editingId === item.id;
        return (
          <ActionMenu
            variant="icon"
            triggerData={{ 'data-hardware-actions': item.id }}
            ariaLabel={`Azioni hardware ${item.code}`}
            menuAriaLabel={`Azioni per hardware ${item.code}`}
            items={[
              {
                id: 'edit',
                label: 'Modifica',
                icon: <EditIcon />,
                onSelect: () => requestEdit(item),
                disabled: editing || editSubmitting,
                title: editing ? 'Salva o annulla la modifica in corso' : undefined,
                data: { editId: item.id, 'data-edit-id': item.id },
              },
              {
                id: 'delete',
                label: 'Elimina',
                icon: <TrashIcon />,
                danger: true,
                dividerBefore: true,
                onSelect: () => openDelete(item),
                disabled: editing || editSubmitting,
                title: editing ? 'Salva o annulla la modifica in corso' : undefined,
                data: { deleteId: item.id, 'data-delete-id': item.id },
              },
            ]}
          />
        );
      },
    },
  ];

  const guardTarget = guardTargetId
    ? items.find((item) => item.id === guardTargetId) ?? null
    : null;

  return (
    <section aria-labelledby="hardware-heading" className="stack">
      <div className="page-header">
        <div>
          <p className="eyebrow">Catalogo piattaforma</p>
          <h1 id="hardware-heading">Hardware</h1>
          <p className="muted">
            Gestisci i codici hardware, le descrizioni e lo stato di attivazione. La compatibilità
            dei dispositivi è calcolata dal sistema.
          </p>
        </div>
      </div>

      {error && (
        <div className="error-banner" role="alert">
          <p>{error}</p>
          <button type="button" className="secondary" onClick={() => void load()}>
            Riprova
          </button>
        </div>
      )}
      {message && (
        <div className="success-banner" role="status" tabIndex={-1} ref={bannerRef}>
          {message}
          <button
            type="button"
            className="link-button banner-close"
            onClick={() => setMessage(null)}
            aria-label="Chiudi messaggio"
          >
            Chiudi
          </button>
        </div>
      )}

      {guardTarget && (
        <div className="confirm-panel" role="status">
          <h2>Hai modifiche non salvate su questo elemento.</h2>
          <div className="button-row">
            <button
              type="button"
              className="primary"
              onClick={() => {
                setGuardTargetId(null);
                descriptionInputRef.current?.focus();
              }}
            >
              Continua la modifica
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => {
                const target = guardTarget;
                setGuardTargetId(null);
                beginEdit(target);
              }}
            >
              Scarta modifiche
            </button>
          </div>
        </div>
      )}

      <form
        className={`panel catalog-form${editingItem ? ' is-editing' : ''}`}
        aria-label={editingItem ? `Modifica hardware ${editingItem.code}` : 'Nuovo hardware'}
        onSubmit={editingItem ? handleEdit : handleCreate}
      >
        <div className="catalog-form-heading">
          <h2>{editingItem ? `Modifica hardware · ${editingItem.code}` : 'Nuovo hardware'}</h2>
          <span className={`mode-pill${editingItem ? ' edit' : ''}`}>
            {editingItem ? 'Modifica' : 'Nuovo'}
          </span>
          {editingItem && editDirty && (
            <span className="dirty-dot">Modifiche non salvate</span>
          )}
        </div>
        <div className="catalog-form-grid catalog-form-grid-hardware">
          <div className="field">
            <label htmlFor="hardware-code">Codice</label>
            <div className="input-with-icon">
              <input
                id="hardware-code"
                value={editingItem ? editingItem.code : code}
                onChange={(event) => setCode(event.target.value)}
                placeholder="es. ESP32_2018"
                required
                autoComplete="off"
                readOnly={Boolean(editingItem)}
                aria-readonly={editingItem ? 'true' : undefined}
              />
              {editingItem && <LockIcon className="input-lock" />}
            </div>
            <small className="field-help">
              {editingItem
                ? 'Codice immutabile dopo la creazione.'
                : '2–64 caratteri: lettere, numeri, . - _.'}
            </small>
          </div>
          <div className="field">
            <label htmlFor="hardware-description">Descrizione</label>
            <input
              id="hardware-description"
              ref={descriptionInputRef}
              value={editingItem ? editDescription : description}
              onChange={(event) =>
                editingItem
                  ? setEditDescription(event.target.value)
                  : setDescription(event.target.value)
              }
              placeholder="Descrizione hardware"
              autoComplete="off"
              maxLength={512}
            />
          </div>
          <div className="field field-switch">
            <span className="field-label">Stato</span>
            <ToggleSwitch
              id="hardware-active"
              checked={editingItem ? editActive : active}
              onChange={editingItem ? setEditActive : setActive}
              activeLabel="Attivo"
              inactiveLabel="Disattivato"
            />
          </div>
        </div>
        <div className="button-row">
          <button
            type="submit"
            className="primary"
            disabled={editingItem ? editSubmitting : submitting}
            aria-busy={editingItem ? editSubmitting : submitting}
          >
            {editingItem ? (
              editSubmitting ? (
                'Salvataggio…'
              ) : (
                <>
                  <CheckIcon />
                  Salva modifiche
                </>
              )
            ) : submitting ? (
              'Salvataggio…'
            ) : (
              <>
                <PlusIcon />
                Aggiungi hardware
              </>
            )}
          </button>
          {editingItem && (
            <button
              type="button"
              className="secondary"
              onClick={cancelEdit}
              disabled={editSubmitting}
            >
              Annulla
            </button>
          )}
        </div>
      </form>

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

      {deleteTarget && (
        <section
          className="confirm-panel danger"
          role="alertdialog"
          aria-labelledby="delete-hardware-title"
          aria-describedby="delete-hardware-desc"
        >
          <h2 id="delete-hardware-title">Eliminare hardware {deleteTarget.code}?</h2>
          <div className="confirm-identity">
            <span className="code-chip">{deleteTarget.code}</span>
            <span>{deleteTarget.description || '—'}</span>
          </div>
          <p id="delete-hardware-desc">
            L’operazione è definitiva: la voce sparirà dal catalogo e non sarà più accettata nei
            RobotFile o nei dispositivi. Se è già in uso, il sistema rifiuterà l’eliminazione e
            potrai disattivarla.
          </p>
          {deleteError && (
            <div className="confirm-error" role="alert">
              {deleteError}
            </div>
          )}
          <div className="button-row">
            <button
              type="button"
              className="danger"
              onClick={() => void confirmDelete()}
              disabled={deleteBusy}
              aria-busy={deleteBusy}
            >
              <TrashIcon />
              {deleteBusy ? 'Eliminazione…' : 'Elimina definitivamente'}
            </button>
            {deleteError && deleteInUse && deleteTarget.active && (
              <button
                type="button"
                className="secondary"
                ref={deactivateRef}
                onClick={() => void deactivateInstead()}
                disabled={deleteBusy}
              >
                Disattiva invece
              </button>
            )}
            <button
              type="button"
              className="secondary"
              ref={deleteCancelRef}
              onClick={closeDelete}
              disabled={deleteBusy}
            >
              Annulla
            </button>
          </div>
        </section>
      )}

      {loading ? (
        <p className="loading" role="status">
          Caricamento hardware...
        </p>
      ) : error && items.length === 0 ? null : items.length === 0 ? (
        <div className="empty-state">
          <h2>Nessun hardware</h2>
          <p>Crea il primo hardware con il modulo qui sopra.</p>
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
          tableClassName="catalog-table hardware-catalog-table"
        />
      )}
    </section>
  );
}
