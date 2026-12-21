import {
  IconBarcode,
  IconChevronDown,
  IconChevronUp,
  IconPackageImport,
  IconPlus,
  IconTrash,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import { formatDecimal, formatMoney, sumDecimals } from '../../components/money';
import { useToast } from '../../components/ToastProvider';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

type AllocationMethod = components['schemas']['LandedCostCreateIn']['allocation_method'];

interface DraftLandedItem {
  id: number;
  sku: string;
  description: string;
  quantity: string;
  goods_value: string;
}

interface AllocationRow {
  sku?: string;
  description?: string;
  quantity?: string;
  goods_value?: string;
  allocated_cost?: string;
  landed_total_cost?: string;
  landed_unit_cost?: string;
}

function getExpiryStatus(expiryDate: string | null): 'none' | 'expired' | 'soon' | 'ok' {
  if (!expiryDate) return 'none';
  const exp = new Date(`${expiryDate}T00:00:00`);
  if (Number.isNaN(exp.getTime())) return 'none';
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const diffDays = Math.floor((exp.getTime() - today.getTime()) / (1000 * 60 * 60 * 24));
  if (diffDays < 0) return 'expired';
  if (diffDays <= 30) return 'soon';
  return 'ok';
}

export function WmsLandedCostPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const [subTab, setSubTab] = useState<'lots' | 'landed-costs'>('lots');
  const canWrite = permissions.includes('inventory.stock.write');

  return (
    <div className="space-y-5">
      <PageHeader pretitle={t('Inventory')} title={t('WMS & Customs YGB')} />

      <div className="inline-flex flex-wrap rounded-md border border-border bg-surface p-1 gap-1">
        {(
          [
            { id: 'lots', label: t('FEFO Lots & Bins'), icon: <IconBarcode size={15} /> },
            {
              id: 'landed-costs',
              label: t('Customs YGB Landed Cost'),
              icon: <IconPackageImport size={15} />,
            },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setSubTab(tab.id)}
            className={`inline-flex items-center gap-1.5 px-3.5 h-8 rounded text-xs font-medium transition-colors cursor-pointer ${
              subTab === tab.id
                ? 'bg-primary text-white shadow-2xs'
                : 'text-ink-muted hover:text-ink hover:bg-surface-subtle'
            }`}
          >
            {tab.icon}
            {tab.label}
          </button>
        ))}
      </div>

      {!activeCompanyId ? (
        <Card>
          <EmptyState
            title={t('No company selected')}
            description={t(
              'Select a legal company from the top bar to manage WMS lots and customs landed costs.',
            )}
          />
        </Card>
      ) : subTab === 'lots' ? (
        <FefoLotsTab
          activeCompanyId={activeCompanyId}
          permissions={permissions}
          canWrite={canWrite}
        />
      ) : (
        <CustomsLandedCostTab activeCompanyId={activeCompanyId} canWrite={canWrite} />
      )}
    </div>
  );
}

