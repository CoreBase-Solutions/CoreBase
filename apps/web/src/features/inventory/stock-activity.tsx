import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../../api';
import { Panel } from '../../components';
import { displayDecimal } from '../../money';
import { label, message, permission } from './types';
import type { CatalogItem } from './types';

type Line = {
  id: string;
  direction: number;
  quantity: string;
  entry_kind: string;
  source_id: string | null;
  receipt_id: string | null;
  shipment_id: string | null;
  created_at: string;
};

const movementLabels: Record<string, string> = {
  receipt: 'Receipt',
  receipt_reversal: 'Receipt reversal',
  shipment: 'Shipment',
  shipment_reversal: 'Shipment reversal',
  transfer_in: 'Transfer in',
  transfer_out: 'Transfer out',
  count_adjustment: 'Stock count adjustment',
};

function sourceLink(line: Line, permissions: string[]) {
  const receipts = permissions.includes(permission('receipt'));
  const shipments = permissions.includes(permission('shipment'));
  if (line.receipt_id && receipts)
    return { section: 'Receipts', id: line.receipt_id, name: 'Open receipt' };
  if (line.shipment_id && shipments)
    return { section: 'Shipments', id: line.shipment_id, name: 'Open shipment' };
  if (!line.source_id || !receipts || !shipments) return null;
  if (line.entry_kind === 'count_adjustment')
    return { section: 'Counts', id: line.source_id, name: 'Open stock count' };
  if (line.entry_kind === 'transfer_in' || line.entry_kind === 'transfer_out')
    return { section: 'Transfers', id: line.source_id, name: 'Open transfer' };
  return null;
}

function localDayBoundary(day: string, nextDay = false) {
  if (!day) return null;
  const calendar = new Date(`${day}T00:00:00Z`);
  if (!Number.isFinite(calendar.getTime())) return null;
  if (nextDay) calendar.setUTCDate(calendar.getUTCDate() + 1);
  const local = new Date(calendar.toISOString().slice(0, -1));
  return local.getUTCFullYear() >= 1 && local.getUTCFullYear() <= 9999 ? local : null;
}

export function StockActivity({
  warehouse,
  product,
  permissions,
  onBack,
}: {
  warehouse: CatalogItem;
  product: { id: string; name: string };
  permissions: string[];
  onBack: () => void;
}) {
  const { t, language } = useLanguage();
  const [offset, setOffset] = useState(0);
  const [movementType, setMovementType] = useState('');
  const [dates, setDates] = useState<{ from?: string; before?: string }>({});
  const [dateError, setDateError] = useState('');
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState<{ key: string; rows: Line[]; error: string }>();
  const params = new URLSearchParams({
    product_id: product.id,
    newest_first: 'true',
    limit: '26',
    offset: String(offset),
  });
  if (movementType) params.set('movement_type', movementType);
  if (dates.from) params.set('created_from', dates.from);
  if (dates.before) params.set('created_before', dates.before);
  const path = `/inventory/warehouses/${warehouse.id}/ledger?${params}`;
  const key = `${path}:${retry}`;
  useEffect(() => {
    let active = true;
    api<Line[]>(path)
      .then((rows) => {
        if (active) setResult({ key, rows, error: '' });
      })
      .catch((error) => {
        if (active) setResult({ key, rows: [], error: message(error) });
      });
    return () => {
      active = false;
    };
  }, [path, key]);
  const page = result?.key === key ? result : undefined;
  const hasDates = Boolean(dates.from || dates.before);

  function applyDates(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const from = String(fields.get('from') ?? '');
    const to = String(fields.get('to') ?? '');
    const start = localDayBoundary(from);
    const end = localDayBoundary(to, true);
    if ((from && !start) || (to && !end) || (start && end && start >= end)) {
      setDateError('Enter a valid date range with the start on or before the end.');
      return;
    }
    setDateError('');
    setDates({ from: start?.toISOString(), before: end?.toISOString() });
    setOffset(0);
  }

  return (
    <Panel title="Stock activity">
      <button type="button" onClick={onBack}>
        <Localized text={'Back to stock'} />
      </button>
      <p>
        {label(warehouse)} · {product.name}
      </p>
      <label>
        <Localized text={'Movement type'} />
        <select
          value={movementType}
          onChange={(event) => {
            setMovementType(event.target.value);
            setOffset(0);
          }}
        >
          <option value="">
            <Localized text={'All movements'} />
          </option>
          <option value="receipt">
            <Localized text={'Receipts'} />
          </option>
          <option value="shipment">
            <Localized text={'Shipments'} />
          </option>
          <option value="transfer">
            <Localized text={'Transfers'} />
          </option>
          <option value="stock_count">
            <Localized text={'Stock count adjustments'} />
          </option>
        </select>
      </label>
      <form
        className="inline-form"
        onSubmit={applyDates}
        onReset={() => {
          setDateError('');
          setDates({});
          setOffset(0);
        }}
      >
        <label>
          <Localized text={'From date'} />
          <input type="date" name="from" />
        </label>
        <label>
          <Localized text={'To date'} />
          <input type="date" name="to" />
        </label>
        <button type="submit" className="secondary">
          <Localized text={'Apply dates'} />
        </button>
        {(hasDates || dateError) && (
          <button type="reset" className="text-button">
            <Localized text={'Clear dates'} />
          </button>
        )}
      </form>
      {dateError && <p role="alert">{t(dateError)}</p>}
      {!page ? (
        <p role="status">{t('Loading stock activity…')}</p>
      ) : page.error ? (
        <p role="alert">
          {t(page.error)}{' '}
          <button type="button" onClick={() => setRetry((value) => value + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : (
        <>
          {page.rows.length ? (
            <TableScroll label="Stock activity table" className="inventory-table">
              <table>
                <thead>
                  <tr>
                    <th scope="col">
                      <Localized text={'Movement'} />
                    </th>
                    <th scope="col">
                      <Localized text={'When'} />
                    </th>
                    <th scope="col">
                      <Localized text={'Change'} />
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {page.rows.slice(0, 25).map((line) => {
                    const source = sourceLink(line, permissions);
                    const date = new Date(line.created_at.replace(' ', 'T'));
                    return (
                      <tr key={line.id}>
                        <th scope="row">
                          {t(movementLabels[line.entry_kind] ?? t('Stock movement'))}
                          {source && (
                            <>
                              {' '}
                              ·{' '}
                              <a href={`/app/inventory/${source.section}/${source.id}`}>
                                {source.name}
                              </a>
                            </>
                          )}
                        </th>
                        <td>{date.toLocaleString(language)}</td>
                        <td>
                          {line.direction < 0 ? '−' : '+'}
                          {displayDecimal(line.quantity, 0, language)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </TableScroll>
          ) : (
            <p>
              {hasDates && !offset
                ? t('No movements match these filters.')
                : movementType && !offset
                  ? t('No movements of this type.')
                  : t('No stock movements on this page.')}
            </p>
          )}
          {(offset > 0 || page.rows.length > 25) && (
            <nav className="pagination" aria-label={t('Stock activity pages')}>
              <button
                className="secondary"
                type="button"
                disabled={!offset}
                onClick={() => setOffset(offset - 25)}
              >
                <Localized text={'Previous page'} />
              </button>
              <span>
                {t('Page') + ' '}
                {Math.floor(offset / 25) + 1}
              </span>
              <button
                className="secondary"
                type="button"
                disabled={page.rows.length <= 25}
                onClick={() => setOffset(offset + 25)}
              >
                <Localized text={'Next page'} />
              </button>
            </nav>
          )}
        </>
      )}
    </Panel>
  );
}
