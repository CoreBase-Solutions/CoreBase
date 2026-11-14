import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import '../../document-print.css';
import { useEffect, useRef, useState } from 'react';
import { api } from '../../api';
import type { DataRow } from '../../api';
import { Panel, WorkspaceHeader } from '../../components';
import type { Quote, SalesNavigate } from './types';
import { QuoteConversion, conversionPermissions } from './conversion';
import { OrderDetail } from './order-detail';
import { SalesDocumentForm } from './document-form';
import { PriceBook, pricingRead } from './price-book';
import { DocumentLines } from './document-lines';
import './sales.css';

type Props = {
  permissions: string[];
  section: string;
  recordId?: string;
  navigate: SalesNavigate;
  inventoryEnabled?: boolean;
};
const read = 'corebase.sales.quote.read',
  manage = 'corebase.sales.quote.manage';
const partyRead = 'corebase.foundation.parties.read';
const message = (e: unknown) =>
  e instanceof Error ? e.message : 'Could not complete the request.';
const status = (value: string) =>
  ({
    open: 'Open',
    converted: 'Converted',
    confirmed: 'Confirmed',
    delivered: 'Delivered',
    cancelled: 'Cancelled',
  })[value] ?? value;
const date = (value: string, language: string) =>
  new Date(value.replace(' ', 'T')).toLocaleDateString(language);

