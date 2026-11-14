import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import '../../document-print.css';
import { useEffect, useRef, useState } from 'react';
import { api } from '../../api';
import type { DataRow } from '../../api';
import { Panel, WorkspaceHeader } from '../../components';
import { DraftOrderActions } from '../../draft-order-actions';
import { decimal, displayDecimal, lineTotal, total } from '../../money';
import { OrderForm } from './order-form';
import { RecordReceipt } from './receipt';
import { Requests, rfqRead } from './requests';
import { findActiveSupplier, SupplierPicker } from './supplier-picker';
import { OrderStock } from '../../order-stock';
import { creationPermissions, supplierName } from './types';
import type { PurchaseOrder, Supplier } from './types';
import './purchase.css';

type Props = {
  permissions: string[];
  section: string;
  navigate: (section: string, id?: string) => void;
  recordId?: string;
  inventoryEnabled?: boolean;
};
const read = 'corebase.purchase.order.read',
  vendorRead = 'corebase.purchase.vendor.read';
const status = (value: string) =>
  value === 'open' ? 'Draft' : value.charAt(0).toUpperCase() + value.slice(1);
const receiptStatus = (order: PurchaseOrder) =>
  order.received_at ? 'Received' : 'Awaiting receipt';
const message = (e: unknown) =>
  e instanceof Error ? e.message : 'Could not load purchase orders.';

export function PurchaseWorkspace({
  permissions,
  section,
  recordId,
  navigate,
  inventoryEnabled,
}: Props) {
  const { t } = useLanguage();
  const orderFilters = useOrderFilters();
  const requests =
    section === 'RFQs' ||
    (!section && !permissions.includes(read) && permissions.includes(rfqRead));
  const heading = useRef<HTMLHeadingElement>(null),
    list = !section || ['Orders', 'Overview', 'Purchase Orders'].includes(section);
  useEffect(() => {
    heading.current?.focus();
  }, [section, recordId]);
  const canCreate = creationPermissions.every((permission) => permissions.includes(permission));
  return (
    <div className="purchase-workspace document-workspace">
      <WorkspaceHeader module="purchase" title="Purchase">
        {permissions.includes(rfqRead) && (
          <nav className="tabs" aria-label={t('Purchase sections')}>
            {permissions.includes(read) && (
              <a
                href="/app/purchase/Orders"
                aria-current={!requests ? 'page' : undefined}
                onClick={(event) => {
                  event.preventDefault();
                  navigate('Orders');
                }}
              >
                <Localized text={'Orders'} />
              </a>
            )}
            <a
              href="/app/purchase/RFQs"
              aria-current={requests ? 'page' : undefined}
              onClick={(event) => {
                event.preventDefault();
                navigate('RFQs');
              }}
            >
              <Localized text={'Requests for quotation'} />
            </a>
          </nav>
        )}
      </WorkspaceHeader>
      <div className="purchase-heading">
        <h2 ref={heading} tabIndex={-1}>
          <Localized
            text={
              requests
                ? 'Requests for quotation'
                : list
                  ? 'Orders'
                  : section === 'new'
                    ? 'New purchase order'
                    : 'Purchase order'
            }
          />
        </h2>
        {!requests &&
          (list && canCreate ? (
            <button className="primary" onClick={() => navigate('new')}>
              <Localized text={'New purchase order'} />
            </button>
          ) : (
            !list && (
              <button className="secondary" onClick={() => navigate('Orders')}>
                <Localized text={'Back to orders'} />
              </button>
            )
          ))}
      </div>
      {requests ? (
        <Requests
          key={recordId ?? 'list'}
          permissions={permissions}
          recordId={recordId}
          navigate={navigate}
          inventoryEnabled={inventoryEnabled}
        />
      ) : !permissions.includes(read) ? (
        <p>{t('Your role does not include access to purchase orders.')}</p>
      ) : list ? (
        <OrderList permissions={permissions} navigate={navigate} filters={orderFilters} />
      ) : section === 'new' ? (
        canCreate ? (
          <OrderForm
            permissions={permissions}
            inventoryEnabled={inventoryEnabled}
            onSaved={navigate}
            onCancel={() => navigate('Orders')}
          />
        ) : (
          <p>
            {t(
              'Your role does not include the permissions needed to create orders and look up suppliers and companies.',
            )}
          </p>
        )
      ) : /^[0-9a-f-]{36}$/i.test(section) ? (
        <OrderDetail
          key={section}
          id={section}
          navigate={navigate}
          permissions={permissions}
          inventoryEnabled={inventoryEnabled}
        />
      ) : (
        <p>{t('This purchase order is unavailable.')}</p>
      )}
    </div>
  );
}

