import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ApiError,
  apiErrorMessage,
  createFirmware,
  deleteFirmware,
  downloadFirmwareBoilerplate,
  listFirmware,
  listHardware,
  updateFirmware,
} from '../api';
import { DataTable, type DataTableColumn } from '../components/DataTable';
import { DownloadIcon, EditIcon, TrashIcon, PlusIcon, CheckIcon, LockIcon } from '../components/Icons';
import { ToggleSwitch } from '../components/ToggleSwitch';
import { sortTableRows, type TableSortDirection, type TableSortValue } from '../lib/table';
import type { FirmwareItem, HardwareItem } from '../types';

const PAGE_SIZE = 10;
const DOWNLOAD_TOAST_MS = 6500;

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
    case 'hardware_code':
      return item.hardware_code;
    default:
      return item.code;
  }
}

function triggerBrowserDownload(blob: Blob, filename: string) {
  const canObjectUrl = typeof URL.createObjectURL === 'function';
  const url = canObjectUrl ? URL.createObjectURL(blob) : '';
  const anchor = document.createElement('a');
  anchor.href = url || '#';
  anchor.download = filename;
  anchor.rel = 'noopener';
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  if (canObjectUrl) {
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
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
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDescription, setEditDescription] = useState('');
  const [editActive, setEditActive] = useState(true);
  const [editSubmitting, setEditSubmitting] = useState(false);
  const [guardTargetId, setGuardTargetId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<FirmwareItem | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleteInUse, setDeleteInUse] = useState(false);
  const [downloadId, setDownloadId] = useState<string | null>(null);
  const [downloadNotice, setDownloadNotice] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<{
    message: string;
    item: FirmwareItem;
  } | null>(null);
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [hardwareFilter, setHardwareFilter] = useState('');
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
  const toastTimerRef = useRef<number | null>(null);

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

  useEffect(
    () => () => {
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
    },
    [],
  );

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
      document.querySelector<HTMLButtonElement>(`[data-edit-id="${focusEditId}"]`)?.focus();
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
        closeDelete();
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
      const created = await createFirmware({
        hardware_id: hardwareId,
        code: code.trim().toUpperCase(),
        version: version.trim(),
        description: description.trim(),
        active,
      });
      setItems((previous) => [...previous, created]);
      setQuery('');
      setStatusFilter('');
      setHardwareFilter('');
      setSort({ key: 'code', direction: 'asc' });
      setPage(1);
      setCode('');
      setVersion('');
      setDescription('');
      setActive(true);
      setMessage(
        `Firmware ${created.code} · ${created.version} (${created.hardware_code}) aggiunto al catalogo.`,
      );
      setFocusBanner(true);
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nel salvataggio del firmware.'));
    } finally {
      setSubmitting(false);
    }
  }

  function beginEdit(item: FirmwareItem) {
    setEditingId(item.id);
    setEditDescription(item.description);
    setEditActive(item.active);
    setGuardTargetId(null);
    setError(null);
    setMessage(null);
    setDeleteTarget(null);
  }

  function requestEdit(item: FirmwareItem) {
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
      const updated = await updateFirmware(editingItem.id, {
        description: editDescription.trim(),
        active: editActive,
      });
      setItems((previous) => previous.map((row) => (row.id === updated.id ? updated : row)));
      setEditingId(null);
      setGuardTargetId(null);
      setMessage(`Firmware ${updated.code} · ${updated.version} aggiornato.`);
      setFocusEditId(updated.id);
      setFocusBanner(true);
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nell’aggiornamento del firmware.'));
    } finally {
      setEditSubmitting(false);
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
        `Firmware ${updated.code} · ${updated.version} ${updated.active ? 'attivato' : 'disattivato'}: compatibilità dispositivi ricalcolata.`,
      );
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nell’aggiornamento del firmware.'));
    } finally {
      setBusyId(null);
    }
  }

  function openDelete(item: FirmwareItem) {
    setDeleteTarget(item);
    setDeleteError(null);
    setDeleteInUse(false);
    setGuardTargetId(null);
  }

  function closeDelete() {
    const targetId = deleteTarget?.id;
    if (targetId) {
      document.querySelector<HTMLButtonElement>(`[data-delete-id="${targetId}"]`)?.focus();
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
      await deleteFirmware(deleteTarget.id);
      const removed = deleteTarget;
      setItems((previous) => previous.filter((row) => row.id !== removed.id));
      setDeleteTarget(null);
      setDeleteInUse(false);
      setMessage(
        `Firmware ${removed.code} · ${removed.version} (${removed.hardware_code}) eliminato dal catalogo.`,
      );
      setFocusBanner(true);
    } catch (err) {
      if (err instanceof ApiError && err.code === 'firmware_in_use') {
        setDeleteInUse(true);
      }
      if (err instanceof ApiError && err.code === 'firmware_in_use') {
        setDeleteError(err.problem.detail || 'Firmware in uso: disattivalo invece di eliminarlo.');
      } else {
        setDeleteError(apiErrorMessage(err, 'Errore nell’eliminazione del firmware.'));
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
      const updated = await updateFirmware(deleteTarget.id, { active: false });
      setItems((previous) => previous.map((row) => (row.id === updated.id ? updated : row)));
      setDeleteTarget(null);
      setDeleteInUse(false);
      setMessage(
        `Firmware ${updated.code} · ${updated.version} disattivato: compatibilità dispositivi ricalcolata.`,
      );
      setFocusBanner(true);
    } catch (err) {
      setDeleteError(apiErrorMessage(err, 'Errore nell’aggiornamento del firmware.'));
    } finally {
      setDeleteBusy(false);
    }
  }

  async function handleDownload(item: FirmwareItem) {
    setDownloadId(item.id);
    setDownloadError(null);
    setDownloadNotice(null);
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
      toastTimerRef.current = null;
    }
    const fallback = `boilerplate-${item.code}-${item.version}.zip`;
    try {
      const { blob, filename } = await downloadFirmwareBoilerplate(item.id, fallback);
      triggerBrowserDownload(blob, filename);
      setDownloadNotice(filename);
      toastTimerRef.current = window.setTimeout(() => {
        setDownloadNotice(null);
        toastTimerRef.current = null;
      }, DOWNLOAD_TOAST_MS);
    } catch (err) {
      setDownloadError({
        message: apiErrorMessage(
          err,
          'Errore nel download del Boilerplate firmware. Riprova.',
        ),
        item,
      });
    } finally {
      setDownloadId(null);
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
      key: 'code',
      label: 'Codice',
      width: '11%',
      render: (item) => <span className="fw-version fw-code">{item.code}</span>,
    },
    {
      key: 'hardware_code',
      label: 'Hardware',
      width: '13%',
      render: (item) => <span className="fw-version">{item.hardware_code}</span>,
    },
    {
      key: 'version',
      label: 'Versione',
      width: '10%',
      render: (item) => item.version,
    },
    {
      key: 'description',
      label: 'Descrizione',
      width: '21%',
      render: (item) => (
        <span className="catalog-description" title={item.description || undefined}>
          {item.description || '—'}
        </span>
      ),
    },
    {
      key: 'active',
      label: 'Attivo',
      width: '14%',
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
              aria-label={`${item.active ? 'Disattiva' : 'Attiva'} firmware ${item.code} ${item.version} per ${item.hardware_code}`}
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
      width: '31%',
      className: 'col-actions',
      sortable: false,
      render: (item) => {
        const editing = editingId === item.id;
        const downloading = downloadId === item.id;
        return (
          <div className="catalog-row-actions">
            <button
              type="button"
              className="secondary catalog-action"
              data-edit-id={item.id}
              onClick={() => requestEdit(item)}
              disabled={editing || editSubmitting}
              title={editing ? 'Salva o annulla la modifica in corso' : undefined}
              aria-label={`Modifica firmware ${item.code} ${item.version} per ${item.hardware_code}`}
            >
              <EditIcon />
              Modifica
            </button>
            <button
              type="button"
              className="catalog-download catalog-action"
              onClick={() => void handleDownload(item)}
              disabled={editing || downloading}
              aria-busy={downloading}
              title={
                editing
                  ? 'Salva o annulla la modifica in corso'
                  : 'ZIP con firmware bare-metal C11, Makefile (help predefinito, target flash), AGENTS.md, skills .agents e documenti .docs'
              }
              aria-label={`Scarica Boilerplate firmware ${item.code} ${item.version} per ${item.hardware_code}`}
            >
              <DownloadIcon />
              {downloading ? 'Preparazione…' : 'Scarica Boilerplate'}
            </button>
            <button
              type="button"
              className="secondary-danger catalog-action"
              data-delete-id={item.id}
              onClick={() => openDelete(item)}
              disabled={editing || editSubmitting}
              title={editing ? 'Salva o annulla la modifica in corso' : undefined}
              aria-label={`Elimina firmware ${item.code} ${item.version} per ${item.hardware_code}`}
            >
              <TrashIcon />
              Elimina
            </button>
          </div>
        );
      },
    },
  ];

  const guardTarget = guardTargetId
    ? items.find((item) => item.id === guardTargetId) ?? null
    : null;

  return (
    <section aria-labelledby="firmware-heading" className="stack">
      <div className="page-header">
        <div>
          <p className="eyebrow">Catalogo piattaforma</p>
          <h1 id="firmware-heading">Firmware</h1>
          <p className="muted">
            Gestisci codici, versioni e stato dei firmware. Scarica il Boilerplate per ottenere il
            progetto bare-metal C11 con Makefile e harness AI.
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
        aria-label={
          editingItem
            ? `Modifica firmware ${editingItem.code} ${editingItem.version} per ${editingItem.hardware_code}`
            : 'Nuovo firmware'
        }
        onSubmit={editingItem ? handleEdit : handleCreate}
      >
        <div className="catalog-form-heading">
          <h2>
            {editingItem
              ? `Modifica firmware · ${editingItem.code} · ${editingItem.version}`
              : 'Nuovo firmware'}
          </h2>
          <span className={`mode-pill${editingItem ? ' edit' : ''}`}>
            {editingItem ? 'Modifica' : 'Nuovo'}
          </span>
          {editingItem && editDirty && (
            <span className="dirty-dot">Modifiche non salvate</span>
          )}
        </div>
        <div className="catalog-form-grid catalog-form-grid-firmware">
          <div className="field">
            <label htmlFor="firmware-code">Codice</label>
            <div className="input-with-icon">
              <input
                id="firmware-code"
                className="code-input"
                value={editingItem ? editingItem.code : code}
                onChange={(event) => setCode(event.target.value.toUpperCase())}
                placeholder="es. ESP826"
                required={!editingItem}
                minLength={6}
                maxLength={6}
                pattern="[A-Za-z0-9]{6}"
                title="6 caratteri alfanumerici (A-Z, 0-9)"
                autoComplete="off"
                readOnly={Boolean(editingItem)}
                aria-readonly={editingItem ? 'true' : undefined}
                aria-describedby="firmware-code-help"
              />
              {editingItem ? (
                <LockIcon className="input-lock" />
              ) : (
                <span className="code-counter" aria-hidden="true">
                  {code.length}/6
                </span>
              )}
            </div>
            <small id="firmware-code-help" className="field-help">
              {editingItem ? 'Codice immutabile.' : '6 caratteri (A-Z, 0-9).'}
            </small>
          </div>
          <div className="field">
            <label htmlFor="firmware-hardware">Hardware</label>
            <div className="input-with-icon">
              <select
                id="firmware-hardware"
                value={editingItem ? editingItem.hardware_id : hardwareId}
                onChange={(event) => setHardwareId(event.target.value)}
                required={!editingItem}
                disabled={Boolean(editingItem)}
                aria-disabled={editingItem ? 'true' : undefined}
              >
                <option value="">Seleziona hardware</option>
                {hardware.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.code}
                    {item.active ? '' : ' — disattivato'}
                  </option>
                ))}
              </select>
              {editingItem && <LockIcon className="input-lock" />}
            </div>
            {editingItem && <small className="field-help">Hardware immutabile.</small>}
          </div>
          <div className="field">
            <label htmlFor="firmware-version">Versione</label>
            <div className="input-with-icon">
              <input
                id="firmware-version"
                value={editingItem ? editingItem.version : version}
                onChange={(event) => setVersion(event.target.value)}
                placeholder="1.0.0"
                required={!editingItem}
                autoComplete="off"
                readOnly={Boolean(editingItem)}
                aria-readonly={editingItem ? 'true' : undefined}
              />
              {editingItem && <LockIcon className="input-lock" />}
            </div>
            <small className="field-help">
              {editingItem ? 'Versione immutabile.' : 'SemVer, es. 1.0.0.'}
            </small>
          </div>
          <div className="field">
            <label htmlFor="firmware-description">Descrizione</label>
            <input
              id="firmware-description"
              ref={descriptionInputRef}
              value={editingItem ? editDescription : description}
              onChange={(event) =>
                editingItem
                  ? setEditDescription(event.target.value)
                  : setDescription(event.target.value)
              }
              placeholder="Descrizione firmware"
              autoComplete="off"
              maxLength={512}
            />
          </div>
          <div className="field field-switch">
            <span className="field-label">Stato</span>
            <ToggleSwitch
              id="firmware-active"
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
            disabled={(editingItem ? editSubmitting : submitting) || (!editingItem && !hardwareId)}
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
                Aggiungi firmware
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
                  {item.active ? '' : ' — disattivato'}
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
              placeholder="Codice, hardware, versione o descrizione"
              autoComplete="off"
            />
          </div>
        </div>
      </form>

      {deleteTarget && (
        <section
          className="confirm-panel danger"
          role="alertdialog"
          aria-labelledby="delete-firmware-title"
          aria-describedby="delete-firmware-desc"
        >
          <h2 id="delete-firmware-title">
            Eliminare firmware {deleteTarget.code} · {deleteTarget.version} (
            {deleteTarget.hardware_code})?
          </h2>
          <div className="confirm-identity">
            <span className="code-chip">{deleteTarget.code}</span>
            <span className="code-chip">{deleteTarget.hardware_code}</span>
            <span className="code-chip">{deleteTarget.version}</span>
            <span>{deleteTarget.description || '—'}</span>
          </div>
          <p id="delete-firmware-desc">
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
          tableClassName="catalog-table firmware-catalog-table"
        />
      )}

      <div className="toast-region" aria-live="polite" aria-atomic="true">
        {downloadNotice && (
          <div className="toast" role="status">
            <span className="toast-icon" aria-hidden="true">
              <CheckIcon />
            </span>
            <div>
              <strong>Boilerplate scaricato: {downloadNotice}</strong>
              <small>
                Firmware bare-metal C11, Makefile con help e flash, AGENTS.md, skills .agents e
                documenti .docs.
              </small>
            </div>
            <button
              type="button"
              className="toast-close"
              onClick={() => setDownloadNotice(null)}
              aria-label="Chiudi notifica"
            >
              ×
            </button>
          </div>
        )}
        {downloadError && (
          <div className="toast toast-error" role="alert">
            <span className="toast-icon" aria-hidden="true">
              !
            </span>
            <div>
              <strong>Download Boilerplate non riuscito</strong>
              <small>{downloadError.message}</small>
              <button
                type="button"
                className="toast-retry"
                onClick={() => void handleDownload(downloadError.item)}
              >
                Riprova
              </button>
            </div>
            <button
              type="button"
              className="toast-close"
              onClick={() => setDownloadError(null)}
              aria-label="Chiudi notifica"
            >
              ×
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
