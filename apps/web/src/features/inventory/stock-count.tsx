import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { useEffect, useRef, useState } from 'react';
import { api, ApiError } from '../../api';
import { Panel } from '../../components';
import { displayDecimal } from '../../money';
import { CatalogPicker } from '../../inventory-picker';
import { label, message, permission } from './types';
import type { CatalogItem } from './types';

type Count = {
  id: string;
  warehouse_id: string;
  product_id: string;
  count_number: string;
  previous_quantity: string;
  counted_quantity: string;
  difference: string;
  reason: string;
  created_at: string;
};

type Snapshot = { balance: string; movement_count: string };
type CountBody = {
  warehouse_id: string;
  product_id: string;
  counted_quantity: string;
  movement_count: string;
  reason: string;
};

const path = '/inventory/stock-counts';

export function StockCounts({
  recordId,
  canCreate,
  permissions,
  navigate,
}: {
  recordId?: string;
  canCreate: boolean;
  permissions: string[];
  navigate: (id?: string) => void;
}) {
  const { t } = useLanguage();
  if (recordId === 'new') {
    return canCreate ? (
      <Panel title="New stock count">
        <CountForm onSaved={navigate} onCancel={() => navigate()} />
      </Panel>
    ) : (
      <p>{t('Your role does not include the permissions needed to adjust stock.')}</p>
    );
  }
  if (recordId)
    return (
      <>
        <button onClick={() => navigate()}>{t('Back to counts')}</button>
        <CountDetail id={recordId} permissions={permissions} />
      </>
    );
  return (
    <>
      {canCreate && (
        <button className="primary" onClick={() => navigate('new')}>
          {t('New stock count')}
        </button>
      )}
      <CountHistory openCount={navigate} />
    </>
  );
}

