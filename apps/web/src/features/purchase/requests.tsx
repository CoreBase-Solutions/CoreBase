import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError } from '../../api';
import type { DataRow } from '../../api';
import { CompanyPicker } from '../../company-picker';
import { Panel } from '../../components';
import { displayDecimal, scaled } from '../../money';
import { OrderForm } from './order-form';
import { findActiveSupplier } from './supplier-picker';
import { supplierName } from './types';
import type { Supplier } from './types';

export const rfqRead = 'corebase.purchase.rfq.read';
const rfqManage = 'corebase.purchase.rfq.manage';
const vendorRead = 'corebase.purchase.vendor.read';
const orderRead = 'corebase.purchase.order.read';
const message = (error: unknown) =>
  error instanceof Error ? error.message : 'Could not complete this request.';
const statusLabel: Record<string, string> = {
  draft: 'Draft',
  sent: 'Sent',
  awarded: 'Awarded',
  cancelled: 'Cancelled',
};
type Request = {
  id: string;
  vendor_party_id: string;
  currency: string;
  status: string;
  awarded_order_id: string | null;
  lines: {
    product_code: string;
    unit_of_measure: string;
    quantity: string;
    target_price: string | null;
  }[];
};

async function vendorName(id: string) {
  const [vendor] = await api<Supplier[]>(`/purchase/vendors?party_id=${id}&limit=1`);
  return vendor ? supplierName(vendor) : 'Supplier unavailable';
}

export function Requests({
  permissions,
  recordId,
  navigate,
  inventoryEnabled,
}: {
  permissions: string[];
  recordId?: string;
  navigate: (section: string, id?: string) => void;
  inventoryEnabled?: boolean;
}) {
  const { t } = useLanguage();
  if (!permissions.includes(rfqRead))
    return <p>{t('Your role does not include access to requests for quotation.')}</p>;
  const canCreate = permissions.includes(rfqManage) && permissions.includes(vendorRead);
  const open = (id?: string) => navigate('RFQs', id);
  if (!recordId)
    return (
      <RequestList
        canCreate={canCreate}
        canReadVendor={permissions.includes(vendorRead)}
        open={open}
      />
    );
  return (
    <>
      <button type="button" className="secondary" onClick={() => open()}>
        {t('Back to requests')}
      </button>
      {recordId === 'new' ? (
        canCreate ? (
          <OrderForm
            request
            permissions={permissions}
            inventoryEnabled={inventoryEnabled}
            onSaved={open}
            onCancel={() => open()}
          />
        ) : (
          <p>{t('Your role does not include request management and supplier lookup access.')}</p>
        )
      ) : /^[0-9a-f-]{36}$/i.test(recordId) ? (
        <RequestDetail
          id={recordId}
          permissions={permissions}
          inventoryEnabled={inventoryEnabled}
          openRequest={open}
          openOrder={navigate}
        />
      ) : (
        <p>{t('This request is unavailable.')}</p>
      )}
    </>
  );
}

