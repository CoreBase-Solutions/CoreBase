import {
  IconBoxSeam,
  IconCheck,
  IconFileInvoice,
  IconPaperclip,
  IconPlus,
  IconTruck,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { useCompanies, usePartiesLookup } from '../../api/queries';
import type { components } from '../../api/schema';
import { DocumentChatter } from '../../components/DocumentChatter';
import { LineItemsEditor, emptyDraftLine } from '../../components/LineItemsEditor';
import type { DraftLine } from '../../components/LineItemsEditor';
import { SmartButton, StatusBar } from '../../components/StatusBar';
import { formatMoney } from '../../components/money';
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  Pagination,
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

type PurchaseOrderOut = components['schemas']['PurchaseOrderOut'];
const PAGE_SIZE = 20;

export function PurchaseOrdersPage({
  permissions,
  activeCompanyId,
  onBillCreated,
}: {
  permissions: string[];
  activeCompanyId: string | null;
  onBillCreated: () => void;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('purchase.order.write');
  const canBill = permissions.includes('purchase.bill.write');
  const canStock = permissions.includes('inventory.stock.write');

  const [statusFilter, setStatusFilter] = useState<'all' | 'draft' | 'confirmed' | 'received'>('all');
  const [offset, setOffset] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [handoffPoId, setHandoffPoId] = useState<string | null>(null);
  const [handoffWhId, setHandoffWhId] = useState('');
  const [attachPo, setAttachPo] = useState<PurchaseOrderOut | null>(null);
  const [error, setError] = useState('');

  const [partyId, setPartyId] = useState('');
  const [currency, setCurrency] = useState('AZN');
  const [lines, setLines] = useState<DraftLine[]>([emptyDraftLine()]);
  const [idemKey, setIdemKey] = useState('');

  const ordersQ = useQuery({
    queryKey: ['purchase', 'orders', statusFilter, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/purchase/orders', {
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
  const companiesQ = useCompanies(permissions.includes('core.company.read'));

  const warehousesQ = useQuery({
    queryKey: ['inventory', 'warehouses'],
    enabled: canStock,
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/warehouses');
      if (err) throw err;
      return data;
    },
  });

  const createPo = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a legal company first.');
      const { data, error: err } = await api.POST('/api/v1/purchase/orders', {
        body: {
          company_id: activeCompanyId,
          party_id: partyId,
          currency: currency.trim().toUpperCase(),
          idempotency_key: idemKey,
          lines: lines.map((ln) => ({
            item_code: ln.item_code.trim() || null,
            description: ln.description.trim(),
            unit: ln.unit.trim() || 'EA',
            quantity: ln.quantity.trim(),
            unit_price: ln.unit_price.trim(),
            discount_percent: '0',
            tax_rate: ln.tax_rate.trim() || '0',
          })),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['purchase', 'orders'] });
      setCreateOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const confirmPo = useMutation({
    mutationFn: async (orderId: string) => {
      const { data, error: err } = await api.POST('/api/v1/purchase/orders/{order_id}/confirm', {
        params: { path: { order_id: orderId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['purchase', 'orders'] }),
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const receivePo = useMutation({
    mutationFn: async (orderId: string) => {
      const { data, error: err } = await api.POST('/api/v1/purchase/orders/{order_id}/receive', {
        params: { path: { order_id: orderId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['purchase', 'orders'] }),
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const createBill = useMutation({
    mutationFn: async (orderId: string) => {
      const { data, error: err } = await api.POST('/api/v1/purchase/orders/{order_id}/create-bill', {
        params: { path: { order_id: orderId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['purchase', 'bills'] });
      onBillCreated();
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const receiveToStock = useMutation({
    mutationFn: async () => {
      if (!handoffPoId) throw new Error('No PO selected');
      const { data, error: err } = await api.POST(
        '/api/v1/purchase/orders/{order_id}/receive-to-inventory',
        {
          params: { path: { order_id: handoffPoId } },
          body: { warehouse_id: handoffWhId },
        },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['inventory'] });
      setHandoffPoId(null);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const parties = partiesQ.data ?? [];
  const vendorParties = parties.filter((p) => p.is_vendor);
  const selectableVendors = vendorParties.length > 0 ? vendorParties : parties;
  const partyNames = new Map(parties.map((p) => [p.id, p.name]));
  const activeCompany = (companiesQ.data ?? []).find((c) => c.id === activeCompanyId);
  const defaultCurrency = activeCompany?.currency ?? 'AZN';
  const warehouses = warehousesQ.data ?? [];
  const items = ordersQ.data?.items ?? [];
  const total = ordersQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        pretitle={t('Purchase')}
        title={t('Purchase Orders')}
        actions={
          canWrite && (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setPartyId(selectableVendors[0]?.id ?? '');
                setCurrency(defaultCurrency);
                setLines([emptyDraftLine()]);
                setIdemKey(`po-${crypto.randomUUID()}`);
                setCreateOpen(true);
              }}
            >
              <IconPlus size={16} />
              New PO
            </Button>
          )
        }
      />

      <Card>
        <div className="px-5 py-3.5 border-b border-border">
          <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'draft', 'confirmed', 'received'] as const).map((key) => (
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

        {error && !createOpen && !handoffPoId && (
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
                  <th className="px-5 py-2.5">PO #</th>
                  <th className="px-4 py-2.5">Vendor</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5 text-right">Total</th>
                  <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((o) => (
                  <tr key={o.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-medium tabular-nums text-ink">
                      {o.order_number ?? 'Draft'}
                    </td>
                    <td className="px-4 py-3 text-ink-muted">
                      {partyNames.get(o.party_id) ?? o.party_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge
                        tone={
                          o.status === 'received'
                            ? 'success'
                            : o.status === 'confirmed'
                              ? 'primary'
                              : 'neutral'
                        }
                      >
                        {o.status}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-right font-medium tabular-nums text-ink">
                      {formatMoney(o.grand_total, o.currency)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex flex-wrap justify-end gap-1.5">
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => setAttachPo(o)}
                          title={t('Attachments')}
                        >
                          <IconPaperclip size={14} />
                        </Button>
                        {canWrite && o.status === 'draft' && (
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={confirmPo.isPending}
                            onClick={() => confirmPo.mutate(o.id)}
                          >
                            <IconCheck size={14} />
                            {t('Confirm')}
                          </Button>
                        )}
                        {canWrite && o.status === 'confirmed' && (
                          <Button
                            size="sm"
                            disabled={receivePo.isPending}
                            onClick={() => receivePo.mutate(o.id)}
                          >
                            <IconTruck size={14} />
                            {t('Receive')}
                          </Button>
                        )}
                        {canStock &&
                          warehouses.length > 0 &&
                          (o.status === 'confirmed' || o.status === 'received') && (
                            <Button
                              size="sm"
                              disabled={receiveToStock.isPending}
                              onClick={() => {
                                setError('');
                                setHandoffWhId(warehouses[0].id);
                                setHandoffPoId(o.id);
                              }}
                            >
                              <IconBoxSeam size={14} />
                              {t('Add to Stock')}
                            </Button>
                          )}
                        {canBill && (o.status === 'confirmed' || o.status === 'received') && (
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={createBill.isPending}
                            onClick={() => createBill.mutate(o.id)}
                          >
                            <IconFileInvoice size={14} />
                            {t('Create Bill')}
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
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

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title={t('New PO')} size="lg">
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createPo.mutate();
          }}
          className="space-y-4"
        >
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-3 gap-3">
            <div className="col-span-2">
              <Field label={t('Vendor')} required>
                <Select required value={partyId} onChange={(e) => setPartyId(e.target.value)}>
                  {selectableVendors.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
            <Field label={t('Currency')} required>
              <Input
                required
                maxLength={3}
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
              />
            </Field>
          </div>
          <LineItemsEditor
            lines={lines}
            onChange={setLines}
            permissions={permissions}
            currency={currency}
            partyId={partyId}
          />
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setCreateOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createPo.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={handoffPoId !== null}
        onClose={() => setHandoffPoId(null)}
        title="Add Purchase Order to Warehouse Stock"
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            receiveToStock.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label="Destination warehouse" required>
            <Select required value={handoffWhId} onChange={(e) => setHandoffWhId(e.target.value)}>
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} · {w.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setHandoffPoId(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={receiveToStock.isPending}>
              {t('Receive Stock')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={attachPo !== null}
        onClose={() => setAttachPo(null)}
        title={`${t('Purchase Orders')} · ${attachPo?.order_number ?? 'Draft'}`}
        size="xl"
      >
        {attachPo && (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
              <StatusBar
                steps={[
                  { id: 'draft', label: t('Draft') },
                  { id: 'confirmed', label: t('Confirmed') },
                  { id: 'received', label: t('Received') },
                ]}
                current={attachPo.status}
              />
              <div className="flex flex-wrap items-center gap-2">
                {canStock &&
                  warehouses.length > 0 &&
                  (attachPo.status === 'confirmed' || attachPo.status === 'received') && (
                    <SmartButton
                      icon={<IconBoxSeam size={16} />}
                      value={t('Add to Stock')}
                      label={t('Inventory')}
                      onClick={
                        receiveToStock.isPending
                          ? undefined
                          : () => {
                              setError('');
                              setHandoffWhId(warehouses[0].id);
                              setHandoffPoId(attachPo.id);
                              setAttachPo(null);
                            }
                      }
                    />
                  )}
                {canBill &&
                  (attachPo.status === 'confirmed' || attachPo.status === 'received') && (
                    <SmartButton
                      icon={<IconFileInvoice size={16} />}
                      value={t('Create Bill')}
                      label={t('Vendor Bills')}
                      onClick={
                        createBill.isPending
                          ? undefined
                          : () => {
                              createBill.mutate(attachPo.id);
                              setAttachPo(null);
                            }
                      }
                    />
                  )}
              </div>
            </div>

            <div className="flex justify-between text-xs text-ink-muted">
              <span>
                <strong className="text-ink">{t('Vendor')}:</strong>{' '}
                {partyNames.get(attachPo.party_id) ?? attachPo.party_id}
              </span>
              <span className="font-semibold text-ink tabular-nums">
                {t('Total')}: {formatMoney(attachPo.grand_total, attachPo.currency)}
              </span>
            </div>

            <table className="w-full text-left border-collapse text-xs border border-border">
              <thead>
                <tr className="bg-surface-subtle border-b border-border text-ink-muted">
                  <th className="px-2.5 py-2">{t('Code')}</th>
                  <th className="px-2.5 py-2">Description</th>
                  <th className="px-2.5 py-2 text-right">Qty</th>
                  <th className="px-2.5 py-2 text-right">Price</th>
                  <th className="px-2.5 py-2 text-right">{t('Total')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {(attachPo.lines ?? []).map((ln) => (
                  <tr key={ln.id}>
                    <td className="px-2.5 py-2 font-mono text-ink-muted">{ln.item_code ?? '—'}</td>
                    <td className="px-2.5 py-2 text-ink">{ln.description}</td>
                    <td className="px-2.5 py-2 text-right tabular-nums">
                      {ln.quantity} {ln.unit}
                    </td>
                    <td className="px-2.5 py-2 text-right tabular-nums">
                      {formatMoney(ln.unit_price, attachPo.currency)}
                    </td>
                    <td className="px-2.5 py-2 text-right tabular-nums font-medium">
                      {formatMoney(ln.line_total, attachPo.currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <DocumentChatter
              resourceType="purchase_order"
              resourceId={attachPo.id}
              permissions={permissions}
              canWrite={canWrite}
            />
          </div>
        )}
      </Modal>
    </div>
  );
}