export function SalesWorkspace({
  permissions,
  section,
  recordId,
  navigate,
  inventoryEnabled,
}: Props) {
  const { t } = useLanguage();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, [section, recordId]);
  const orders = section === 'Orders';
  const canReadPrices = permissions.includes(pricingRead) && permissions.includes(partyRead);
  const prices =
    section === 'Prices' ||
    (!section &&
      canReadPrices &&
      !permissions.includes(read) &&
      !permissions.includes('corebase.sales.order.read'));
  const orderDetail = section === 'order' && !!recordId && /^[0-9a-f-]{36}$/i.test(recordId);
  const ordersTab = orders || orderDetail;
  const list = !section || ['Quotations', 'Quotes', 'Overview'].includes(section);
  const canCreate = [read, manage, partyRead].every((p) => permissions.includes(p));
  return (
    <div className="sales-workspace document-workspace">
      <WorkspaceHeader module="sales" title="Sales">
        <nav className="tabs" aria-label={t('Sales sections')}>
          {['Quotations', 'Orders', ...(canReadPrices ? ['Prices'] : [])].map((name) => (
            <a
              key={name}
              href={`/app/sales/${name}`}
              aria-current={
                name === (prices ? 'Prices' : ordersTab ? 'Orders' : 'Quotations')
                  ? 'page'
                  : undefined
              }
              className={
                name === (prices ? 'Prices' : ordersTab ? 'Orders' : 'Quotations') ? 'active' : ''
              }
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
      <div className="sales-heading">
        <h2 tabIndex={-1} ref={heading}>
          <Localized
            text={
              prices
                ? 'Prices'
                : orderDetail
                  ? 'Order'
                  : orders
                    ? 'Orders'
                    : list
                      ? 'Quotations'
                      : section === 'new'
                        ? 'New quotation'
                        : 'Quotation'
            }
          />
        </h2>
        {!prices && list && canCreate && (
          <button className="primary" onClick={() => navigate('new')}>
            <Localized text={'New quotation'} />
          </button>
        )}
        {!prices && !list && !orders && (
          <button
            className="secondary"
            onClick={() => navigate(orderDetail ? 'Orders' : 'Quotations')}
          >
            {orderDetail ? t('Back to orders') : t('Back to quotations')}
          </button>
        )}
      </div>
      {prices ? (
        canReadPrices ? (
          <PriceBook permissions={permissions} />
        ) : (
          <p>{t('Your role does not include customer price access.')}</p>
        )
      ) : orderDetail ? (
        permissions.includes('corebase.sales.order.read') ? (
          <OrderDetail
            key={recordId}
            id={recordId!}
            permissions={permissions}
            navigate={navigate}
            inventoryEnabled={inventoryEnabled}
          />
        ) : (
          <p>{t('Your role does not include access to orders.')}</p>
        )
      ) : section === 'new' ? (
        canCreate ? (
          <SalesDocumentForm
            permissions={permissions}
            inventoryEnabled={inventoryEnabled}
            onSaved={(id) => navigate(id)}
            onCancel={() => navigate('Quotations')}
          />
        ) : (
          <p>
            {t(
              'Your role does not include the permissions needed to create quotations and look up customers.',
            )}
          </p>
        )
      ) : orders ? (
        <DocumentList key="orders" orders permissions={permissions} navigate={navigate} />
      ) : list ? (
        <DocumentList key="quotes" permissions={permissions} navigate={navigate} />
      ) : permissions.includes(read) && /^[0-9a-f-]{36}$/i.test(section) ? (
        <QuoteDetail
          key={section}
          id={section}
          permissions={permissions}
          navigate={navigate}
          inventoryEnabled={inventoryEnabled}
        />
      ) : (
        <p>{t('This quotation is unavailable, or your role does not include access.')}</p>
      )}
    </div>
  );
}

function DocumentList({
  orders = false,
  permissions,
  navigate,
}: Omit<Props, 'section'> & { orders?: boolean }) {
  const { t, language } = useLanguage();
  const [rows, setRows] = useState<Quote[]>([]),
    [names, setNames] = useState<Record<string, string>>({});
  const [offset, setOffset] = useState(0),
    [busy, setBusy] = useState(true),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  const [query, setQuery] = useState(''),
    [search, setSearch] = useState(''),
    [filter, setFilter] = useState('');
  const permitted = permissions.includes(orders ? 'corebase.sales.order.read' : read);
  const mayReadParty = permissions.includes(partyRead);
  useEffect(() => {
    if (!permitted) return;
    let active = true;
    setBusy(true);
    setError('');
    setRows([]);
    setNames({});
    api<Quote[]>(
      `/sales/${orders ? 'orders' : 'quotes'}?limit=26&offset=${offset}&q=${encodeURIComponent(search)}${filter ? `&status=${filter}` : ''}`,
    )
      .then(async (data) => {
        if (!active) return;
        setRows(data);
        if (mayReadParty) {
          const ids = [
            ...new Set(
              data
                .slice(0, 25)
                .map((row) =>
                  orders ? String((row as unknown as DataRow).customer_party_id) : row.party_id,
                ),
            ),
          ];
          const found = await Promise.all(
            ids.map(async (id) => {
              try {
                const party = await api<DataRow>(`/foundation/parties/${id}`);
                return [id, String(party.name)] as const;
              } catch {
                return [id, 'Customer unavailable'] as const;
              }
            }),
          );
          if (active) setNames(Object.fromEntries(found));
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
  }, [orders, offset, permitted, mayReadParty, retry, search, filter]);
  if (!permitted)
    return (
      <p>
        {t('Your role does not include access to') + ' '}
        {orders ? t('orders') : t('quotations')}.
      </p>
    );
  return (
    <Panel title={orders ? 'Sales orders' : 'Your quotations'}>
      <form
        className="sales-filters"
        onSubmit={(event) => {
          event.preventDefault();
          setSearch(query.trim());
          setOffset(0);
          setRetry((value) => value + 1);
        }}
      >
        <label>
          <Localized text={'Search reference or item'} />
          <input value={query} maxLength={200} onChange={(event) => setQuery(event.target.value)} />
        </label>
        <label>
          <Localized text={'Status'} />
          <select
            value={filter}
            onChange={(event) => {
              setFilter(event.target.value);
              setOffset(0);
            }}
          >
            <option value="">
              <Localized text={'All statuses'} />
            </option>
            {(orders ? ['open', 'confirmed', 'delivered', 'cancelled'] : ['open', 'converted']).map(
              (value) => (
                <option key={value} value={value}>
                  <Localized text={orders && value === 'open' ? 'Draft' : status(value)} />
                </option>
              ),
            )}
          </select>
        </label>
        <button type="submit" className="secondary">
          <Localized text={'Search'} />
        </button>
        {(search || filter) && (
          <button
            type="button"
            className="text-button"
            onClick={() => {
              setQuery('');
              setSearch('');
              setFilter('');
              setOffset(0);
            }}
          >
            <Localized text={'Clear filters'} />
          </button>
        )}
      </form>
      {busy ? (
        <p role="status">{t('Loading…')}</p>
      ) : error ? (
        <p role="alert">
          {t(error)}{' '}
          <button onClick={() => setRetry((x) => x + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : !rows.length ? (
        <p>
          {search || filter
            ? t('No matching documents. Try another search or clear the filters.')
            : offset
              ? t('No more records.')
              : orders
                ? t('No orders yet.')
                : t(
                    'No quotations yet. Create a quotation to record a customer’s items and prices.',
                  )}
        </p>
      ) : (
        <TableScroll label="Sales documents" className="sales-table-scroll">
          <table className="sales-documents">
            <thead>
              <tr>
                <th>{orders ? t('Order') : t('Quotation')}</th>
                <th>
                  <Localized text={'Customer'} />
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
              {rows.slice(0, 25).map((row) => {
                const id = orders
                  ? String((row as unknown as DataRow).customer_party_id)
                  : row.party_id;
                return (
                  <tr key={row.id}>
                    <td>
                      {orders ? (
                        <a
                          href={`/app/sales/order/${row.id}`}
                          onClick={(event) => {
                            event.preventDefault();
                            navigate('order', row.id);
                          }}
                        >
                          {String(
                            (row as unknown as DataRow).order_number ??
                              `Order ${row.id.slice(0, 8)}`,
                          )}
                        </a>
                      ) : (
                        <a
                          href={`/app/sales/${row.id}`}
                          onClick={(e) => {
                            e.preventDefault();
                            navigate(row.id);
                          }}
                        >
                          {t('Quotation') + ' '}
                          {row.id.slice(0, 8)}
                        </a>
                      )}
                    </td>
                    <td>
                      {mayReadParty
                        ? (names[id] ?? 'Loading customer…')
                        : t('Customer details restricted')}
                    </td>
                    <td>
                      <Localized
                        text={orders && row.status === 'open' ? 'Draft' : status(row.status)}
                      />
                    </td>
                    <td>{row.currency}</td>
                    <td>{date(row.created_at, language)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </TableScroll>
      )}
      <nav className="pagination" aria-label={t('Sales document pages')}>
        <button
          className="secondary"
          disabled={busy || offset === 0}
          onClick={() => setOffset((x) => Math.max(0, x - 25))}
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
          onClick={() => setOffset((x) => x + 25)}
        >
          {t('Next')}
        </button>
      </nav>
    </Panel>
  );
}

function QuoteDetail({
  id,
  permissions,
  navigate,
  inventoryEnabled,
}: {
  id: string;
  permissions: string[];
  navigate: SalesNavigate;
  inventoryEnabled?: boolean;
}) {
  const { t, language } = useLanguage();
  const [quote, setQuote] = useState<Quote | null>(null),
    [name, setName] = useState('Customer details restricted');
  const [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  const [customer, setCustomer] = useState<DataRow | null>();
  const [mode, setMode] = useState<'detail' | 'edit' | 'copy' | 'convert'>('detail');
  const mayReadParty = permissions.includes(partyRead);
  useEffect(() => {
    let active = true;
    setQuote(null);
    setCustomer(undefined);
    setName(mayReadParty ? 'Loading customer…' : 'Customer details restricted');
    setError('');
    api<Quote>(`/sales/quotes/${id}`)
      .then(async (row) => {
        if (!active) return;
        setQuote(row);
        if (mayReadParty) {
          setName('Loading customer…');
          try {
            const party = await api<DataRow>(`/foundation/parties/${row.party_id}`);
            if (active) {
              setName(String(party.name));
              setCustomer(party);
            }
          } catch {
            if (active) {
              setName('Customer unavailable');
              setCustomer(null);
            }
          }
        }
      })
      .catch((e) => {
        if (active) setError(message(e));
      });
    return () => {
      active = false;
    };
  }, [id, mayReadParty, retry]);
  if (error)
    return (
      <p role="alert">
        {t(error)}{' '}
        <button onClick={() => setRetry((x) => x + 1)}>
          <Localized text={'Try again'} />
        </button>
      </p>
    );
  if (!quote) return <p role="status">{t('Loading quotation…')}</p>;
  const canWrite = mayReadParty && permissions.includes(manage);
  const canEdit = quote.status === 'open' && canWrite;
  const canConvert =
    quote.status === 'open' &&
    conversionPermissions.every((permission) => permissions.includes(permission));
  const reload = () => {
    setMode('detail');
    setRetry((value) => value + 1);
  };
  if (mode === 'convert' && customer && canConvert)
    return (
      <QuoteConversion
        quote={quote}
        customerName={name}
        permissions={permissions}
        onCreated={(id) => navigate('order', id)}
        onCancel={reload}
      />
    );
  if (mode === 'edit' && customer && canEdit)
    return (
      <SalesDocumentForm
        key={quote.version}
        initial={quote}
        initialCustomer={customer}
        permissions={permissions}
        inventoryEnabled={inventoryEnabled}
        onSaved={reload}
        onCancel={reload}
      />
    );
  if (mode === 'copy' && canWrite)
    return (
      <SalesDocumentForm
        copyFrom={quote}
        initialCustomer={customer?.deactivated === false ? customer : undefined}
        permissions={permissions}
        inventoryEnabled={inventoryEnabled}
        onSaved={(savedId) => navigate(savedId)}
        onCancel={(checkQuotations) => {
          if (checkQuotations) navigate('Quotations');
          else setMode('detail');
        }}
      />
    );
  return (
    <Panel title="Sales quotation" className="sales-print-document printable-document">
      <p className="document-print-only">{t('CoreBase · Sales quotation')}</p>
      <p className="document-print-only">
        {t('Reference:') + ' '}
        {quote.id}
      </p>
      <p className="sales-reference document-screen-only">
        {t('Reference:') + ' '}
        {quote.id.slice(0, 8)}
      </p>
      <div className="sales-detail-meta">
        <strong>{name}</strong>
        <span className="sales-status">
          <Localized text={status(quote.status)} />
        </span>
        <span>{date(quote.created_at, language)}</span>
      </div>
      <div className="sales-actions document-no-print">
        <button type="button" className="secondary" onClick={() => window.print()}>
          <Localized text={'Print quotation'} />
        </button>
        {canEdit && customer && (
          <button className="secondary" onClick={() => setMode('edit')}>
            <Localized text={'Edit quotation'} />
          </button>
        )}
        {canWrite && customer !== undefined && (
          <button className="secondary" onClick={() => setMode('copy')}>
            <Localized text={'Duplicate quotation'} />
          </button>
        )}
        {canConvert && customer && (
          <button
            className="primary"
            disabled={!quote.lines.length}
            onClick={() => setMode('convert')}
          >
            <Localized text={'Create draft order'} />
          </button>
        )}
        {quote.status === 'converted' &&
          quote.converted_order_id &&
          permissions.includes('corebase.sales.order.read') && (
            <a
              href={`/app/sales/order/${quote.converted_order_id}`}
              onClick={(event) => {
                event.preventDefault();
                navigate('order', quote.converted_order_id!);
              }}
            >
              {t('View order')}
            </a>
          )}
      </div>
      {canConvert && !quote.lines.length && (
        <p>{t('Add at least one item before creating an order.')}</p>
      )}
      <DocumentLines lines={quote.lines} currency={quote.currency} />
      <p className="muted document-no-print">{t('This quotation is saved.')}</p>
    </Panel>
  );
}
