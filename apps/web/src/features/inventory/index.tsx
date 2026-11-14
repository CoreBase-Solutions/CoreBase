import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { useEffect, useState } from 'react';
import { api, ApiError } from '../../api';
import { Panel, WorkspaceHeader } from '../../components';
import { displayDecimal } from '../../money';
import { MovementForm } from './movement-form';
import { CatalogForm } from './catalog-form';
import { CatalogPicker, catalogLabel } from '../../inventory-picker';
import { StockCounts } from './stock-count';
import { ReorderPoints } from './reorder';
import { StockActivity } from './stock-activity';
import { label, message, movementName, permission } from './types';
import type { CatalogItem, Movement, MovementKind } from './types';
import './inventory.css';

type Props = {
  permissions: string[];
  section: string;
  recordId?: string;
  navigate: (section: string, id?: string) => void;
};
export function InventoryWorkspace({ permissions, section, recordId, navigate }: Props) {
  const { t } = useLanguage();
  const tab = [
    'Products',
    'Warehouses',
    'Receipts',
    'Shipments',
    'Transfers',
    'Counts',
    'Reorder points',
  ].includes(section)
    ? section
    : 'Stock';
  const resource =
    tab === 'Products'
      ? 'catalog'
      : tab === 'Receipts'
        ? 'receipt'
        : tab === 'Shipments'
          ? 'shipment'
          : 'warehouse';
  const can = (resource: string, action = 'read') =>
    permissions.includes(permission(resource, action));
  const transfer = tab === 'Transfers';
  const count = tab === 'Counts';
  const reorder = tab === 'Reorder points';
  const kind =
    tab === 'Receipts'
      ? 'receipts'
      : tab === 'Shipments'
        ? 'shipments'
        : transfer
          ? 'transfers'
          : null;
  const canReadStockControl = can('receipt') && can('shipment');
  const canReorder = can('reorder', 'manage') && can('catalog') && can('warehouse');
  const canRead = reorder ? canReorder : transfer || count ? canReadStockControl : can(resource);
  const canManage =
    transfer || count
      ? can('receipt', 'manage') && can('shipment', 'manage')
      : can(resource, 'manage');
  const canCreate = canManage && can('catalog') && can('warehouse');
  const tabs = ['Stock', 'Products', 'Warehouses', 'Receipts', 'Shipments'];
  if (canReadStockControl) tabs.push('Transfers', 'Counts');
  if (canReorder) tabs.push('Reorder points');
  return (
    <div className="inventory-workspace">
      <WorkspaceHeader module="inventory" title="Inventory">
        <nav className="tabs" aria-label={t('Inventory sections')}>
          {tabs.map((name) => (
            <a
              key={name}
              aria-current={tab === name ? 'page' : undefined}
              href={`/app/inventory/${encodeURIComponent(name)}`}
              onClick={(e) => {
                e.preventDefault();
                navigate(name);
              }}
            >
              <Localized text={name} />
            </a>
          ))}
        </nav>
      </WorkspaceHeader>
      <h2>
        <Localized text={tab} />
      </h2>
      {!canRead ? (
        <p>{t('Your role does not include access to this section.')}</p>
      ) : reorder ? (
        <ReorderPoints />
      ) : count ? (
        <StockCounts
          recordId={recordId}
          canCreate={canCreate}
          permissions={permissions}
          navigate={(id) => navigate(tab, id)}
        />
      ) : kind ? (
        <>
          {recordId === 'new' ? (
            canCreate ? (
              <Panel title={t('New {0}', t(movementName[kind]))}>
                <MovementForm
                  kind={kind}
                  onSaved={(id) => navigate(tab, id)}
                  onCancel={() => navigate(tab)}
                />
              </Panel>
            ) : (
              <p>
                {t(
                  'Your role does not include the permissions needed to create movements and select products and warehouses.',
                )}
              </p>
            )
          ) : recordId ? (
            <>
              <button onClick={() => navigate(tab)}>
                {t('Back to') + ' '}
                {t(kind)}
              </button>
              <MovementDetail key={recordId} kind={kind} id={recordId} permissions={permissions} />
            </>
          ) : (
            <>
              {canCreate && (
                <button className="primary" onClick={() => navigate(tab, 'new')}>
                  {t('New') + ' '}
                  {t(movementName[kind])}
                </button>
              )}
              <MovementList kind={kind} navigate={(id) => navigate(tab, id)} />
            </>
          )}
        </>
      ) : tab === 'Stock' ? (
        <StockWorkspace
          permissions={permissions}
          recordId={recordId}
          navigate={(id) => navigate('Stock', id)}
        />
      ) : (
        <CatalogWorkspace
          kind={tab === 'Products' ? 'products' : 'warehouses'}
          permissions={permissions}
          openProductStock={
            tab === 'Products' && can('warehouse') ? (id) => navigate('Stock', id) : undefined
          }
        />
      )}
    </div>
  );
}

