import { IconChevronDown, IconChevronUp, IconSelector } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { EmptyState } from './ui';

export type SortDirection = 'asc' | 'desc';

export interface DataTableColumn<T> {
  key: string;
  header: ReactNode;
  render: (row: T) => ReactNode;
  align?: 'left' | 'right' | 'center';
  sortable?: boolean;
  sortValue?: (row: T) => string | number | null | undefined;
  headerClassName?: string;
  cellClassName?: string;
}

export interface DataTableProps<T> {
  columns: DataTableColumn<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  loading?: boolean;
  skeletonRows?: number;
  emptyTitle?: string;
  emptyDescription?: string;
  defaultSort?: { key: string; direction: SortDirection };
  onRowClick?: (row: T) => void;
}

function alignClass(align: 'left' | 'right' | 'center' | undefined): string {
  if (align === 'right') return 'text-right';
  if (align === 'center') return 'text-center';
  return 'text-left';
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  loading = false,
  skeletonRows = 5,
  emptyTitle = 'No records found',
  emptyDescription,
  defaultSort,
  onRowClick,
}: DataTableProps<T>) {
  const [sort, setSort] = useState<{ key: string; direction: SortDirection } | null>(
    defaultSort ?? null,
  );

  function toggleSort(columnKey: string) {
    setSort((prev) => {
      if (!prev || prev.key !== columnKey) {
        return { key: columnKey, direction: 'asc' };
      }
      if (prev.direction === 'asc') {
        return { key: columnKey, direction: 'desc' };
      }
      return null;
    });
  }

  const sortedRows = useMemo(() => {
    if (!sort) return rows;
    const col = columns.find((c) => c.key === sort.key);
    if (!col?.sortValue) return rows;
    const getter = col.sortValue;
    const mult = sort.direction === 'asc' ? 1 : -1;
    return [...rows].sort((a, b) => {
      const av = getter(a);
      const bv = getter(b);
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      if (typeof av === 'number' && typeof bv === 'number') {
        return (av - bv) * mult;
      }
      return String(av).localeCompare(String(bv), undefined, { numeric: true }) * mult;
    });
  }, [rows, columns, sort]);

  if (!loading && rows.length === 0) {
    return <EmptyState title={emptyTitle} description={emptyDescription} />;
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <thead>
          <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
            {columns.map((col, idx) => {
              const isSorted = sort?.key === col.key;
              const isSortable = Boolean(col.sortable && col.sortValue);
              const pad = idx === 0 ? 'px-5' : 'px-4';
              return (
                <th
                  key={col.key}
                  aria-sort={
                    isSortable
                      ? isSorted
                        ? sort?.direction === 'asc'
                          ? 'ascending'
                          : 'descending'
                        : 'none'
                      : undefined
                  }
                  className={`${pad} py-2.5 ${alignClass(col.align)} ${col.headerClassName ?? ''}`}
                >
                  {isSortable ? (
                    <button
                      type="button"
                      onClick={() => toggleSort(col.key)}
                      className={`inline-flex items-center gap-1 uppercase tracking-wider font-semibold cursor-pointer hover:text-ink ${
                        col.align === 'right' ? 'flex-row-reverse' : ''
                      }`}
                    >
                      <span>{col.header}</span>
                      {isSorted ? (
                        sort?.direction === 'asc' ? (
                          <IconChevronUp size={13} />
                        ) : (
                          <IconChevronDown size={13} />
                        )
                      ) : (
                        <IconSelector size={13} className="opacity-50" />
                      )}
                    </button>
                  ) : (
                    col.header
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody className="divide-y divide-border text-sm">
          {loading
            ? Array.from({ length: skeletonRows }, (_, rowIdx) => (
                <tr key={`skeleton-${rowIdx}`} aria-hidden="true">
                  {columns.map((col, colIdx) => (
                    <td
                      key={col.key}
                      className={`${colIdx === 0 ? 'px-5' : 'px-4'} py-3 ${alignClass(col.align)}`}
                    >
                      <div
                        className={`h-3.5 rounded bg-surface-subtle animate-pulse ${
                          col.align === 'right' ? 'ml-auto w-20' : 'w-28'
                        }`}
                      />
                    </td>
                  ))}
                </tr>
              ))
            : sortedRows.map((row) => (
                <tr
                  key={rowKey(row)}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  className={`hover:bg-surface-subtle/60 ${onRowClick ? 'cursor-pointer' : ''}`}
                >
                  {columns.map((col, idx) => (
                    <td
                      key={col.key}
                      className={`${idx === 0 ? 'px-5' : 'px-4'} py-3 ${alignClass(col.align)} ${
                        col.cellClassName ?? ''
                      }`}
                    >
                      {col.render(row)}
                    </td>
                  ))}
                </tr>
              ))}
        </tbody>
      </table>
    </div>
  );
}