function CountForm({ onSaved, onCancel }: { onSaved: (id: string) => void; onCancel: () => void }) {
  const { t, language } = useLanguage();
  const [warehouse, setWarehouse] = useState<CatalogItem | null>(null);
  const [product, setProduct] = useState<CatalogItem | null>(null);
  const [quantity, setQuantity] = useState('');
  const [reason, setReason] = useState('');
  const [version, setVersion] = useState(0);
  const [loaded, setLoaded] = useState<{ key: string; snapshot: Snapshot }>();
  const [loadError, setLoadError] = useState('');
  const [error, setError] = useState('');
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [stale, setStale] = useState(false);
  const requestKey = useRef(crypto.randomUUID());
  const pending = useRef<CountBody | null>(null);
  const submitting = useRef(false);
  const warehouseId = warehouse?.id;
  const productId = product?.id;
  const key = `${warehouseId}:${productId}:${version}`;
  const snapshot = loaded?.key === key && !stale ? loaded.snapshot : undefined;

  useEffect(() => {
    if (!warehouseId || !productId) return;
    let active = true;
    setLoadError('');
    api<Snapshot[]>(
      `/inventory/warehouses/${warehouseId}/stock-levels?product_id=${productId}&limit=1`,
    )
      .then(([snapshot]) => {
        if (active) setLoaded({ key, snapshot: snapshot ?? { balance: '0', movement_count: '0' } });
      })
      .catch((error) => {
        if (active) setLoadError(message(error));
      });
    return () => {
      active = false;
    };
  }, [key, warehouseId, productId]);

  function refresh() {
    setStale(false);
    setError('');
    setVersion((current) => current + 1);
  }

  async function submit() {
    if (submitting.current || !pending.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      const result = await api<{ id: string }>(path, pending.current, requestKey.current);
      onSaved(result.id);
    } catch (error) {
      setError(message(error));
      if (!(error instanceof ApiError) || error.status >= 500) {
        setUncertain(true);
      } else if (!uncertain) {
        setReview(false);
        if (error.status === 409 && error.detail.startsWith('Stock moved')) setStale(true);
      }
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (busy || review || uncertain) return;
        setError('');
        if (!warehouseId || !productId || !snapshot) {
          setError('Choose a warehouse and product and load the current balance.');
          return;
        }
        if (!/^\d{1,14}(?:\.\d{1,6})?$/.test(quantity.trim()) || !reason.trim()) {
          setError('Enter a nonnegative quantity with up to six decimal places and a reason.');
          return;
        }
        pending.current = {
          warehouse_id: warehouseId,
          product_id: productId,
          counted_quantity: quantity.trim(),
          movement_count: snapshot.movement_count,
          reason: reason.trim(),
        };
        setReview(true);
      }}
    >
      <p>
        {t(
          'Record the quantity you counted at one warehouse. The adjustment applies immediately after confirmation.',
        )}
      </p>
      <fieldset disabled={busy || review || uncertain}>
        <CatalogPicker
          kind="warehouses"
          value={warehouse}
          onChange={(value) => {
            setWarehouse(value);
            setQuantity('');
            refresh();
          }}
        />
        <CatalogPicker
          kind="products"
          value={product}
          onChange={(value) => {
            setProduct(value);
            setQuantity('');
            refresh();
          }}
        />
        {warehouseId && productId && (
          <>
            {snapshot ? (
              <p>
                {t('Current stock:')}{' '}
                <strong>
                  {displayDecimal(snapshot.balance, 0, language)} {product?.unit_of_measure}
                </strong>
              </p>
            ) : stale ? (
              <p>{t('Reload the balance before reviewing this count.')}</p>
            ) : loadError ? (
              <p role="alert">{t(loadError)}</p>
            ) : (
              <p role="status">{t('Loading balance…')}</p>
            )}
            <button type="button" onClick={refresh}>
              {t('Reload balance')}
            </button>
            <label>
              {t('Counted quantity')}
              <input
                inputMode="decimal"
                required
                maxLength={21}
                value={quantity}
                onChange={(event) => setQuantity(event.target.value)}
              />
            </label>
            <label>
              {t('Reason')}
              <input
                required
                maxLength={500}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
            <button type="submit" className="primary" disabled={!snapshot}>
              {t('Review count')}
            </button>
          </>
        )}
      </fieldset>
      {error && <p role="alert">{t(error)}</p>}
      {uncertain ? (
        <div>
          <p>{t('The result is unknown. Retry the same count to recover it.')}</p>
          <button type="button" className="primary" disabled={busy} onClick={submit}>
            {busy ? t('Checking…') : t('Retry same count')}
          </button>
        </div>
      ) : (
        review &&
        snapshot &&
        warehouse &&
        product && (
          <section aria-label={t('Review stock count')}>
            <h3>{t('Confirm count')}</h3>
            <p>
              {label(product)}
              {' ' + t('at') + ' '}
              {label(warehouse)}
            </p>
            <p>
              {t('Current stock') + ' '}
              {displayDecimal(snapshot.balance, 0, language)}
              {' ' + t('· Counted stock')} {displayDecimal(quantity.trim(), 0, language)}{' '}
              {product.unit_of_measure}
            </p>
            <p>{reason.trim()}</p>
            <button type="button" className="primary" disabled={busy} onClick={submit}>
              {busy ? t('Saving…') : t('Confirm count')}
            </button>
            <button type="button" disabled={busy} onClick={() => setReview(false)}>
              {t('Edit count')}
            </button>
          </section>
        )
      )}
      {!uncertain && (
        <button type="button" disabled={busy} onClick={onCancel}>
          <Localized text={'Cancel'} />
        </button>
      )}
    </form>
  );
}

