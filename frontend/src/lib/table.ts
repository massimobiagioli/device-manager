export type TableSortDirection = 'asc' | 'desc';
export type PageItem = number | 'ellipsis';

export type TableSortValue = string | number | boolean | null | undefined;

export function compareTableValues(a: TableSortValue, b: TableSortValue): number {
  if (a === b) {
    return 0;
  }
  if (a === null || a === undefined) {
    return 1;
  }
  if (b === null || b === undefined) {
    return -1;
  }
  if (typeof a === 'boolean' && typeof b === 'boolean') {
    return Number(a) - Number(b);
  }
  if (typeof a === 'number' && typeof b === 'number') {
    return a - b;
  }
  return String(a).localeCompare(String(b), 'it', {
    numeric: true,
    sensitivity: 'base',
  });
}

export function sortTableRows<T>(
  rows: T[],
  sortKey: string,
  direction: TableSortDirection,
  getValue: (row: T, key: string) => TableSortValue,
): T[] {
  const multiplier = direction === 'asc' ? 1 : -1;
  return rows
    .map((row, index) => ({ row, index }))
    .sort((left, right) => {
      const compared = compareTableValues(
        getValue(left.row, sortKey),
        getValue(right.row, sortKey),
      );
      if (compared !== 0) {
        return compared * multiplier;
      }
      return left.index - right.index;
    })
    .map(({ row }) => row);
}

export function paginationSequence(current: number, total: number): PageItem[] {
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
  const sorted = [...pages]
    .filter((page) => page >= 1 && page <= total)
    .sort((a, b) => a - b);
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
