import {
  IconAdjustments,
  IconArrowDownLeft,
  IconArrowUpRight,
  IconArrowsExchange,
  IconClipboardCheck,
  IconFileSpreadsheet,
  IconSearch,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { useCompanies } from '../../api/queries';
import type { components } from '../../api/schema';
import { formatDecimal, formatMoney } from '../../components/money';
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
  Pagination,
  QueryError,
  Select,
} from '../../components/ui';
import { useDebouncedValue } from '../../components/useDebouncedValue';
import { useT } from '../../i18n';

type StockBalanceOut = components['schemas']['StockBalanceOut'];
const PAGE_SIZE = 25;

export function StockPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('inventory.stock.write');

  const [warehouseFilter, setWarehouseFilter] = useState('');
  const [search, setSearch] = useState('');
  const debouncedSearch = useDebouncedValue(search, 300);
  const [offset, setOffset] = useState(0);
  const [moveMode, setMoveMode] = useState<'receipt' | 'shipment' | 'transfer' | null>(null);
  const [countRow, setCountRow] = useState<StockBalanceOut | null>(null);
  const [reorderRow, setReorderRow] = useState<StockBalanceOut | null>(null);
  const [error, setError] = useState('');

  const [whId, setWhId] = useState('');
  const [toWhId, setToWhId] = useState('');
  const [productId, setProductId] = useState('');
  const [qty, setQty] = useState('1');
  const [unitCost, setUnitCost] = useState('');
  const [notes, setNotes] = useState('');
  const [idemKey, setIdemKey] = useState('');

  const [countedQty, setCountedQty] = useState('');
  const [countReason, setCountReason] = useState('Cycle count');
  const [countIdemKey, setCountIdemKey] = useState('');
  const [minQty, setMinQty] = useState('');

  const warehousesQ = useQuery({
    queryKey: ['inventory', 'warehouses'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/warehouses');
      if (err) throw err;
      return data;
    },
  });

  const productsQ = useQuery({
    queryKey: ['inventory', 'products', 'lookup'],
    enabled: permissions.includes('inventory.product.read'),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/products', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const companiesQ = useCompanies(permissions.includes('core.company.read'));
  const activeCompany = (companiesQ.data ?? []).find((c) => c.id === activeCompanyId);

  const valuationQ = useQuery({
    queryKey: ['inventory', 'valuation', activeCompanyId, warehouseFilter],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/valuation', {
        params: {
          query: {
            company_id: activeCompanyId!,
            warehouse_id: warehouseFilter || undefined,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const balancesQ = useQuery({
    queryKey: ['inventory', 'balances', warehouseFilter, debouncedSearch, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/balances', {
        params: {
          query: {
            warehouse_id: warehouseFilter || undefined,
            search: debouncedSearch.trim() || undefined,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const submitMove = useMutation({
    mutationFn: async () => {
      if (moveMode === 'transfer') {
        const { data, error: err } = await api.POST('/api/v1/inventory/transfers', {
          body: {
            from_warehouse_id: whId,
            to_warehouse_id: toWhId,
            notes: notes.trim() || null,
            idempotency_key: idemKey,
            lines: [{ product_id: productId, quantity: qty.trim() }],
          },
        });
        if (err) throw err;
        return data;
      }
      const path =
        moveMode === 'shipment' ? '/api/v1/inventory/shipments' : '/api/v1/inventory/receipts';
      const { data, error: err } = await api.POST(path, {
        body: {
          warehouse_id: whId,
          notes: notes.trim() || null,
          idempotency_key: idemKey,
          lines: [
            {
              product_id: productId,
              quantity: qty.trim(),
              ...(moveMode === 'receipt' ? { unit_cost: unitCost.trim() || null } : {}),
            },
          ],
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['inventory'] });
      setMoveMode(null);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const submitCount = useMutation({
    mutationFn: async () => {
      if (!countRow) throw new Error('Select a stock row.');
      const { data, error: err } = await api.POST('/api/v1/inventory/stock-counts', {
        body: {
          warehouse_id: countRow.warehouse_id,
          product_id: countRow.product_id,
          counted_quantity: countedQty.trim(),
          expected_movement_count: countRow.movement_count,
          reason: countReason.trim() || 'Cycle count',
          idempotency_key: countIdemKey,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['inventory'] });
      setCountRow(null);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const submitReorder = useMutation({
    mutationFn: async () => {
      if (!reorderRow) throw new Error('Select a stock row.');
      const { data, error: err } = await api.PUT('/api/v1/inventory/reorder-points', {
        body: {
          warehouse_id: reorderRow.warehouse_id,
          product_id: reorderRow.product_id,
          min_quantity: minQty.trim(),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['inventory'] });
      setReorderRow(null);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const warehouses = warehousesQ.data ?? [];
  const whNames = new Map(warehouses.map((w) => [w.id, `${w.code} · ${w.name}`]));
  const products = productsQ.data ?? [];
  const items = balancesQ.data?.items ?? [];
  const total = balancesQ.data?.total ?? 0;
  const currency = valuationQ.data?.currency ?? activeCompany?.currency ?? 'AZN';

  function openMove(mode: 'receipt' | 'shipment' | 'transfer') {
    setError('');
    setWhId(warehouses[0]?.id ?? '');
    setToWhId(warehouses[1]?.id ?? warehouses[0]?.id ?? '');
    setProductId(products[0]?.id ?? '');
    setQty('1');
    setUnitCost('');
    setNotes('');
    setIdemKey(`${mode}-${crypto.randomUUID()}`);
    setMoveMode(mode);
  }

  return (
    <div>
      <PageHeader
        pretitle={t('Inventory')}
        title={t('Stock')}
        actions={
          <>
            <a
              href={`/api/v1/exports/stock.xlsx${warehouseFilter ? `?warehouse_id=${encodeURIComponent(warehouseFilter)}` : ''}`}
              download
              className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
            >
              <IconFileSpreadsheet size={15} />
              {t('Export Excel')}
            </a>
            {canWrite && (
              <>
                <Button onClick={() => openMove('transfer')}>
                  <IconArrowsExchange size={15} />
                  Transfer
                </Button>
                <Button onClick={() => openMove('shipment')}>
                  <IconArrowUpRight size={15} />
                  Ship
                </Button>
                <Button variant="primary" onClick={() => openMove('receipt')}>
                  <IconArrowDownLeft size={15} />
                  Receive
                </Button>
              </>
            )}
          </>
        }
      />

      {activeCompanyId && (
        <Card className="mb-4">
          <CardHeader
            title={t('Inventory Valuation')}
            subtitle={warehouseFilter ? (whNames.get(warehouseFilter) ?? '') : t('All warehouses')}
            action={<Badge tone="primary">{currency}</Badge>}
          />
          {valuationQ.isError ? (
            <QueryError
              error={valuationQ.error}
              onRetry={() => void valuationQ.refetch()}
              retryLabel={t('Retry')}
            />
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-border">
              <div className="px-5 py-3.5">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  {t('Total Quantity')}
                </div>
                <div className="mt-1 text-lg font-semibold tabular-nums text-ink">
                  {valuationQ.isLoading ? '—' : formatDecimal(valuationQ.data?.total_quantity)}
                </div>
              </div>
              <div className="px-5 py-3.5">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  {t('Total Value')}
                </div>
                <div className="mt-1 text-lg font-semibold tabular-nums text-ink">
                  {valuationQ.isLoading ? '—' : formatMoney(valuationQ.data?.total_value, currency)}
                </div>
              </div>
              <div className="px-5 py-3.5">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  {t('Valued Positions')}
                </div>
                <div className="mt-1 text-lg font-semibold tabular-nums text-ink">
                  {valuationQ.isLoading ? '—' : (valuationQ.data?.rows.length ?? 0)}
                </div>
              </div>
            </div>
          )}
        </Card>
      )}

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-border">
          <div className="w-full sm:w-56">
            <Select
              className="h-8 text-xs"
              value={warehouseFilter}
              onChange={(e) => {
                setWarehouseFilter(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">All warehouses</option>
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} · {w.name}
                </option>
              ))}
            </Select>
          </div>

          <div className="relative w-full sm:w-64">
            <IconSearch
              size={15}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-subtle"
            />
            <Input
              className="pl-8 h-8 text-xs"
              placeholder={`${t('Search')} SKU / name…`}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setOffset(0);
              }}
            />
          </div>
        </div>

        {balancesQ.isError && (
          <QueryError
            error={balancesQ.error}
            onRetry={() => void balancesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !balancesQ.isLoading && !balancesQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">SKU</th>
                  <th className="px-4 py-2.5">{t('Product')}</th>
                  <th className="px-4 py-2.5">{t('Warehouse')}</th>
                  <th className="px-4 py-2.5">{t('Valuation Method')}</th>
                  <th className="px-4 py-2.5 text-right">{t('On Hand')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Unit Cost')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Total Value')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Min Stock')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  {canWrite && <th className="px-4 py-2.5 text-right">{t('Actions')}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((row) => (
                  <tr key={`${row.warehouse_id}-${row.product_id}`} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-mono text-xs text-ink">{row.sku}</td>
                    <td className="px-4 py-3 font-medium text-ink">{row.product_name}</td>
                    <td className="px-4 py-3 text-ink-muted">
                      {whNames.get(row.warehouse_id) ?? row.warehouse_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone="neutral">{row.valuation_method.toUpperCase()}</Badge>
                    </td>
                    <td className="px-4 py-3 text-right font-medium tabular-nums text-ink">
                      {formatDecimal(row.quantity_on_hand)} {row.unit}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                      {row.avg_unit_cost !== null && row.avg_unit_cost !== undefined
                        ? formatMoney(row.avg_unit_cost, currency)
                        : '—'}
                    </td>
                    <td className="px-4 py-3 text-right font-medium tabular-nums text-ink">
                      {row.total_value !== null && row.total_value !== undefined
                        ? formatMoney(row.total_value, currency)
                        : '—'}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                      {row.min_quantity !== null ? formatDecimal(row.min_quantity) : '—'}
                    </td>
                    <td className="px-4 py-3">
                      {row.below_reorder ? (
                        <Badge tone="danger">Low stock</Badge>
                      ) : (
                        <Badge tone="success">OK</Badge>
                      )}
                    </td>
                    {canWrite && (
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex gap-1.5">
                          <Button
                            size="sm"
                            onClick={() => {
                              setError('');
                              setCountedQty(row.quantity_on_hand ?? '0');
                              setCountReason('Cycle count');
                              setCountIdemKey(`cnt-${crypto.randomUUID()}`);
                              setCountRow(row);
                            }}
                          >
                            <IconClipboardCheck size={14} />
                            Count
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setError('');
                              setMinQty(row.min_quantity ?? '0');
                              setReorderRow(row);
                            }}
                            title="Set reorder point"
                          >
                            <IconAdjustments size={14} />
                          </Button>
                        </div>
                      </td>
                    )}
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

      <Modal
        open={moveMode !== null}
        onClose={() => setMoveMode(null)}
        title={
          moveMode === 'receipt'
            ? 'Receive Stock'
            : moveMode === 'shipment'
              ? 'Ship Stock'
              : 'Transfer Stock'
        }
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            submitMove.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={moveMode === 'transfer' ? 'From warehouse' : 'Warehouse'} required>
            <Select required value={whId} onChange={(e) => setWhId(e.target.value)}>
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} · {w.name}
                </option>
              ))}
            </Select>
          </Field>
          {moveMode === 'transfer' && (
            <Field label="To warehouse" required>
              <Select required value={toWhId} onChange={(e) => setToWhId(e.target.value)}>
                {warehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.code} · {w.name}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          <Field label="Product" required>
            <Select required value={productId} onChange={(e) => setProductId(e.target.value)}>
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} · {p.name} ({p.unit})
                </option>
              ))}
            </Select>
          </Field>
          <div className={moveMode === 'receipt' ? 'grid grid-cols-2 gap-3' : undefined}>
            <Field label={t('Quantity')} required>
              <Input
                required
                className="tabular-nums"
                value={qty}
                onChange={(e) => setQty(e.target.value)}
              />
            </Field>
            {moveMode === 'receipt' && (
              <Field label={`${t('Unit Cost')} (${currency})`}>
                <Input
                  className="tabular-nums"
                  placeholder="0.00"
                  value={unitCost}
                  onChange={(e) => setUnitCost(e.target.value)}
                />
              </Field>
            )}
          </div>
          <Field label={t('Notes')}>
            <Input value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setMoveMode(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={submitMove.isPending}>
              {t('Save')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={countRow !== null}
        onClose={() => setCountRow(null)}
        title={`Stock Count · ${countRow?.sku ?? ''}`}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            submitCount.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <p className="text-xs text-ink-muted">
            Current on-hand: <strong className="text-ink tabular-nums">{countRow?.quantity_on_hand}</strong>{' '}
            {countRow?.unit}. Protected by optimistic movement-counter check (#{countRow?.movement_count}).
          </p>
          <Field label="Counted quantity" required>
            <Input
              required
              className="tabular-nums"
              value={countedQty}
              onChange={(e) => setCountedQty(e.target.value)}
            />
          </Field>
          <Field label="Reason" required>
            <Input required value={countReason} onChange={(e) => setCountReason(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setCountRow(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={submitCount.isPending}>
              Apply Count
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={reorderRow !== null}
        onClose={() => setReorderRow(null)}
        title={`Reorder Point · ${reorderRow?.sku ?? ''}`}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            submitReorder.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={`Minimum stock (${reorderRow?.unit ?? ''})`} required>
            <Input
              required
              className="tabular-nums"
              value={minQty}
              onChange={(e) => setMinQty(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setReorderRow(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={submitReorder.isPending}>
              {t('Save')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