function MovementList({ kind, navigate }: { kind: MovementKind; navigate: (id: string) => void }) {
  const { t, language } = useLanguage();
  const [rows, setRows] = useState<Movement[]>([]),
    [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(true),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setBusy(true);
    setError('');
    api<Movement[]>(`/inventory/${kind}?limit=26&offset=${offset}`)
      .then((data) => {
        if (active) setRows(data);
      })
      .catch((e) => {
        if (active) setError(message(e));
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [kind, offset, retry]);
  return (
    <Panel title={kind.charAt(0).toUpperCase() + kind.slice(1)}>
      {busy ? (
        <p role="status">{t('Loading movements…')}</p>
      ) : error ? (
        <p role="alert">
          {t(error)}{' '}
          <button onClick={() => setRetry((v) => v + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : (
        <>
          {!rows.length ? (
            <p>{t('No movements on this page.')}</p>
          ) : (
            <TableScroll label="Stock movements" className="inventory-table">
              <table>
                <thead>
                  <tr>
                    <th>
                      <Localized text={'Reference'} />
                    </th>
                    <th>
                      <Localized text={'Status'} />
                    </th>
                    <th>{t('Created')}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.slice(0, 25).map((row) => (
                    <tr key={row.id}>
                      <td>
                        <button className="text-button" onClick={() => navigate(row.id)}>
                          {row.receipt_number ?? row.shipment_number ?? row.transfer_number}
                        </button>
                      </td>
                      <td>{t(row.status ?? t('Completed'))}</td>
                      <td>{new Date(row.created_at).toLocaleString(language)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          )}
          <Pages offset={offset} more={rows.length > 25} setOffset={setOffset} />
        </>
      )}
    </Panel>
  );
}

function MovementDetail({
  kind,
  id,
  permissions,
}: {
  kind: MovementKind;
  id: string;
  permissions: string[];
}) {
  const { t, language } = useLanguage();
  const [row, setRow] = useState<Movement | null>(null),
    [names, setNames] = useState<Record<string, string>>({});
  const [warehouse, setWarehouse] = useState('Warehouse details restricted'),
    [destination, setDestination] = useState('Warehouse details restricted'),
    [busy, setBusy] = useState(true),
    [error, setError] = useState(''),
    [actionError, setActionError] = useState('');
  const [retry, setRetry] = useState(0),
    [confirm, setConfirm] = useState(false),
    [saving, setSaving] = useState(false);
  const catalog = permissions.includes(permission('catalog')),
    warehouses = permissions.includes(permission('warehouse'));
  useEffect(() => {
    let active = true;
    setBusy(true);
    setRow(null);
    setError('');
    api<Movement>(`/inventory/${kind}/${id}`)
      .then(async (data) => {
        if (!active) return;
        setRow(data);
        if (warehouses) {
          const sourceId = data.source_warehouse_id ?? data.warehouse_id;
          const [sourceName, destinationName] = await Promise.all([
            warehouseName(sourceId),
            warehouseName(data.destination_warehouse_id),
          ]);
          if (active) {
            setWarehouse(sourceName);
            setDestination(destinationName);
          }
        }
        if (catalog) {
          const pairs = await Promise.all(
            data.lines.map(async (line) => {
              const product = await api<CatalogItem>(
                `/inventory/products/${line.product_id}`,
              ).catch(() => null);
              return [
                line.product_id,
                product ? `${label(product)} (${product.unit_of_measure})` : 'Product unavailable',
              ];
            }),
          );
          if (active) setNames(Object.fromEntries(pairs));
        }
      })
      .catch((e) => {
        if (active) setError(message(e));
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [kind, id, retry, catalog, warehouses]);
  async function reverse() {
    if (saving) return;
    setSaving(true);
    setActionError('');
    try {
      await api(`/inventory/${kind}/${id}/cancel`, {});
      setConfirm(false);
    } catch (e) {
      setActionError(message(e) + ' The current movement status is shown below.');
    } finally {
      setSaving(false);
      setRetry((v) => v + 1);
    }
  }
  return (
    <Panel title="Stock movement">
      {actionError && <p role="alert">{t(actionError)}</p>}
      {busy ? (
        <p role="status">{t('Loading movement…')}</p>
      ) : (
        <>
          {error && (
            <p role="alert">
              {t(error)}{' '}
              <button onClick={() => setRetry((v) => v + 1)}>{t('Reload movement')}</button>
            </p>
          )}
          {row && (
            <>
              <h3>{row.receipt_number ?? row.shipment_number ?? row.transfer_number}</h3>
              <p>
                {t('Status:') + ' '}
                <strong>{t(row.status ?? t('Completed'))}</strong>
              </p>
              {kind === 'transfers' ? (
                <>
                  <p>
                    {t('From:') + ' '}
                    {warehouse}
                  </p>
                  <p>
                    {t('To:') + ' '}
                    {destination}
                  </p>
                </>
              ) : (
                <p>
                  {t('Warehouse:') + ' '}
                  {warehouse}
                </p>
              )}
              {row.note && (
                <p>
                  {t('Note:') + ' '}
                  {row.note}
                </p>
              )}
              <TableScroll label="Movement items" className="inventory-table">
                <table>
                  <thead>
                    <tr>
                      <th>
                        <Localized text={'Product'} />
                      </th>
                      <th>
                        <Localized text={'Quantity'} />
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {row.lines.map((line, index) => (
                      <tr key={line.product_id}>
                        <td>
                          {catalog
                            ? (names[line.product_id] ?? 'Loading product…')
                            : t('Item {0} (details restricted)', index + 1)}
                        </td>
                        <td>{displayDecimal(line.quantity, 0, language)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableScroll>
              {kind !== 'transfers' &&
                row.status !== 'cancelled' &&
                permissions.includes(
                  permission(kind === 'receipts' ? 'receipt' : 'shipment', 'manage'),
                ) &&
                (confirm ? (
                  <div>
                    <p>
                      {t('Reverse this movement?')}{' '}
                      {kind === 'receipts'
                        ? t(
                            'This removes the received stock and requires enough stock to remain available.',
                          )
                        : t('This returns the shipped stock to this warehouse.')}{' '}
                      {t('The original and its reversal stay in history.')}
                    </p>
                    <button disabled={saving} onClick={reverse}>
                      {t('Confirm reversal')}
                    </button>
                    <button disabled={saving} onClick={() => setConfirm(false)}>
                      {t('Keep movement')}
                    </button>
                  </div>
                ) : (
                  <button onClick={() => setConfirm(true)}>{t('Reverse movement')}</button>
                ))}
            </>
          )}
        </>
      )}
    </Panel>
  );
}

async function warehouseName(id: string | undefined) {
  if (!id) return '';
  const warehouse = await api<CatalogItem>(`/inventory/warehouses/${id}`).catch(() => null);
  return warehouse ? label(warehouse) : 'Warehouse unavailable';
}

function CatalogList({
  kind,
  openProductStock,
}: {
  kind: 'products' | 'warehouses';
  openProductStock?: (id: string) => void;
}) {
  const { t } = useLanguage();
  const [rows, setRows] = useState<CatalogItem[]>([]),
    [offset, setOffset] = useState(0),
    [query, setQuery] = useState(''),
    [search, setSearch] = useState('');
  const [busy, setBusy] = useState(true),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setBusy(true);
    setError('');
    api<CatalogItem[]>(
      `/inventory/${kind}?limit=26&offset=${offset}&q=${encodeURIComponent(search)}`,
    )
      .then((data) => {
        if (active) setRows(data);
      })
      .catch((e) => {
        if (active) setError(message(e));
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [kind, offset, search, retry]);
  return (
    <Panel title={kind === 'products' ? 'Products' : 'Warehouses'}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setSearch(query.trim());
          setOffset(0);
          setRetry((v) => v + 1);
        }}
      >
        <label>
          <Localized text={'Search code or name'} />
          <input value={query} maxLength={100} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <button>
          <Localized text={'Search'} />
        </button>
      </form>
      {busy ? (
        <p role="status">
          {t('Loading') + ' '}
          {t(kind)}…
        </p>
      ) : error ? (
        <p role="alert">
          {t(error)}{' '}
          <button onClick={() => setRetry((v) => v + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : (
        <>
          {!rows.length ? (
            <p>
              {t('No') + ' '}
              {t(kind)}
              {' ' + t('on this page.')}
            </p>
          ) : (
            <TableScroll
              label={kind === 'products' ? 'Products' : 'Warehouses'}
              className="inventory-table"
            >
              <table>
                <thead>
                  <tr>
                    <th>
                      <Localized text={'Code'} />
                    </th>
                    <th>
                      <Localized text={'Name'} />
                    </th>
                    {kind === 'products' && (
                      <th>
                        <Localized text={'Unit'} />
                      </th>
                    )}
                    <th>
                      <Localized text={'Status'} />
                    </th>
                    {openProductStock && (
                      <th>
                        <Localized text={'Stock'} />
                      </th>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {rows.slice(0, 25).map((row) => (
                    <tr key={row.id}>
                      <td>{row.code}</td>
                      <td>{row.name}</td>
                      {kind === 'products' && <td>{row.unit_of_measure}</td>}
                      <td>{row.deactivated_at ? t('Archived') : t('Active')}</td>
                      {openProductStock && (
                        <td>
                          <a
                            href={`/app/inventory/Stock/${row.id}`}
                            aria-label={t('View stock for {0}', catalogLabel(row))}
                            onClick={(event) => {
                              if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
                                return;
                              event.preventDefault();
                              openProductStock(row.id);
                            }}
                          >
                            <Localized text={'View stock'} />
                          </a>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          )}
          <Pages offset={offset} more={rows.length > 25} setOffset={setOffset} />
        </>
      )}
    </Panel>
  );
}

type StockLevel = {
  product_id: string;
  balance: string;
  product?: { code: string; name: string; unit_of_measure: string };
};

const productStockPicker = 'by-product';

function StockWorkspace({
  permissions,
  recordId,
  navigate,
}: {
  permissions: string[];
  recordId?: string;
  navigate: (id?: string) => void;
}) {
  const { t } = useLanguage();
  const byProduct = Boolean(recordId);
  const canCatalog = permissions.includes(permission('catalog'));
  const productId = recordId === productStockPicker ? undefined : recordId;
  return (
    <>
      {canCatalog && (
        <div className="inventory-stock-views" role="group" aria-label={t('Stock view')}>
          <button
            type="button"
            className={byProduct ? 'secondary' : 'primary'}
            aria-pressed={!byProduct}
            onClick={() => {
              if (byProduct) navigate();
            }}
          >
            <Localized text={'By warehouse'} />
          </button>
          <button
            type="button"
            className={byProduct ? 'primary' : 'secondary'}
            aria-pressed={byProduct}
            onClick={() => {
              if (!byProduct) navigate(productStockPicker);
            }}
          >
            <Localized text={'By product'} />
          </button>
        </div>
      )}
      {byProduct ? (
        canCatalog ? (
          <ProductStockSelection
            permissions={permissions}
            productId={productId}
            navigate={navigate}
          />
        ) : (
          <Panel title="Stock by product">
            <p>{t('Your role does not include product catalog access.')}</p>
            <button type="button" onClick={() => navigate()}>
              {t('Back to stock by warehouse')}
            </button>
          </Panel>
        )
      ) : (
        <StockView permissions={permissions} />
      )}
    </>
  );
}

type StockLocation = CatalogItem & { balance: string };

function ProductStockSelection({
  permissions,
  productId,
  navigate,
}: {
  permissions: string[];
  productId?: string;
  navigate: (id?: string) => void;
}) {
  const { t } = useLanguage();
  const [lookup, setLookup] = useState<{ product: CatalogItem } | { error: string }>();
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (!productId) return;
    let active = true;
    api<CatalogItem>(`/inventory/products/${encodeURIComponent(productId)}`)
      .then((product) => {
        if (active) setLookup({ product });
      })
      .catch((error) => {
        if (active) {
          const missing = error instanceof ApiError && [404, 422].includes(error.status);
          setLookup({ error: missing ? 'This product is unavailable.' : message(error) });
        }
      });
    return () => {
      active = false;
    };
  }, [productId, retry]);

  if (!productId) {
    return (
      <Panel title="Stock by product">
        <CatalogPicker
          kind="products"
          includeInactive
          value={null}
          onChange={(product) => {
            if (product) navigate(product.id);
          }}
        />
      </Panel>
    );
  }
  if (lookup && 'product' in lookup) {
    return (
      <ProductStockView
        product={lookup.product}
        permissions={permissions}
        onChangeProduct={() => navigate(productStockPicker)}
      />
    );
  }
  return (
    <Panel title="Stock by product">
      {lookup ? (
        <>
          <p role="alert">{t(lookup.error)}</p>
          <button
            type="button"
            onClick={() => {
              setLookup(undefined);
              setRetry((value) => value + 1);
            }}
          >
            <Localized text={'Try again'} />
          </button>
        </>
      ) : (
        <p role="status">{t('Loading product…')}</p>
      )}
      <button type="button" onClick={() => navigate(productStockPicker)}>
        <Localized text={'Choose a product'} />
      </button>
    </Panel>
  );
}

function ProductStockView({
  product,
  permissions,
  onChangeProduct,
}: {
  product: CatalogItem;
  permissions: string[];
  onChangeProduct: () => void;
}) {
  const { t, language } = useLanguage();
  const [warehouse, setWarehouse] = useState<StockLocation | null>(null);
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState<{ key: string; rows: StockLocation[]; error: string }>();
  const productId = product.id;
  const key = `${productId}:${offset}:${retry}`;
  const refresh = () => setRetry((value) => value + 1);

  useEffect(() => {
    let active = true;
    api<StockLocation[]>(
      `/inventory/products/${productId}/stock-locations?limit=26&offset=${offset}`,
    )
      .then((rows) => {
        if (active) setResult({ key, rows, error: '' });
      })
      .catch((error) => {
        if (active) setResult({ key, rows: [], error: message(error) });
      });
    return () => {
      active = false;
    };
  }, [productId, key, offset]);

  if (warehouse) {
    return (
      <StockActivity
        warehouse={warehouse}
        product={{ id: product.id, name: catalogLabel(product) }}
        permissions={permissions}
        onBack={() => {
          setWarehouse(null);
          refresh();
        }}
      />
    );
  }

  const current = result?.key === key ? result : undefined;
  return (
    <Panel title="Stock by product">
      <p>
        {t('Product:') + ' '}
        <strong>{catalogLabel(product)}</strong>
        {product.deactivated_at && t(' (inactive)')}{' '}
        <button type="button" onClick={onChangeProduct}>
          <Localized text={'Change product'} />
        </button>
      </p>
      <button type="button" onClick={refresh}>
        <Localized text={'Refresh stock'} />
      </button>
      {!current ? (
        <p role="status">{t('Loading stock…')}</p>
      ) : current.error ? (
        <p role="alert">{t(current.error)}</p>
      ) : (
        <>
          {current.rows.length ? (
            <TableScroll label="Stock by warehouse" className="inventory-table">
              <table>
                <thead>
                  <tr>
                    <th>
                      <Localized text={'Warehouse'} />
                    </th>
                    <th>
                      <Localized text={'On hand'} />{' '}
                      {product.unit_of_measure && `(${product.unit_of_measure})`}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {current.rows.slice(0, 25).map((row) => (
                    <tr key={row.id}>
                      <td>
                        <button type="button" onClick={() => setWarehouse(row)}>
                          {catalogLabel(row)}
                          {row.deactivated_at && t(' (inactive)')}
                        </button>
                      </td>
                      <td>{displayDecimal(row.balance, 0, language)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          ) : (
            <p>{t('No stock movements for this product.')}</p>
          )}
          <Pages offset={offset} more={current.rows.length > 25} setOffset={setOffset} />
        </>
      )}
    </Panel>
  );
}

function StockView({ permissions }: { permissions: string[] }) {
  const { t, language } = useLanguage();
  const canCatalog = permissions.includes(permission('catalog'));
  const [product, setProduct] = useState<{ id: string; name: string } | null>(null);
  const [warehouse, setWarehouse] = useState<CatalogItem | null>(null),
    [rows, setRows] = useState<StockLevel[]>([]);
  const [query, setQuery] = useState(''),
    [search, setSearch] = useState(''),
    [offset, setOffset] = useState(0),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  useEffect(() => {
    if (!warehouse) return;
    let active = true;
    setBusy(true);
    setError('');
    const params = new URLSearchParams({ limit: '26', offset: String(offset) });
    if (canCatalog) {
      params.set('include_product', 'true');
      if (search) params.set('q', search);
    }
    api<StockLevel[]>(`/inventory/warehouses/${warehouse.id}/stock-levels?${params}`)
      .then((data) => {
        if (active) setRows(data);
      })
      .catch((e) => {
        if (active) setError(message(e));
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [warehouse, offset, retry, canCatalog, search]);
  if (warehouse && product)
    return (
      <StockActivity
        warehouse={warehouse}
        product={product}
        permissions={permissions}
        onBack={() => {
          setProduct(null);
          setRetry((value) => value + 1);
        }}
      />
    );
  return (
    <Panel title="Available stock">
      <CatalogPicker
        kind="warehouses"
        value={warehouse}
        onChange={(value) => {
          setWarehouse(value);
          setOffset(0);
          setQuery('');
          setSearch('');
          setRows([]);
        }}
      />
      {warehouse && (
        <>
          {canCatalog && (
            <form
              className="inline-form"
              onSubmit={(event) => {
                event.preventDefault();
                setOffset(0);
                setSearch(query.trim());
                setRetry((value) => value + 1);
              }}
            >
              <label>
                {t('Search stock by product')}
                <input
                  value={query}
                  maxLength={100}
                  onChange={(event) => setQuery(event.target.value)}
                />
              </label>
              <button type="submit" className="secondary">
                <Localized text={'Search stock'} />
              </button>
              {search && (
                <button
                  type="button"
                  className="text-button"
                  onClick={() => {
                    setQuery('');
                    setSearch('');
                    setOffset(0);
                  }}
                >
                  {t('Clear search')}
                </button>
              )}
            </form>
          )}
          <button onClick={() => setRetry((v) => v + 1)}>
            <Localized text={'Refresh stock'} />
          </button>
          {busy ? (
            <p role="status">{t('Loading stock…')}</p>
          ) : error ? (
            <p role="alert">{t(error)}</p>
          ) : (
            <>
              {!rows.length ? (
                <p>
                  {canCatalog && search
                    ? t('No matching products in this warehouse.')
                    : t('No stock movements in this warehouse.')}
                </p>
              ) : (
                <TableScroll label="Available stock" className="inventory-table">
                  <table>
                    <thead>
                      <tr>
                        <th>
                          <Localized text={'Product'} />
                        </th>
                        <th>
                          <Localized text={'Available'} />
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.slice(0, 25).map((row, index) => {
                        const name =
                          canCatalog && row.product
                            ? `${row.product.code} — ${row.product.name} (${row.product.unit_of_measure})`
                            : `Item ${offset + index + 1} (details restricted)`;
                        return (
                          <tr key={row.product_id}>
                            <td>
                              <button
                                type="button"
                                onClick={() => setProduct({ id: row.product_id, name })}
                              >
                                {name}
                              </button>
                            </td>
                            <td>{displayDecimal(row.balance, 0, language)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </TableScroll>
              )}
              <Pages offset={offset} more={rows.length > 25} setOffset={setOffset} />
            </>
          )}
        </>
      )}
    </Panel>
  );
}

function Pages({
  offset,
  more,
  setOffset,
}: {
  offset: number;
  more: boolean;
  setOffset: (value: number) => void;
}) {
  const { t } = useLanguage();
  return (
    <nav className="pagination" aria-label={t('Inventory pages')}>
      <button
        className="secondary"
        disabled={!offset}
        onClick={() => setOffset(Math.max(0, offset - 25))}
      >
        <Localized text={'Previous page'} />
      </button>
      <span>
        {t('Page') + ' '}
        {Math.floor(offset / 25) + 1}
      </span>
      <button className="secondary" disabled={!more} onClick={() => setOffset(offset + 25)}>
        <Localized text={'Next page'} />
      </button>
    </nav>
  );
}

function CatalogWorkspace({
  kind,
  permissions,
  openProductStock,
}: {
  kind: 'products' | 'warehouses';
  permissions: string[];
  openProductStock?: (id: string) => void;
}) {
  const { t } = useLanguage();
  const [creating, setCreating] = useState(false),
    [version, setVersion] = useState(0);
  const canCreate =
    permissions.includes(permission(kind === 'products' ? 'catalog' : 'warehouse', 'manage')) &&
    (kind === 'products' || permissions.includes('corebase.tenancy.read'));
  return (
    <>
      {canCreate && (
        <button
          className={creating ? 'secondary' : 'primary'}
          aria-expanded={creating}
          onClick={() => setCreating((value) => !value)}
        >
          {creating
            ? t('Close form')
            : t('New {0}', t(kind === 'products' ? 'product' : 'warehouse'))}
        </button>
      )}
      {creating && (
        <Panel title={kind === 'products' ? 'New product' : 'New warehouse'}>
          <CatalogForm
            kind={kind}
            permissions={permissions}
            onSaved={() => {
              setCreating(false);
              setVersion((v) => v + 1);
            }}
          />
        </Panel>
      )}
      <CatalogList key={version} kind={kind} openProductStock={openProductStock} />
    </>
  );
}