function useOrderFilters() {
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState('');
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('');
  const [supplier, setSupplier] = useState<Supplier | null>(null);
  const [supplierPickerOpen, setSupplierPickerOpen] = useState(false);
  return {
    offset,
    setOffset,
    query,
    setQuery,
    search,
    setSearch,
    filter,
    setFilter,
    supplier,
    setSupplier,
    supplierPickerOpen,
    setSupplierPickerOpen,
  };
}

function OrderList({
  permissions,
  navigate,
  filters,
}: Pick<Props, 'permissions' | 'navigate'> & {
  filters: ReturnType<typeof useOrderFilters>;
}) {
  const { t, language } = useLanguage();
  const {
    offset,
    setOffset,
    query,
    setQuery,
    search,
    setSearch,
    filter,
    setFilter,
    supplier,
    setSupplier,
    supplierPickerOpen,
    setSupplierPickerOpen,
  } = filters;
  const [rows, setRows] = useState<PurchaseOrder[]>([]),
    [names, setNames] = useState<Record<string, string>>({}),
    [busy, setBusy] = useState(true),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  const mayReadVendor = permissions.includes(vendorRead);
  const supplierPartyId = mayReadVendor ? supplier?.party_id : undefined;
  useEffect(() => {
    let active = true;
    setBusy(true);
    setError('');
    setRows([]);
    setNames({});
    const params = new URLSearchParams({ limit: '26', offset: String(offset), q: search });
    if (filter)
      params.set(
        filter === 'awaiting' || filter === 'received' ? 'receipt_status' : 'status',
        filter,
      );
    if (supplierPartyId) params.set('vendor_party_id', supplierPartyId);
    api<PurchaseOrder[]>(`/purchase/orders?${params}`)
      .then(async (data) => {
        if (!active) return;
        setRows(data);
        if (mayReadVendor) {
          const ids = [...new Set(data.slice(0, 25).map((row) => row.vendor_party_id))];
          const entries = await Promise.all(
            ids.map(async (id) => {
              try {
                const found = await api<Supplier[]>(`/purchase/vendors?party_id=${id}&limit=1`);
                return [id, found[0] ? supplierName(found[0]) : 'Supplier unavailable'];
              } catch {
                return [id, 'Supplier unavailable'];
              }
            }),
          );
          if (active) setNames(Object.fromEntries(entries));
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
  }, [offset, search, filter, mayReadVendor, supplierPartyId, retry]);
  return (
    <Panel title="Purchase orders">
      <form
        className="purchase-filters"
        onSubmit={(event) => {
          event.preventDefault();
          setSearch(query.trim());
          setOffset(0);
          setRetry((v) => v + 1);
        }}
      >
        <label>
          <Localized text={'Search reference or item'} />
          <input value={query} maxLength={200} onChange={(event) => setQuery(event.target.value)} />
        </label>
        <label>
          <Localized text={'Status'} />
          <select
            aria-label={t('Status')}
            value={filter}
            onChange={(event) => {
              setFilter(event.target.value);
              setOffset(0);
            }}
          >
            <option value="">
              <Localized text={'All statuses'} />
            </option>
            {['open', 'confirmed', 'cancelled'].map((value) => (
              <option value={value} key={value}>
                <Localized text={status(value)} />
              </option>
            ))}
            <option value="awaiting">{t('Awaiting receipt')}</option>
            <option value="received">
              <Localized text={'Received'} />
            </option>
          </select>
        </label>
        <button type="submit" className="secondary">
          <Localized text={'Search'} />
        </button>
        {(search || filter || supplierPartyId) && (
          <button
            type="button"
            className="text-button"
            onClick={() => {
              setQuery('');
              setSearch('');
              setFilter('');
              setSupplier(null);
              setSupplierPickerOpen(false);
              setOffset(0);
            }}
          >
            <Localized text={'Clear filters'} />
          </button>
        )}
      </form>
      {mayReadVendor && !supplier && (
        <button
          type="button"
          className="secondary"
          aria-expanded={supplierPickerOpen}
          onClick={() => setSupplierPickerOpen((open) => !open)}
        >
          <Localized text={'Filter by supplier'} />
        </button>
      )}
      {mayReadVendor && (supplierPickerOpen || supplier) && (
        <SupplierPicker
          value={supplier}
          includeInactive
          canCreate={false}
          onChange={(value) => {
            setSupplier(value);
            setOffset(0);
          }}
        />
      )}
      {busy ? (
        <p role="status">{t('Loading orders…')}</p>
      ) : error ? (
        <p role="alert">
          {t(error)}{' '}
          <button onClick={() => setRetry((v) => v + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : !rows.length ? (
        <p>
          {search || filter || supplierPartyId
            ? t('No matching orders. Try another search or clear the filters.')
            : offset
              ? t('No more orders.')
              : t('No purchase orders yet.')}
        </p>
      ) : (
        <TableScroll label="Purchase orders" className="purchase-table-scroll">
          <table>
            <thead>
              <tr>
                <th>{t('Order')}</th>
                <th>
                  <Localized text={'Supplier'} />
                </th>
                <th>
                  <Localized text={'Status'} />
                </th>
                <th>
                  <Localized text={'Currency'} />
                </th>
                <th>{t('Created')}</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, 25).map((row) => (
                <tr key={row.id}>
                  <td>
                    <a
                      href={`/app/purchase/${row.id}`}
                      onClick={(event) => {
                        event.preventDefault();
                        navigate(row.id);
                      }}
                    >
                      {row.po_number ?? `Order ${row.id.slice(0, 8)}`}
                    </a>
                  </td>
                  <td>
                    {mayReadVendor
                      ? (names[row.vendor_party_id] ?? 'Loading supplier…')
                      : t('Supplier details restricted')}
                  </td>
                  <td>{t(row.status === 'confirmed' ? receiptStatus(row) : status(row.status))}</td>
                  <td>{row.currency}</td>
                  <td>{new Date(row.created_at.replace(' ', 'T')).toLocaleDateString(language)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      )}
      <nav className="pagination" aria-label={t('Purchase order pages')}>
        <button
          className="secondary"
          disabled={busy || offset === 0}
          onClick={() => setOffset((v) => Math.max(0, v - 25))}
        >
          {t('Previous')}
        </button>
        <span>
          {t('Page') + ' '}
          {Math.floor(offset / 25) + 1}
        </span>
        <button
          className="secondary"
          disabled={busy || !!error || rows.length <= 25}
          onClick={() => setOffset((v) => v + 25)}
        >
          {t('Next')}
        </button>
      </nav>
    </Panel>
  );
}

function OrderDetail({
  id,
  navigate,
  permissions,
  inventoryEnabled,
}: Pick<Props, 'permissions' | 'inventoryEnabled' | 'navigate'> & { id: string }) {
  const { t, language } = useLanguage();
  const [order, setOrder] = useState<PurchaseOrder | null>(null),
    [supplier, setSupplier] = useState('Supplier details restricted'),
    [company, setCompany] = useState('Company details restricted'),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0),
    [editing, setEditing] = useState(false);
  const [loadingCopy, setLoadingCopy] = useState(false);
  const [copy, setCopy] = useState<
    Pick<PurchaseOrder, 'currency' | 'lines'> & {
      supplier: Supplier | null;
      company: DataRow | null;
    }
  >();
  const canCopy = creationPermissions.every((permission) => permissions.includes(permission));
  const mayReadVendor = permissions.includes(vendorRead),
    mayReadCompany = permissions.includes('corebase.tenancy.read');
  useEffect(() => {
    let active = true;
    setOrder(null);
    setError('');
    setSupplier(mayReadVendor ? 'Loading supplier…' : 'Supplier details restricted');
    setCompany(mayReadCompany ? 'Loading company…' : 'Company details restricted');
    api<PurchaseOrder>(`/purchase/orders/${id}`)
      .then(async (row) => {
        if (!active) return;
        setOrder(row);
        await Promise.all([
          mayReadVendor
            ? api<Supplier[]>(`/purchase/vendors?party_id=${row.vendor_party_id}&limit=1`)
                .then((data) => {
                  if (active) setSupplier(data[0] ? supplierName(data[0]) : 'Supplier unavailable');
                })
                .catch(() => {
                  if (active) setSupplier('Supplier unavailable');
                })
            : Promise.resolve(),
          mayReadCompany
            ? api<DataRow[]>(`/companies?company_id=${row.company_id}&limit=1`)
                .then((data) => {
                  if (active) setCompany(String(data[0]?.name ?? 'Company unavailable'));
                })
                .catch(() => {
                  if (active) setCompany('Company unavailable');
                })
            : Promise.resolve(),
        ]);
      })
      .catch((e) => {
        if (active) setError(message(e));
      });
    return () => {
      active = false;
    };
  }, [id, mayReadVendor, mayReadCompany, retry]);
  if (error)
    return (
      <p role="alert">
        {t(error)}{' '}
        <button onClick={() => setRetry((v) => v + 1)}>
          <Localized text={'Try again'} />
        </button>
      </p>
    );
  if (!order) return <p role="status">{t('Loading order…')}</p>;
  async function prepareCopy(source: PurchaseOrder) {
    setLoadingCopy(true);
    try {
      const [supplier, companies] = await Promise.all([
        findActiveSupplier(source.vendor_party_id).catch(() => null),
        api<DataRow[]>(`/companies?company_id=${source.company_id}&limit=1`).catch(() => []),
      ]);
      setCopy({
        currency: source.currency,
        lines: source.lines,
        supplier,
        company: companies[0] ?? null,
      });
    } finally {
      setLoadingCopy(false);
    }
  }
  if (copy && canCopy)
    return (
      <OrderForm
        copyFrom={copy}
        permissions={permissions}
        inventoryEnabled={inventoryEnabled}
        onSaved={navigate}
        onCancel={(checkOrders) => {
          if (checkOrders) navigate('Orders');
          else setCopy(undefined);
        }}
      />
    );
  if (editing) {
    const reload = () => {
      setEditing(false);
      setRetry((value) => value + 1);
    };
    return (
      <OrderForm
        draft={order}
        permissions={permissions}
        inventoryEnabled={inventoryEnabled}
        onSaved={reload}
        onCancel={reload}
      />
    );
  }
  return (
    <Panel
      className="printable-document"
      title={
        order.po_number ?? (order.status === 'open' ? 'Draft purchase order' : 'Purchase order')
      }
    >
      <p className="document-print-only">{t('CoreBase · Purchase order')}</p>
      <p className="document-print-only">
        {t('Reference:') + ' '}
        {order.id}
      </p>
      <div className="document-actions document-no-print">
        <button type="button" className="secondary" onClick={() => window.print()}>
          {t('Print order')}
        </button>
        {canCopy && (
          <button
            type="button"
            className="secondary"
            disabled={loadingCopy}
            onClick={() => void prepareCopy(order)}
          >
            {loadingCopy ? t('Loading copy…') : t('Duplicate purchase order')}
          </button>
        )}
        {order.rfq_id && permissions.includes(rfqRead) && (
          <a href={`/app/purchase/RFQs/${order.rfq_id}`}>{t('Open source request')}</a>
        )}
      </div>
      <div className="purchase-meta">
        <strong>{supplier}</strong>
        <span>
          {t('Company:') + ' '}
          {company}
        </span>
        <span className="purchase-status">{t(status(order.status))}</span>
      </div>
      <p className="document-screen-only">
        {t('Reference:') + ' '}
        {order.id.slice(0, 8)}
      </p>
      {(
        [
          ['Confirmed', order.confirmed_at],
          ['Cancelled', order.cancelled_at],
        ] as const
      ).map(
        ([label, value]) =>
          value && (
            <p key={label}>
              {t(label)}:{' '}
              <time dateTime={new Date(value.replace(' ', 'T')).toISOString()}>
                {new Date(value.replace(' ', 'T')).toLocaleString(language)}
              </time>
            </p>
          ),
      )}
      <p>
        {t('Created:')}{' '}
        <time dateTime={new Date(order.created_at.replace(' ', 'T')).toISOString()}>
          {new Date(order.created_at.replace(' ', 'T')).toLocaleString(language)}
        </time>
      </p>
      {order.status === 'confirmed' && (
        <section className="document-no-print" aria-label={t('Receipt history')}>
          <h3>{t('Receipt')}</h3>
          <p>
            <strong>{t(receiptStatus(order))}</strong>
          </p>
          {order.received_at && (
            <p>
              {t('Recorded')}{' '}
              <time dateTime={new Date(order.received_at.replace(' ', 'T')).toISOString()}>
                {new Date(order.received_at.replace(' ', 'T')).toLocaleString(language)}
              </time>
            </p>
          )}
          {order.receipt_note && <p>{order.receipt_note}</p>}
          {!order.received_at && permissions.includes('corebase.purchase.order.manage') && (
            <RecordReceipt orderId={order.id} onReload={() => setRetry((v) => v + 1)} />
          )}
          {order.received_at &&
            inventoryEnabled &&
            permissions.includes('corebase.inventory.receipt.read') && (
              <OrderStock
                kind="receipt"
                orderId={order.id}
                companyId={order.company_id}
                canPost={['receipt.manage', 'catalog.read', 'warehouse.read'].every((grant) =>
                  permissions.includes(`corebase.inventory.${grant}`),
                )}
              />
            )}
        </section>
      )}
      <TableScroll label="Item details" className="purchase-table-scroll document-table-scroll">
        <table>
          <thead>
            <tr>
              <th>{t('Item')}</th>
              <th>
                <Localized text={'Unit'} />
              </th>
              <th>
                <Localized text={'Quantity'} />
              </th>
              <th>
                <Localized text={'Unit price'} />
              </th>
              <th>{t('Line total')}</th>
            </tr>
          </thead>
          <tbody>
            {order.lines.map((line, index) => (
              <tr key={index}>
                <td>{line.product_code}</td>
                <td>{line.unit_of_measure}</td>
                <td>{displayDecimal(line.quantity, 0, language)}</td>
                <td>{displayDecimal(line.unit_price, 2, language)}</td>
                <td>{displayDecimal(decimal(lineTotal(line)), 2, language)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableScroll>
      <p className="purchase-total">
        {t('Total:')}{' '}
        <strong>
          {displayDecimal(total(order.lines), 2, language)} {order.currency}
        </strong>
      </p>
      {order.status === 'open' && permissions.includes('corebase.purchase.order.manage') && (
        <DraftOrderActions
          endpoint={`/purchase/orders/${order.id}`}
          numberingLabel="Purchase order"
          cancellationNote="Any source request for quotation will remain awarded."
          permissions={permissions}
          expectedVersion={order.draft_version}
          onEdit={loadingCopy ? undefined : () => setEditing(true)}
          onReload={() => setRetry((v) => v + 1)}
        />
      )}
    </Panel>
  );
}
