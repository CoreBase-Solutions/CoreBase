import {
  IconCheck,
  IconFileInvoice,
  IconPackageExport,
  IconPrinter,
  IconTruckDelivery,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { useCompanies, usePartiesLookup } from '../../api/queries';
import type { components } from '../../api/schema';
import { DocumentChatter } from '../../components/DocumentChatter';
import { SmartButton, StatusBar } from '../../components/StatusBar';
import { formatMoney } from '../../components/money';
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Modal,
  PageHeader,
  Pagination,
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

type SalesOrderOut = components['schemas']['OrderOut'];
const PAGE_SIZE = 20;

export function OrdersPage({
  permissions,
  onInvoiceCreated,
}: {
  permissions: string[];
  onInvoiceCreated: () => void;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('sales.order.write');
  const canInvoice = permissions.includes('invoicing.invoice.write');
  const canShipStock = permissions.includes('inventory.stock.write');

  const [statusFilter, setStatusFilter] = useState<'all' | 'draft' | 'confirmed' | 'delivered'>(
    'all',
  );
  const [offset, setOffset] = useState(0);
  const [shipOrderId, setShipOrderId] = useState<string | null>(null);
  const [shipWhId, setShipWhId] = useState('');
  const [actOrder, setActOrder] = useState<SalesOrderOut | null>(null);
  const [actShowPrices, setActShowPrices] = useState(true);
  const [error, setError] = useState('');

  const ordersQ = useQuery({
    queryKey: ['sales', 'orders', statusFilter, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/sales/orders', {
        params: {
          query: {
            status: statusFilter === 'all' ? undefined : statusFilter,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));

  const warehousesQ = useQuery({
    queryKey: ['inventory', 'warehouses'],
    enabled: canShipStock,
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/warehouses');
      if (err) throw err;
      return data;
    },
  });

  const companiesQ = useCompanies(permissions.includes('core.company.read'));

  const confirmOrder = useMutation({
    mutationFn: async (orderId: string) => {
      const { data, error: err } = await api.POST('/api/v1/sales/orders/{order_id}/confirm', {
        params: { path: { order_id: orderId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      qc.invalidateQueries({ queryKey: ['sales', 'orders'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const deliverOrder = useMutation({
    mutationFn: async (orderId: string) => {
      const { data, error: err } = await api.POST('/api/v1/sales/orders/{order_id}/deliver', {
        params: { path: { order_id: orderId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      qc.invalidateQueries({ queryKey: ['sales', 'orders'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const shipFromStock = useMutation({
    mutationFn: async () => {
      if (!shipOrderId || !shipWhId) throw new Error('Select a warehouse.');
      const { data, error: err } = await api.POST(
        '/api/v1/sales/orders/{order_id}/ship-from-inventory',
        {
          params: { path: { order_id: shipOrderId } },
          body: { warehouse_id: shipWhId },
        },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      setShipOrderId(null);
      qc.invalidateQueries({ queryKey: ['sales', 'orders'] });
      qc.invalidateQueries({ queryKey: ['inventory'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const createInvoice = useMutation({
    mutationFn: async (orderId: string) => {
      const { data, error: err } = await api.POST('/api/v1/sales/orders/{order_id}/create-invoice', {
        params: { path: { order_id: orderId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      qc.invalidateQueries({ queryKey: ['invoicing'] });
      onInvoiceCreated();
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const warehouses = warehousesQ.data ?? [];
  const partyById = new Map((partiesQ.data ?? []).map((p) => [p.id, p]));
  const partyNames = new Map((partiesQ.data ?? []).map((p) => [p.id, p.name]));
  const companyById = new Map((companiesQ.data ?? []).map((c) => [c.id, c]));
  const items = ordersQ.data?.items ?? [];
  const total = ordersQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader pretitle={t('Sales')} title={t('Orders')} className="no-print" />

      <Card className="no-print">
        <div className="px-5 py-3.5 border-b border-border flex items-center justify-between gap-3">
          <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'draft', 'confirmed', 'delivered'] as const).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => {
                  setStatusFilter(key);
                  setOffset(0);
                }}
                className={`px-3 h-8 font-medium capitalize cursor-pointer ${
                  statusFilter === key
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                {key}
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div className="p-4">
            <Alert>{error}</Alert>
          </div>
        )}

        {ordersQ.isError && (
          <QueryError
            error={ordersQ.error}
            onRetry={() => void ordersQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !ordersQ.isLoading && !ordersQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Order #</th>
                  <th className="px-4 py-2.5">Customer</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5 text-right">Total</th>
                  <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((o) => {
                  const tone =
                    o.status === 'delivered'
                      ? 'success'
                      : o.status === 'confirmed'
                        ? 'primary'
                        : o.status === 'cancelled'
                          ? 'danger'
                          : 'neutral';
                  return (
                    <tr key={o.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3 font-medium tabular-nums text-ink">
                        {o.order_number ?? 'Draft'}
                      </td>
                      <td className="px-4 py-3 text-ink-muted">
                        {partyNames.get(o.party_id) ?? o.party_id.slice(0, 8)}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={tone}>{o.status}</Badge>
                      </td>
                      <td className="px-4 py-3 text-right font-medium tabular-nums text-ink">
                        {formatMoney(o.grand_total, o.currency)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex gap-1.5">
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setActShowPrices(true);
                              setActOrder(o);
                            }}
                            title={t('Delivery Act')}
                          >
                            <IconPrinter size={14} />
                          </Button>
                          {canWrite && o.status === 'draft' && (
                            <Button
                              size="sm"
                              variant="primary"
                              disabled={confirmOrder.isPending}
                              onClick={() => confirmOrder.mutate(o.id)}
                            >
                              <IconCheck size={14} />
                              Confirm
                            </Button>
                          )}
                          {canWrite && o.status === 'confirmed' && (
                            <Button
                              size="sm"
                              disabled={deliverOrder.isPending}
                              onClick={() => deliverOrder.mutate(o.id)}
                            >
                              <IconTruckDelivery size={14} />
                              Deliver
                            </Button>
                          )}
                          {canShipStock && o.status === 'confirmed' && warehouses.length > 0 && (
                            <Button
                              size="sm"
                              onClick={() => {
                                setError('');
                                setShipWhId(warehouses[0]?.id ?? '');
                                setShipOrderId(o.id);
                              }}
                            >
                              <IconPackageExport size={14} />
                              Ship Stock
                            </Button>
                          )}
                          {canInvoice && (o.status === 'confirmed' || o.status === 'delivered') && (
                            <Button
                              size="sm"
                              variant="primary"
                              disabled={createInvoice.isPending}
                              onClick={() => createInvoice.mutate(o.id)}
                            >
                              <IconFileInvoice size={14} />
                              Create Invoice
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        <Pagination
          total={total}
          limit={PAGE_SIZE}
          offset={offset}
          onChange={setOffset}
          prevLabel={t('Previous')}
          nextLabel={t('Next')}
        />
      </Card>

      <Modal
        open={shipOrderId !== null}
        onClose={() => setShipOrderId(null)}
        title="Ship Sales Order from Warehouse"
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            shipFromStock.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label="Warehouse" required>
            <Select required value={shipWhId} onChange={(e) => setShipWhId(e.target.value)}>
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} · {w.name}
                </option>
              ))}
            </Select>
          </Field>
          <p className="text-xs text-ink-muted">
            Matches order line item codes against Inventory product SKUs and records an outbound shipment.
          </p>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setShipOrderId(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={shipFromStock.isPending}>
              Ship Stock
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={actOrder !== null}
        onClose={() => setActOrder(null)}
        title={`${t('Delivery Act')} (${actShowPrices ? t('Valued') : t('Unvalued')}) · ${actOrder?.order_number ?? t('Draft')}`}
        size="xl"
      >
        {actOrder && (() => {
          const seller = companyById.get(actOrder.company_id);
          const buyer = partyById.get(actOrder.party_id);
          return (
            <div className="space-y-4 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3 no-print">
                <StatusBar
                  steps={[
                    { id: 'draft', label: t('Draft') },
                    { id: 'confirmed', label: t('Confirmed') },
                    { id: 'delivered', label: t('Delivered') },
                  ]}
                  current={actOrder.status}
                />
                <div className="flex flex-wrap items-center gap-2">
                  <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
                    <button
                      type="button"
                      onClick={() => setActShowPrices(true)}
                      className={`px-3 h-7 font-medium cursor-pointer ${
                        actShowPrices ? 'bg-primary-soft text-primary' : 'bg-surface text-ink-muted'
                      }`}
                    >
                      {t('Valued')}
                    </button>
                    <button
                      type="button"
                      onClick={() => setActShowPrices(false)}
                      className={`px-3 h-7 font-medium cursor-pointer ${
                        !actShowPrices ? 'bg-primary-soft text-primary' : 'bg-surface text-ink-muted'
                      }`}
                    >
                      {t('Unvalued')}
                    </button>
                  </div>
                  {canShipStock && actOrder.status === 'confirmed' && warehouses.length > 0 && (
                    <SmartButton
                      icon={<IconPackageExport size={16} />}
                      value={t('Ship')}
                      label={t('Inventory')}
                      onClick={() => {
                        setError('');
                        setShipWhId(warehouses[0]?.id ?? '');
                        setShipOrderId(actOrder.id);
                      }}
                    />
                  )}
                  {canInvoice &&
                    (actOrder.status === 'confirmed' || actOrder.status === 'delivered') && (
                      <SmartButton
                        icon={<IconFileInvoice size={16} />}
                        value={t('Invoices')}
                        label={t('Create Invoice')}
                        onClick={() => {
                          createInvoice.mutate(actOrder.id);
                          setActOrder(null);
                        }}
                      />
                    )}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4 text-xs text-ink-muted border-b border-border pb-3">
                <div>
                  <div className="font-semibold text-ink">{t('Delivering Party (Supplier)')}:</div>
                  <div className="text-ink mt-0.5">{seller?.name ?? 'CoreBase Company'}</div>
                  {seller?.tax_id && (
                    <div className="font-mono">
                      {t('Tax ID')}: {seller.tax_id}
                    </div>
                  )}
                  {seller?.legal_address && <div>{seller.legal_address}</div>}
                </div>
                <div>
                  <div className="font-semibold text-ink">{t('Receiving Party (Customer)')}:</div>
                  <div className="text-ink mt-0.5">
                    {buyer?.name ?? partyNames.get(actOrder.party_id) ?? actOrder.party_id}
                  </div>
                  {buyer?.tax_id && (
                    <div className="font-mono">
                      {t('Tax ID')}: {buyer.tax_id}
                    </div>
                  )}
                  {buyer?.legal_address && <div>{buyer.legal_address}</div>}
                </div>
              </div>

              <table className="w-full text-left border-collapse text-xs border border-border">
                <thead>
                  <tr className="bg-surface-subtle border-b border-border text-ink-muted">
                    <th className="px-2.5 py-2">#</th>
                    <th className="px-2.5 py-2">{t('Product / Service')}</th>
                    <th className="px-2.5 py-2 text-center">{t('Unit')}</th>
                    <th className="px-2.5 py-2 text-right">{t('Quantity')}</th>
                    {actShowPrices && <th className="px-2.5 py-2 text-right">{t('Price')}</th>}
                    {actShowPrices && <th className="px-2.5 py-2 text-right">{t('Amount')}</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {(actOrder.lines ?? []).map((ln, idx) => (
                    <tr key={ln.id}>
                      <td className="px-2.5 py-2 tabular-nums">{idx + 1}</td>
                      <td className="px-2.5 py-2 text-ink">{ln.description}</td>
                      <td className="px-2.5 py-2 text-center text-ink-muted">{ln.unit}</td>
                      <td className="px-2.5 py-2 text-right tabular-nums">{ln.quantity}</td>
                      {actShowPrices && (
                        <td className="px-2.5 py-2 text-right tabular-nums">
                          {formatMoney(ln.unit_price, actOrder.currency)}
                        </td>
                      )}
                      {actShowPrices && (
                        <td className="px-2.5 py-2 text-right tabular-nums font-medium">
                          {formatMoney(ln.line_total, actOrder.currency)}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>

              {actShowPrices && (
                <div className="flex justify-end text-xs font-semibold text-ink tabular-nums">
                  {t('Total Amount')}: {formatMoney(actOrder.grand_total, actOrder.currency)}
                </div>
              )}

              <div className="grid grid-cols-2 gap-6 pt-6 text-xs">
                <div>
                  <div className="font-semibold text-ink">{t('Delivered by')}:</div>
                  <div className="text-ink-muted">{seller?.name ?? ''}</div>
                  <div className="mt-8 pt-1 border-t border-border text-[11px] text-ink-muted">
                    {t('Full Name / Signature / Stamp')}
                  </div>
                </div>
                <div>
                  <div className="font-semibold text-ink">{t('Received by')}:</div>
                  <div className="text-ink-muted">
                    {buyer?.name ?? partyNames.get(actOrder.party_id) ?? ''}
                  </div>
                  <div className="mt-8 pt-1 border-t border-border text-[11px] text-ink-muted">
                    {t('Full Name / Signature / Stamp')}
                  </div>
                </div>
              </div>

              <DocumentChatter
                resourceType="sales_order"
                resourceId={actOrder.id}
                permissions={permissions}
                canWrite={canWrite}
              />

              <div className="flex justify-end gap-2 pt-3 border-t border-border no-print">
                <Button onClick={() => setActOrder(null)}>{t('Cancel')}</Button>
                <Button variant="primary" onClick={() => window.print()}>
                  <IconPrinter size={15} />
                  {t('Print')}
                </Button>
              </div>
            </div>
          );
        })()}
      </Modal>
    </div>
  );
}