function RequestList({
  canCreate,
  canReadVendor,
  open,
}: {
  canCreate: boolean;
  canReadVendor: boolean;
  open: (id?: string) => void;
}) {
  const { t } = useLanguage();
  const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState('');
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [page, setPage] = useState<{
    query: string;
    attempt: number;
    rows: Request[];
    names: Record<string, string>;
    error: string;
  }>();
  const params = new URLSearchParams({ limit: '26', offset: String(offset) });
  if (search) params.set('q', search);
  if (status) params.set('status', status);
  const requestQuery = params.toString();
  useEffect(() => {
    let active = true;
    api<Request[]>(`/purchase/rfqs?${requestQuery}`)
      .then(async (rows) => {
        const ids = canReadVendor
          ? [...new Set(rows.slice(0, 25).map((row) => row.vendor_party_id))]
          : [];
        const names = Object.fromEntries(
          await Promise.all(
            ids.map(async (id) => [id, await vendorName(id).catch(() => 'Supplier unavailable')]),
          ),
        );
        if (active) setPage({ query: requestQuery, attempt, rows, names, error: '' });
      })
      .catch((error) => {
        if (active)
          setPage({ query: requestQuery, attempt, rows: [], names: {}, error: message(error) });
      });
    return () => {
      active = false;
    };
  }, [requestQuery, attempt, canReadVendor]);
  const current = page?.query === requestQuery && page.attempt === attempt ? page : undefined;
  return (
    <Panel title="Supplier requests">
      {canCreate && (
        <button type="button" className="primary" onClick={() => open('new')}>
          {t('New request')}
        </button>
      )}
      <form
        className="purchase-filters"
        onSubmit={(event) => {
          event.preventDefault();
          setSearch(query.trim());
          setOffset(0);
          setAttempt((value) => value + 1);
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
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setOffset(0);
            }}
          >
            <option value="">
              <Localized text={'All statuses'} />
            </option>
            {Object.entries(statusLabel).map(([value, label]) => (
              <option key={value} value={value}>
                {t(label)}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" className="secondary">
          <Localized text={'Search'} />
        </button>
        {(search || status) && (
          <button
            type="button"
            className="text-button"
            onClick={() => {
              setQuery('');
              setSearch('');
              setStatus('');
              setOffset(0);
            }}
          >
            <Localized text={'Clear filters'} />
          </button>
        )}
      </form>
      {!current ? (
        <p role="status">{t('Loading requests…')}</p>
      ) : current.error ? (
        <p role="alert">
          {t(current.error)}{' '}
          <button type="button" onClick={() => setAttempt((value) => value + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : (
        <>
          {current.rows.length ? (
            <TableScroll label="Supplier requests" className="purchase-table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{t('Request')}</th>
                    <th>
                      <Localized text={'Supplier'} />
                    </th>
                    <th>
                      <Localized text={'Status'} />
                    </th>
                    <th>
                      <Localized text={'Currency'} />
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {current.rows.slice(0, 25).map((row) => (
                    <tr key={row.id}>
                      <td>
                        <a
                          href={`/app/purchase/RFQs/${row.id}`}
                          onClick={(event) => {
                            event.preventDefault();
                            open(row.id);
                          }}
                        >
                          {t('RFQ') + ' '}
                          {row.id.slice(0, 8)}
                        </a>
                      </td>
                      <td>
                        {canReadVendor
                          ? current.names[row.vendor_party_id]
                          : t('Supplier details restricted')}
                      </td>
                      <td>{t(statusLabel[row.status])}</td>
                      <td>{row.currency}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          ) : (
            <p>
              {search || status
                ? t('No requests match these filters.')
                : t('No requests on this page.')}
            </p>
          )}
          {(offset > 0 || current.rows.length > 25) && (
            <nav className="pagination" aria-label={t('Supplier request pages')}>
              <button
                className="secondary"
                type="button"
                disabled={!offset}
                onClick={() => setOffset(offset - 25)}
              >
                {t('Previous')}
              </button>
              <span>
                {t('Page') + ' '}
                {Math.floor(offset / 25) + 1}
              </span>
              <button
                className="secondary"
                type="button"
                disabled={current.rows.length <= 25}
                onClick={() => setOffset(offset + 25)}
              >
                {t('Next')}
              </button>
            </nav>
          )}
        </>
      )}
    </Panel>
  );
}

function RequestDetail({
  id,
  permissions,
  inventoryEnabled,
  openRequest,
  openOrder,
}: {
  id: string;
  permissions: string[];
  inventoryEnabled?: boolean;
  openRequest: (id?: string) => void;
  openOrder: (id: string) => void;
}) {
  const { t, language } = useLanguage();
  const [request, setRequest] = useState<Request | null>(null);
  const [name, setName] = useState('Supplier details restricted');
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [copySupplier, setCopySupplier] = useState<Supplier | null>();
  const [loadingCopy, setLoadingCopy] = useState(false);
  const canReadVendor = permissions.includes(vendorRead);
  const canCopy = canReadVendor && permissions.includes(rfqManage);
  function reload() {
    setRequest(null);
    setError('');
    setAttempt((value) => value + 1);
  }
  useEffect(() => {
    let active = true;
    api<Request>(`/purchase/rfqs/${id}`)
      .then(async (row) => {
        if (!active) return;
        setRequest(row);
        if (canReadVendor) {
          setName('Loading supplier…');
          const supplier = await vendorName(row.vendor_party_id).catch(
            () => 'Supplier unavailable',
          );
          if (active) setName(supplier);
        }
      })
      .catch((error) => {
        if (active) setError(message(error));
      });
    return () => {
      active = false;
    };
  }, [id, attempt, canReadVendor]);
  if (error)
    return (
      <p role="alert">
        {t(error)}{' '}
        <button type="button" onClick={reload}>
          <Localized text={'Try again'} />
        </button>
      </p>
    );
  if (!request) return <p role="status">{t('Loading request…')}</p>;
  if (canCopy && copySupplier !== undefined)
    return (
      <OrderForm
        request
        permissions={permissions}
        inventoryEnabled={inventoryEnabled}
        copyFrom={{
          supplier: copySupplier,
          company: null,
          currency: request.currency,
          lines: request.lines.map(({ target_price, ...line }) => ({
            ...line,
            unit_price: target_price ?? '',
          })),
        }}
        onSaved={openRequest}
        onCancel={(checkRequests) => {
          if (checkRequests) openRequest();
          else setCopySupplier(undefined);
        }}
      />
    );
  const editable = request.status === 'draft' || request.status === 'sent';
  const canAward = [orderRead, 'corebase.purchase.order.manage', 'corebase.tenancy.read'].every(
    (grant) => permissions.includes(grant),
  );
  return (
    <Panel title={t('RFQ {0}', id.slice(0, 8))}>
      <div className="purchase-meta">
        <strong>{canReadVendor ? name : t('Supplier details restricted')}</strong>
        <span>{t(statusLabel[request.status])}</span>
        <span>{request.currency}</span>
      </div>
      {canCopy && (
        <button
          type="button"
          className="secondary"
          disabled={loadingCopy}
          onClick={async () => {
            setLoadingCopy(true);
            setCopySupplier(await findActiveSupplier(request.vendor_party_id).catch(() => null));
            setLoadingCopy(false);
          }}
        >
          {loadingCopy ? t('Loading copy…') : t('Duplicate request for quotation')}
        </button>
      )}
      {request.lines.length ? (
        <TableScroll label="Request items" className="purchase-table-scroll">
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
                <th>{t('Target price')}</th>
              </tr>
            </thead>
            <tbody>
              {request.lines.map((line, index) => (
                <tr key={index}>
                  <td>{line.product_code}</td>
                  <td>{line.unit_of_measure}</td>
                  <td>{displayDecimal(line.quantity, 0, language)}</td>
                  <td>
                    {line.target_price === null
                      ? '—'
                      : displayDecimal(line.target_price, 2, language)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      ) : (
        <p>{t('This request has no items.')}</p>
      )}
      {request.awarded_order_id && permissions.includes(orderRead) && (
        <a
          href={`/app/purchase/${request.awarded_order_id}`}
          onClick={(event) => {
            event.preventDefault();
            openOrder(request.awarded_order_id!);
          }}
        >
          {t('Open purchase order')}
        </a>
      )}
      {editable && (
        <RequestActions
          request={request}
          canManage={permissions.includes(rfqManage)}
          canAward={canAward && !!request.lines.length}
          onReload={reload}
          openOrder={openOrder}
        />
      )}
    </Panel>
  );
}

function RequestActions({
  request,
  canManage,
  canAward,
  onReload,
  openOrder,
}: {
  request: Request;
  canManage: boolean;
  canAward: boolean;
  onReload: () => void;
  openOrder: (id: string) => void;
}) {
  const { t } = useLanguage();
  const [action, setAction] = useState<'send' | 'cancel' | 'award' | ''>('');
  const [company, setCompany] = useState<DataRow | null>(null);
  const [prices, setPrices] = useState<string[]>(() => request.lines.map(() => ''));
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [blocked, setBlocked] = useState(false);
  const submitting = useRef(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!action || submitting.current || blocked) return;
    if (action === 'award') {
      if (!company) {
        setError('Choose a company.');
        return;
      }
      const invalid = prices.findIndex((price) => {
        try {
          scaled(price);
          return false;
        } catch {
          return true;
        }
      });
      if (invalid !== -1) {
        setError(
          `Enter a positive quoted price for item ${invalid + 1}, with up to 14 whole and 6 decimal digits.`,
        );
        return;
      }
    }
    submitting.current = true;
    setSaving(true);
    setError('');
    try {
      const path = `/purchase/rfqs/${request.id}/${action}`;
      if (action === 'award') {
        const order = await api<{ id: string }>(path, {
          company_id: company!.id,
          prices: prices.map((price) => price.trim()),
        });
        openOrder(order.id);
      } else {
        await api(path, {});
        onReload();
      }
    } catch (error) {
      const uncertain = !(error instanceof ApiError) || error.status >= 500;
      setBlocked(uncertain || (error instanceof ApiError && error.status === 409));
      setError(
        uncertain
          ? 'The response was lost. Reload the request to check its saved status.'
          : error.message,
      );
    } finally {
      submitting.current = false;
      setSaving(false);
    }
  }

  if (!action)
    return (
      <div className="purchase-actions">
        {canManage && request.status === 'draft' && (
          <button type="button" onClick={() => setAction('send')}>
            {t('Mark sent')}
          </button>
        )}
        {canAward && (
          <button type="button" className="primary" onClick={() => setAction('award')}>
            {t('Create draft purchase order')}
          </button>
        )}
        {canManage && (
          <button type="button" onClick={() => setAction('cancel')}>
            {t('Cancel request')}
          </button>
        )}
      </div>
    );
  return (
    <form onSubmit={submit}>
      <fieldset disabled={saving || blocked}>
        {action === 'award' ? (
          <>
            <p>
              {t('Choose the company and enter the supplier’s quoted prices in') + ' '}
              {request.currency}.
            </p>
            <CompanyPicker value={company} onChange={setCompany} canSetUp={false} invalid={false} />
            {request.lines.map((line, index) => (
              <label key={index}>
                {line.product_code}
                {' ' + t('— quoted unit price') + ' '}
                {index + 1}
                <input
                  inputMode="decimal"
                  value={prices[index]}
                  onChange={(event) =>
                    setPrices((values) =>
                      values.map((price, i) => (i === index ? event.target.value : price)),
                    )
                  }
                />
              </label>
            ))}
          </>
        ) : (
          <p>
            {action === 'send'
              ? t('Record that you sent this request to the supplier outside CoreBase.')
              : t('Cancel this request? It will remain in history.')}
          </p>
        )}
      </fieldset>
      {error && <p role="alert">{t(error)}</p>}
      <div className="purchase-actions">
        {blocked ? (
          <button type="button" onClick={onReload}>
            {t('Reload request')}
          </button>
        ) : (
          <>
            <button type="submit" className="primary" disabled={saving}>
              {saving
                ? t('Saving…')
                : action === 'award'
                  ? t('Confirm draft order')
                  : action === 'send'
                    ? t('Confirm sent')
                    : t('Confirm cancellation')}
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() => {
                setAction('');
                setError('');
              }}
            >
              {t('Go back')}
            </button>
          </>
        )}
      </div>
    </form>
  );
}
