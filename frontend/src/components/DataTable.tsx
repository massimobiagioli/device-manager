import { Fragment, type ReactNode } from 'react';
import { ChevronLeftIcon, ChevronRightIcon, SortIcon } from './Icons';
import { paginationSequence, type TableSortDirection } from '../lib/table';

export interface DataTableColumn<T> {
  key: string;
  label: string;
  width: string;
  className?: string;
  sortable?: boolean;
  render: (row: T) => ReactNode;
}

interface DataTableProps<T> {
  columns: Array<DataTableColumn<T>>;
  rows: T[];
  rowKey: (row: T) => string;
  sortKey: string;
  sortDirection: TableSortDirection;
  onSort: (key: string) => void;
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
  ariaLabel: string;
  caption: string;
  paginationLabel: string;
  loading?: boolean;
  tableClassName?: string;
  isRowExpanded?: (row: T) => boolean;
  renderExpandedRow?: (row: T) => ReactNode;
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  sortKey,
  sortDirection,
  onSort,
  page,
  pageSize,
  total,
  onPageChange,
  ariaLabel,
  caption,
  paginationLabel,
  loading = false,
  tableClassName = '',
  isRowExpanded,
  renderExpandedRow,
}: DataTableProps<T>) {
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  const currentPage = Math.min(Math.max(1, page), pageCount);
  const rangeStart = total === 0 ? 0 : (currentPage - 1) * pageSize + 1;
  const rangeEnd = Math.min(total, currentPage * pageSize);

  return (
    <>
      <div className="table-wrap" role="region" aria-label={ariaLabel} tabIndex={0}>
        <table className={`devices-table${tableClassName ? ` ${tableClassName}` : ''}`}>
          <caption className="sr-only">{caption}</caption>
          <colgroup>
            {columns.map((column) => (
              <col key={column.key} style={{ width: column.width }} />
            ))}
          </colgroup>
          <thead>
            <tr>
              {columns.map((column) => {
                const active = sortKey === column.key;
                return (
                  <th
                    key={column.key}
                    scope="col"
                    className={column.className}
                    aria-sort={
                      column.sortable === false
                        ? undefined
                        : active
                          ? sortDirection === 'asc'
                            ? 'ascending'
                            : 'descending'
                          : 'none'
                    }
                  >
                    {column.sortable === false ? (
                      <span className="table-head-label">{column.label}</span>
                    ) : (
                      <button
                        type="button"
                        className={`sort-button${active ? ' is-sorted' : ''}`}
                        onClick={() => onSort(column.key)}
                        aria-label={`Ordina per ${column.label}`}
                        title={`Ordina per ${column.label}`}
                      >
                        <span>{column.label}</span>
                        <SortIcon direction={active ? sortDirection : null} />
                      </button>
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const expanded = isRowExpanded?.(row) ?? false;
              return (
                <Fragment key={rowKey(row)}>
                  <tr className={`device-row${expanded ? ' is-open' : ''}`}>
                    {columns.map((column) => (
                      <td key={column.key} className={column.className}>
                        {column.render(row)}
                      </td>
                    ))}
                  </tr>
                  {expanded && renderExpandedRow && (
                    <tr className="monitor-row">
                      <td colSpan={columns.length}>{renderExpandedRow(row)}</td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      <nav className="pagination" aria-label={paginationLabel}>
        <p className="pagination-summary" aria-live="polite">
          Mostrando <strong>{rangeStart}–{rangeEnd}</strong> di <strong>{total}</strong>
        </p>
        <div className="pagination-controls">
          <button
            type="button"
            className="pagination-arrow"
            aria-label="Pagina precedente"
            title="Pagina precedente"
            onClick={() => onPageChange(currentPage - 1)}
            disabled={currentPage === 1 || loading}
          >
            <ChevronLeftIcon />
          </button>
          {paginationSequence(currentPage, pageCount).map((item, index) =>
            item === 'ellipsis' ? (
              <span className="pagination-ellipsis" key={`ellipsis-${index}`} aria-hidden="true">
                …
              </span>
            ) : (
              <button
                type="button"
                key={item}
                aria-label={`Pagina ${item}`}
                aria-current={item === currentPage ? 'page' : undefined}
                onClick={() => onPageChange(item)}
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
            onClick={() => onPageChange(currentPage + 1)}
            disabled={currentPage === pageCount || loading}
          >
            <ChevronRightIcon />
          </button>
        </div>
      </nav>
    </>
  );
}
