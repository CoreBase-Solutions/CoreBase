import { Localized, useLanguage } from '../../language';
import '../../document-print.css';
import { useEffect, useState } from 'react';
import { api } from '../../api';
import type { DataRow } from '../../api';
import { Panel } from '../../components';
import { OrderStock } from '../../order-stock';
import { SalesDocumentForm } from './document-form';
import { DocumentLines } from './document-lines';
import { OrderConfirmation } from './confirmation';
import { OrderDelivery } from './delivery';
import type { Order, SalesNavigate } from './types';

export function OrderDetail({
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
  const [order, setOrder] = useState<Order | null>(null),
    [customer, setCustomer] = useState('Customer details restricted'),
    [company, setCompany] = useState('Company details restricted');
  const [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  const [editing, setEditing] = useState(false);
  const partyRead = permissions.includes('corebase.foundation.parties.read'),
    companyRead = permissions.includes('corebase.tenancy.read');
  useEffect(() => {
    let active = true;
    setOrder(null);
    setError('');
    setCustomer(partyRead ? 'Loading customer…' : 'Customer details restricted');
    setCompany(companyRead ? 'Loading company…' : 'Company details restricted');
    api<Order>(`/sales/orders/${id}`)
      .then(async (row) => {
        if (!active) return;
        setOrder(row);
        await Promise.all([
          partyRead
            ? api<DataRow>(`/foundation/parties/${row.customer_party_id}`)
                .then((party) => {
                  if (active) setCustomer(String(party.name));
                })
                .catch(() => {
                  if (active) setCustomer('Customer unavailable');
                })
            : Promise.resolve(),
          companyRead
            ? api<DataRow[]>(`/companies?company_id=${row.company_id}&limit=1`)
                .then((companies) => {
                  if (active)
                    setCompany(String(companies[0]?.name ?? 'Company details unavailable'));
                })
                .catch(() => {
                  if (active) setCompany('Company unavailable');
                })
            : Promise.resolve(),
        ]);
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not load the order.');
      });
    return () => {
      active = false;
    };
  }, [id, partyRead, companyRead, retry]);
  if (error)
    return (
      <p role="alert">
        {t(error)}{' '}
        <button onClick={() => setRetry((value) => value + 1)}>
          <Localized text={'Try again'} />
        </button>
      </p>
    );
  if (!order) return <p role="status">{t('Loading order…')}</p>;
  function reload() {
    setEditing(false);
    setRetry((value) => value + 1);
  }
  if (editing)
    return (
      <SalesDocumentForm
        order={order}
        permissions={permissions}
        inventoryEnabled={inventoryEnabled}
        onSaved={reload}
        onCancel={reload}
      />
    );
  return (
    <Panel
      className="sales-print-document printable-document"
      title={order.status === 'open' ? 'Draft order' : (order.order_number ?? 'Sales order')}
    >
      <p className="document-print-only">{t('CoreBase · Sales order')}</p>
      <p className="document-print-only">
        {t('Reference:') + ' '}
        {order.id}
      </p>
      <div className="sales-actions">
        <button type="button" className="secondary" onClick={() => window.print()}>
          {t('Print order')}
        </button>
      </div>
      <div className="sales-detail-meta">
        <strong>{customer}</strong>
        <span>
          {t('Company:') + ' '}
          {company}
        </span>
        <span className="sales-status">
          {t(
            order.status === 'open'
              ? 'Draft'
              : order.status.charAt(0).toUpperCase() + order.status.slice(1),
          )}
        </span>
      </div>
      <p className="sales-reference document-screen-only">
        {t('Reference:') + ' '}
        {order.id.slice(0, 8)}
      </p>
      <dl className="sales-dates">
        {(
          [
            ['Created', order.created_at],
            ['Confirmed', order.confirmed_at],
            ['Delivered', order.delivered_at],
            ['Cancelled', order.cancelled_at],
          ] as const
        ).map(
          ([label, value]) =>
            value && (
              <div key={label}>
                <dt>{t(label)}</dt>
                <dd>
                  <time dateTime={new Date(value.replace(' ', 'T')).toISOString()}>
                    {new Date(value.replace(' ', 'T')).toLocaleString(language)}
                  </time>
                </dd>
              </div>
            ),
        )}
      </dl>
      <DocumentLines lines={order.lines} currency={order.currency} />
      {order.status === 'open' && permissions.includes('corebase.sales.order.manage') && (
        <OrderConfirmation
          id={order.id}
          permissions={permissions}
          onReload={reload}
          expectedVersion={order.draft_version}
          onEdit={() => setEditing(true)}
        />
      )}
      {inventoryEnabled &&
        (order.status === 'confirmed' || order.status === 'delivered') &&
        permissions.includes('corebase.inventory.shipment.read') && (
          <section className="document-no-print" aria-label={t('Inventory shipment')}>
            <OrderStock
              kind="shipment"
              orderId={order.id}
              companyId={order.company_id}
              canPost={
                order.status === 'confirmed' &&
                ['shipment.manage', 'catalog.read', 'warehouse.read'].every((grant) =>
                  permissions.includes(`corebase.inventory.${grant}`),
                )
              }
            />
          </section>
        )}
      {order.status === 'confirmed' && permissions.includes('corebase.sales.order.manage') && (
        <OrderDelivery id={order.id} onReload={() => setRetry((value) => value + 1)} />
      )}
      {order.quote_id && permissions.includes('corebase.sales.quote.read') && (
        <a
          href={`/app/sales/${order.quote_id}`}
          onClick={(event) => {
            event.preventDefault();
            navigate(order.quote_id!);
          }}
        >
          {t('View quotation')}
        </a>
      )}
    </Panel>
  );
}