function FefoLotsTab({
  activeCompanyId,
  permissions,
  canWrite,
}: {
  activeCompanyId: string;
  permissions: string[];
  canWrite: boolean;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const [productFilter, setProductFilter] = useState('');
  const [modalOpen, setModalOpen] = useState(false);
  const [formError, setFormError] = useState('');

  // Create Lot form
  const [warehouseId, setWarehouseId] = useState('');
  const [productId, setProductId] = useState('');
  const [lotNumber, setLotNumber] = useState('');
  const [serialNumber, setSerialNumber] = useState('');
  const [binLocation, setBinLocation] = useState('');
  const [expiryDate, setExpiryDate] = useState('');
  const [quantity, setQuantity] = useState('1');

  const warehousesQ = useQuery({
    queryKey: ['inventory', 'warehouses'],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/inventory/warehouses');
      if (error) throw error;
      return data;
    },
  });

  const productsQ = useQuery({
    queryKey: ['inventory', 'products', 'lookup'],
    enabled: permissions.includes('inventory.product.read'),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/inventory/products', {
        params: { query: { limit: 100 } },
      });
      if (error) throw error;
      return data.items;
    },
  });

  const lotsQ = useQuery({
    queryKey: ['inventory', 'lots', activeCompanyId, productFilter],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/inventory/lots', {
        params: {
          query: {
            company_id: activeCompanyId,
            product_id: productFilter || undefined,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const createLot = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/inventory/lots', {
        body: {
          company_id: activeCompanyId,
          warehouse_id: warehouseId,
          product_id: productId,
          lot_number: lotNumber.trim(),
          serial_number: serialNumber.trim() || null,
          bin_location: binLocation.trim() || null,
          expiry_date: expiryDate.trim() || null,
          quantity_on_hand: quantity.trim(),
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      setModalOpen(false);
      void qc.invalidateQueries({ queryKey: ['inventory', 'lots'] });
      toast.success(t('WMS lot recorded.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const warehouses = (warehousesQ.data ?? []).filter((w) => w.company_id === activeCompanyId);
  const allWarehouses = warehousesQ.data ?? [];
  const whOptions = warehouses.length > 0 ? warehouses : allWarehouses;
  const products = productsQ.data ?? [];
  const whById = new Map(allWarehouses.map((w) => [w.id, w]));
  const prodById = new Map(products.map((p) => [p.id, p]));
  const lots = lotsQ.data ?? [];

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title={t('FEFO Lots, Serials & Bin Locations')}
          subtitle={t('Ordered automatically by First-Expired, First-Out (FEFO) picking priority.')}
          action={
            <div className="flex flex-wrap items-center gap-2">
              {products.length > 0 && (
                <Select
                  className="w-48 h-8 text-xs"
                  value={productFilter}
                  onChange={(e) => setProductFilter(e.target.value)}
                  aria-label={t('Product')}
                >
                  <option value="">{t('All products')}</option>
                  {products.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.sku} · {p.name}
                    </option>
                  ))}
                </Select>
              )}
              {canWrite && (
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => {
                    setFormError('');
                    setWarehouseId(whOptions[0]?.id ?? '');
                    setProductId(products[0]?.id ?? '');
                    setLotNumber('');
                    setSerialNumber('');
                    setBinLocation('');
                    setExpiryDate('');
                    setQuantity('1');
                    setModalOpen(true);
                  }}
                >
                  <IconPlus size={14} />
                  {t('New Lot / Bin')}
                </Button>
              )}
            </div>
          }
        />

        {lotsQ.isError && (
          <QueryError
            error={lotsQ.error}
            onRetry={() => void lotsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {lots.length === 0 && !lotsQ.isLoading && !lotsQ.isError ? (
          <EmptyState
            title={t('No WMS lots recorded yet')}
            description={t(
              'Track batch lot numbers, serial numbers, bin locations, and expiry dates for FEFO warehouse picking.',
            )}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Lot / Serial')}</th>
                  <th className="px-4 py-2.5">{t('Product')}</th>
                  <th className="px-4 py-2.5">{t('Warehouse / Bin')}</th>
                  <th className="px-4 py-2.5">{t('Expiry Date (FEFO)')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Quantity On Hand')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {lots.map((lot) => {
                  const prod = prodById.get(lot.product_id);
                  const wh = whById.get(lot.warehouse_id);
                  const expStatus = getExpiryStatus(lot.expiry_date);
                  return (
                    <tr key={lot.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3">
                        <div className="font-mono text-xs font-semibold text-primary">
                          {lot.lot_number}
                        </div>
                        {lot.serial_number && (
                          <div className="text-[11px] text-ink-muted font-mono">
                            SN: {lot.serial_number}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-ink">
                        {prod ? (
                          <div>
                            <div className="font-medium">{prod.name}</div>
                            <div className="text-xs text-ink-muted font-mono">{prod.sku}</div>
                          </div>
                        ) : (
                          <span className="font-mono text-xs text-ink-muted">{lot.product_id}</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <div className="text-ink">{wh ? wh.name : lot.warehouse_id}</div>
                        <div className="text-ink-muted font-mono">
                          {lot.bin_location ? `${t('Bin')}: ${lot.bin_location}` : '—'}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <span className="text-xs tabular-nums text-ink">
                            {lot.expiry_date ?? '—'}
                          </span>
                          {expStatus === 'expired' && <Badge tone="danger">{t('Expired')}</Badge>}
                          {expStatus === 'soon' && (
                            <Badge tone="warning">{t('Expiring Soon')}</Badge>
                          )}
                          {expStatus === 'ok' && <Badge tone="success">{t('Valid')}</Badge>}
                        </div>
                      </td>
                      <td className="px-5 py-3 text-right font-semibold tabular-nums text-ink">
                        {formatDecimal(lot.quantity_on_hand)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={t('New Lot / Bin')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createLot.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <Field label={t('Warehouse')} required>
            <Select
              required
              value={warehouseId}
              onChange={(e) => setWarehouseId(e.target.value)}
            >
              <option value="">— {t('Select warehouse')} —</option>
              {whOptions.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} · {w.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t('Product')} required>
            <Select required value={productId} onChange={(e) => setProductId(e.target.value)}>
              <option value="">— {t('Select product')} —</option>
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} · {p.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Lot Number')} required>
              <Input
                required
                placeholder="LOT-2026-01"
                value={lotNumber}
                onChange={(e) => setLotNumber(e.target.value)}
              />
            </Field>
            <Field label={t('Serial Number')}>
              <Input
                placeholder="SN-0001"
                value={serialNumber}
                onChange={(e) => setSerialNumber(e.target.value)}
              />
            </Field>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Field label={t('Bin Location')}>
              <Input
                placeholder="A-01-R2"
                value={binLocation}
                onChange={(e) => setBinLocation(e.target.value)}
              />
            </Field>
            <Field label={t('Expiry Date')}>
              <Input
                type="date"
                value={expiryDate}
                onChange={(e) => setExpiryDate(e.target.value)}
              />
            </Field>
            <Field label={t('Quantity On Hand')} required>
              <Input
                required
                className="tabular-nums"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
              />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createLot.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

function CustomsLandedCostTab({
  activeCompanyId,
  canWrite,
}: {
  activeCompanyId: string;
  canWrite: boolean;
}) {
  const { t, formatDateTime } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [formError, setFormError] = useState('');

  // Form fields
  const [declNo, setDeclNo] = useState('');
  const [method, setMethod] = useState<AllocationMethod>('by_value');
  const [customsDuty, setCustomsDuty] = useState('0');
  const [importVat, setImportVat] = useState('0');
  const [freightCost, setFreightCost] = useState('0');
  const [brokerFee, setBrokerFee] = useState('0');
  const [currency, setCurrency] = useState('AZN');
  const [nextItemId, setNextItemId] = useState(2);
  const [items, setItems] = useState<DraftLandedItem[]>([
    { id: 1, sku: '', description: '', quantity: '1', goods_value: '' },
  ]);

  const lcQ = useQuery({
    queryKey: ['inventory', 'landed-costs', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/inventory/landed-costs', {
        params: { query: { company_id: activeCompanyId } },
      });
      if (error) throw error;
      return data;
    },
  });

  const createLandedCost = useMutation({
    mutationFn: async () => {
      const validItems = items.filter((it) => it.sku.trim() && it.description.trim());
      if (validItems.length === 0) {
        throw new Error(t('Add at least one imported goods item.'));
      }
      const { data, error } = await api.POST('/api/v1/inventory/landed-costs', {
        body: {
          company_id: activeCompanyId,
          customs_declaration_no: declNo.trim() || null,
          allocation_method: method,
          customs_duty: customsDuty.trim() || '0',
          import_vat: importVat.trim() || '0',
          freight_cost: freightCost.trim() || '0',
          broker_fee: brokerFee.trim() || '0',
          currency: currency.trim().toUpperCase() || 'AZN',
          items: validItems.map((it) => ({
            sku: it.sku.trim().toUpperCase(),
            description: it.description.trim(),
            quantity: it.quantity.trim(),
            goods_value: it.goods_value.trim(),
          })),
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (created) => {
      setModalOpen(false);
      setExpandedId(created.id);
      void qc.invalidateQueries({ queryKey: ['inventory', 'landed-costs'] });
      toast.success(t('Customs YGB landed cost allocated.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const records = lcQ.data ?? [];
  const capCostPreview = sumDecimals([customsDuty, freightCost, brokerFee]);

  function updateItem(id: number, patch: Partial<DraftLandedItem>) {
    setItems((prev) => prev.map((it) => (it.id === id ? { ...it, ...patch } : it)));
  }

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title={t('Customs YGB Landed Cost Allocations')}
          subtitle={t(
            'Allocate AZ Customs YGB duty, freight, and broker fees across imported goods (Import VAT tracked separately for Art. 175).',
          )}
          action={
            canWrite && (
              <Button
                size="sm"
                variant="primary"
                onClick={() => {
                  setFormError('');
                  setDeclNo('');
                  setMethod('by_value');
                  setCustomsDuty('0');
                  setImportVat('0');
                  setFreightCost('0');
                  setBrokerFee('0');
                  setCurrency('AZN');
                  setItems([{ id: 1, sku: '', description: '', quantity: '1', goods_value: '' }]);
                  setNextItemId(2);
                  setModalOpen(true);
                }}
              >
                <IconPlus size={14} />
                {t('New YGB Landed Cost')}
              </Button>
            )
          }
        />

        {lcQ.isError && (
          <QueryError
            error={lcQ.error}
            onRetry={() => void lcQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {records.length === 0 && !lcQ.isLoading && !lcQ.isError ? (
          <EmptyState
            title={t('No customs landed cost allocations yet')}
            description={t(
              'Enter a Customs YGB declaration with duty, import VAT, freight, and broker fee to calculate landed unit costs.',
            )}
          />
        ) : (
          <div className="divide-y divide-border">
            {records.map((rec) => {
              const isExpanded = expandedId === rec.id;
              const allocs = (rec.allocations_json ?? []) as AllocationRow[];
              return (
                <div key={rec.id} className="p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-primary">
                          {rec.reference}
                        </span>
                        {rec.customs_declaration_no && (
                          <Badge tone="neutral">YGB: {rec.customs_declaration_no}</Badge>
                        )}
                        <Badge tone="primary">
                          {rec.allocation_method === 'by_quantity'
                            ? t('By Quantity')
                            : t('By Value')}
                        </Badge>
                        <Badge tone="success">{t('Allocated')}</Badge>
                      </div>
                      <div className="text-[11px] text-ink-muted mt-1 tabular-nums">
                        {formatDateTime(rec.created_at)} · {t('Duty')}:{' '}
                        {formatMoney(rec.customs_duty, rec.currency)} · {t('Freight')}:{' '}
                        {formatMoney(rec.freight_cost, rec.currency)} · {t('Broker')}:{' '}
                        {formatMoney(rec.broker_fee, rec.currency)} · {t('Import VAT')}:{' '}
                        {formatMoney(rec.import_vat, rec.currency)}
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <div className="text-right">
                        <div className="text-[11px] text-ink-muted">{t('Capitalized Landed Cost')}</div>
                        <div className="text-sm font-semibold tabular-nums text-ink">
                          {formatMoney(rec.total_landed_cost, rec.currency)}
                        </div>
                      </div>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setExpandedId(isExpanded ? null : rec.id)}
                      >
                        {isExpanded ? <IconChevronUp size={15} /> : <IconChevronDown size={15} />}
                        {isExpanded ? t('Hide Allocations') : t('Show Allocations')} ({allocs.length})
                      </Button>
                    </div>
                  </div>

                  {isExpanded && allocs.length > 0 && (
                    <div className="overflow-x-auto rounded-md border border-border">
                      <table className="w-full text-left border-collapse">
                        <thead>
                          <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                            <th className="px-3 py-2">{t('SKU')}</th>
                            <th className="px-3 py-2">{t('Description')}</th>
                            <th className="px-3 py-2 text-right">{t('Qty')}</th>
                            <th className="px-3 py-2 text-right">{t('Goods Value')}</th>
                            <th className="px-3 py-2 text-right">{t('Allocated Share')}</th>
                            <th className="px-3 py-2 text-right">{t('Landed Total')}</th>
                            <th className="px-3 py-2 text-right">{t('Landed Unit Cost')}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border text-xs">
                          {allocs.map((row, idx) => (
                            <tr key={`${rec.id}-${row.sku ?? idx}`}>
                              <td className="px-3 py-2 font-mono font-semibold text-primary">
                                {row.sku ?? '—'}
                              </td>
                              <td className="px-3 py-2 text-ink">{row.description ?? '—'}</td>
                              <td className="px-3 py-2 text-right tabular-nums">
                                {formatDecimal(row.quantity)}
                              </td>
                              <td className="px-3 py-2 text-right tabular-nums">
                                {formatMoney(row.goods_value, rec.currency)}
                              </td>
                              <td className="px-3 py-2 text-right tabular-nums text-warning">
                                +{formatMoney(row.allocated_cost, rec.currency)}
                              </td>
                              <td className="px-3 py-2 text-right tabular-nums font-medium text-ink">
                                {formatMoney(row.landed_total_cost, rec.currency)}
                              </td>
                              <td className="px-3 py-2 text-right tabular-nums font-semibold text-success">
                                {formatMoney(row.landed_unit_cost, rec.currency)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={t('New YGB Landed Cost')}
        size="xl"
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createLandedCost.mutate();
          }}
          className="space-y-4"
        >
          {formError && <Alert>{formError}</Alert>}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label={t('Customs Declaration No (YGB)')}>
              <Input
                placeholder="YGB-01000/2026/001234"
                value={declNo}
                onChange={(e) => setDeclNo(e.target.value)}
              />
            </Field>
            <Field label={t('Allocation Method')} required>
              <Select
                value={method}
                onChange={(e) => setMethod(e.target.value as AllocationMethod)}
              >
                <option value="by_value">{t('By Value')}</option>
                <option value="by_quantity">{t('By Quantity')}</option>
              </Select>
            </Field>
            <Field label={t('Currency')} required>
              <Input
                required
                maxLength={3}
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
              />
            </Field>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Field label={t('Customs Duty')} required>
              <Input
                required
                className="tabular-nums"
                value={customsDuty}
                onChange={(e) => setCustomsDuty(e.target.value)}
              />
            </Field>
            <Field label={t('Import VAT (Art. 175)')} required>
              <Input
                required
                className="tabular-nums"
                value={importVat}
                onChange={(e) => setImportVat(e.target.value)}
              />
            </Field>
            <Field label={t('Freight Cost')} required>
              <Input
                required
                className="tabular-nums"
                value={freightCost}
                onChange={(e) => setFreightCost(e.target.value)}
              />
            </Field>
            <Field label={t('Broker Fee')} required>
              <Input
                required
                className="tabular-nums"
                value={brokerFee}
                onChange={(e) => setBrokerFee(e.target.value)}
              />
            </Field>
          </div>

          <div className="text-xs text-ink-muted tabular-nums">
            {t('Capitalizable Landed Cost (Duty + Freight + Broker)')}:{' '}
            <strong className="text-ink">{formatMoney(capCostPreview, currency || 'AZN')}</strong>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-ink">{t('Imported Goods Items')}</span>
              <Button
                size="sm"
                onClick={() => {
                  setItems((prev) => [
                    ...prev,
                    { id: nextItemId, sku: '', description: '', quantity: '1', goods_value: '' },
                  ]);
                  setNextItemId((n) => n + 1);
                }}
              >
                <IconPlus size={14} />
                {t('Add Item')}
              </Button>
            </div>

            <div className="space-y-2">
              {items.map((it) => (
                <div key={it.id} className="grid grid-cols-12 gap-2 items-center">
                  <div className="col-span-2">
                    <Input
                      required
                      placeholder="SKU"
                      value={it.sku}
                      onChange={(e) => updateItem(it.id, { sku: e.target.value })}
                    />
                  </div>
                  <div className="col-span-4">
                    <Input
                      required
                      placeholder={t('Description')}
                      value={it.description}
                      onChange={(e) => updateItem(it.id, { description: e.target.value })}
                    />
                  </div>
                  <div className="col-span-2">
                    <Input
                      required
                      className="tabular-nums"
                      placeholder={t('Qty')}
                      value={it.quantity}
                      onChange={(e) => updateItem(it.id, { quantity: e.target.value })}
                    />
                  </div>
                  <div className="col-span-3">
                    <Input
                      required
                      className="tabular-nums"
                      placeholder={t('Goods Value')}
                      value={it.goods_value}
                      onChange={(e) => updateItem(it.id, { goods_value: e.target.value })}
                    />
                  </div>
                  <div className="col-span-1 text-right">
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={items.length === 1}
                      onClick={() => setItems((prev) => prev.filter((x) => x.id !== it.id))}
                    >
                      <IconTrash size={14} />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createLandedCost.isPending}>
              {t('Allocate Landed Cost')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