function CountHistory({ openCount }: { openCount: (id: string) => void }) {
  const { t, language } = useLanguage();
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [rows, setRows] = useState<Count[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    api<Count[]>(`${path}?limit=26&offset=${offset}`)
      .then((counts) => {
        if (active) setRows(counts);
      })
      .catch((error) => {
        if (active) setError(message(error));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [offset, version]);
  return (
    <Panel title="Count history">
      {loading ? (
        <p role="status">{t('Loading counts…')}</p>
      ) : error ? (
        <p role="alert">
          {t(error)}{' '}
          <button onClick={() => setVersion((current) => current + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : (
        <>
          {rows.length ? (
            <TableScroll label="Stock counts" className="inventory-table">
              <table>
                <thead>
                  <tr>
                    <th>
                      <Localized text={'Reference'} />
                    </th>
                    <th>{t('Counted')}</th>
                    <th>{t('Adjustment')}</th>
                    <th>{t('Recorded')}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.slice(0, 25).map((row) => (
                    <tr key={row.id}>
                      <td>
                        <button onClick={() => openCount(row.id)}>{row.count_number}</button>
                      </td>
                      <td>{displayDecimal(row.counted_quantity, 0, language)}</td>
                      <td>{displayDecimal(row.difference, 0, language)}</td>
                      <td>{new Date(row.created_at).toLocaleString(language)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          ) : (
            <p>{t('No stock counts on this page.')}</p>
          )}
          {(offset > 0 || rows.length > 25) && (
            <nav className="pagination" aria-label={t('Stock count pages')}>
              <button
                className="secondary"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - 25))}
              >
                <Localized text={'Previous page'} />
              </button>
              <span>
                {t('Page') + ' '}
                {Math.floor(offset / 25) + 1}
              </span>
              <button
                className="secondary"
                disabled={rows.length <= 25}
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

function CountDetail({ id, permissions }: { id: string; permissions: string[] }) {
  const { t, language } = useLanguage();
  const [row, setRow] = useState<Count>();
  const [warehouse, setWarehouse] = useState('Details restricted');
  const [product, setProduct] = useState('Details restricted');
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);
  const readWarehouse = permissions.includes(permission('warehouse'));
  const readCatalog = permissions.includes(permission('catalog'));
  useEffect(() => {
    let active = true;
    setError('');
    api<Count>(`${path}/${id}`)
      .then(async (row) => {
        if (!active) return;
        const [warehouse, product] = await Promise.all([
          readWarehouse
            ? api<CatalogItem>(`/inventory/warehouses/${row.warehouse_id}`).catch(() => null)
            : null,
          readCatalog
            ? api<CatalogItem>(`/inventory/products/${row.product_id}`).catch(() => null)
            : null,
        ]);
        if (!active) return;
        if (readWarehouse) setWarehouse(warehouse ? label(warehouse) : 'Warehouse unavailable');
        if (readCatalog) setProduct(product ? label(product) : 'Product unavailable');
        setRow(row);
      })
      .catch((error) => {
        if (active) setError(message(error));
      });
    return () => {
      active = false;
    };
  }, [id, version, readWarehouse, readCatalog]);
  if (error)
    return (
      <p role="alert">
        {t(error)}{' '}
        <button onClick={() => setVersion((current) => current + 1)}>
          <Localized text={'Try again'} />
        </button>
      </p>
    );
  if (!row) return <p role="status">{t('Loading count…')}</p>;
  return (
    <Panel title={row.count_number}>
      <p>
        {t('Warehouse:') + ' '}
        {warehouse}
      </p>
      <p>
        {t('Product:') + ' '}
        {product}
      </p>
      <dl>
        <dt>{t('Previous stock')}</dt>
        <dd>{displayDecimal(row.previous_quantity, 0, language)}</dd>
        <dt>{t('Counted stock')}</dt>
        <dd>{displayDecimal(row.counted_quantity, 0, language)}</dd>
        <dt>{t('Adjustment')}</dt>
        <dd>{displayDecimal(row.difference, 0, language)}</dd>
        <dt>{t('Reason')}</dt>
        <dd>{row.reason}</dd>
      </dl>
    </Panel>
  );
}
