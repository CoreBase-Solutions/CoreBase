import { IconCheck, IconPlus, IconStack2, IconTools, IconTrash } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
import { formatDecimal, formatMoney } from '../../components/money';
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

type WorkOrderOut = components['schemas']['WorkOrderOut'];

interface DraftBomLine {
  id: number;
  component_product_id: string;
  quantity: string;
  unit_cost_estimate: string;
}

export function MrpPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t, formatDateTime } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const [subTab, setSubTab] = useState<'work-orders' | 'boms'>('work-orders');
  const canWrite = permissions.includes('inventory.stock.write');
  const canReadProducts = permissions.includes('inventory.product.read');
  const canReadCostCenters =
    permissions.includes('accounting.entry.read') || permissions.includes('accounting.setup.read');

  // Modals
  const [bomModalOpen, setBomModalOpen] = useState(false);
  const [woModalOpen, setWoModalOpen] = useState(false);
  const [formError, setFormError] = useState('');
  const [completedBanner, setCompletedBanner] = useState<WorkOrderOut | null>(null);
  const confirmComplete = useConfirm<WorkOrderOut>();

  // BOM form
  const [bomCode, setBomCode] = useState('');
  const [bomName, setBomName] = useState('');
  const [finishedProductId, setFinishedProductId] = useState('');
  const [outputQty, setOutputQty] = useState('1');
  const [nextLineId, setNextLineId] = useState(2);
  const [bomLines, setBomLines] = useState<DraftBomLine[]>([
    { id: 1, component_product_id: '', quantity: '1', unit_cost_estimate: '0' },
  ]);

  // Work Order form
  const [woBomId, setWoBomId] = useState('');
  const [woWarehouseId, setWoWarehouseId] = useState('');
  const [woCostCenterId, setWoCostCenterId] = useState('');
  const [woPlannedQty, setWoPlannedQty] = useState('1');

  const productsQ = useQuery({
    queryKey: ['inventory', 'products', 'lookup'],
    enabled: canReadProducts,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/inventory/products', {
        params: { query: { limit: 100 } },
      });
      if (error) throw error;
      return data.items;
    },
  });

  const warehousesQ = useQuery({
    queryKey: ['inventory', 'warehouses'],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/inventory/warehouses');
      if (error) throw error;
      return data;
    },
  });

  const costCentersQ = useQuery({
    queryKey: ['accounting', 'cost-centers', activeCompanyId],
    enabled: Boolean(activeCompanyId && canReadCostCenters),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/accounting/cost-centers', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (error) throw error;
      return data;
    },
  });

  const bomsQ = useQuery({
    queryKey: ['mrp', 'boms', activeCompanyId],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/mrp/boms', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (error) throw error;
      return data;
    },
  });

  const workOrdersQ = useQuery({
    queryKey: ['mrp', 'work-orders', activeCompanyId],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/mrp/work-orders', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (error) throw error;
      return data;
    },
  });

  const createBom = useMutation({
    mutationFn: async () => {
      const validLines = bomLines.filter((l) => l.component_product_id);
      if (validLines.length === 0) {
        throw new Error(t('Add at least one component line to the BOM.'));
      }
      const { data, error } = await api.POST('/api/v1/mrp/boms', {
        body: {
          company_id: activeCompanyId!,
          code: bomCode.trim().toUpperCase(),
          name: bomName.trim(),
          finished_product_id: finishedProductId,
          output_quantity: outputQty.trim() || '1',
          lines: validLines.map((l) => ({
            component_product_id: l.component_product_id,
            quantity: l.quantity.trim() || '1',
            unit_cost_estimate: l.unit_cost_estimate.trim() || '0',
          })),
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      setBomModalOpen(false);
      void qc.invalidateQueries({ queryKey: ['mrp', 'boms'] });
      toast.success(t('Bill of Materials created.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const createWorkOrder = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/mrp/work-orders', {
        body: {
          company_id: activeCompanyId!,
          bom_id: woBomId,
          warehouse_id: woWarehouseId,
          cost_center_id: woCostCenterId || null,
          planned_quantity: woPlannedQty.trim(),
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      setWoModalOpen(false);
      void qc.invalidateQueries({ queryKey: ['mrp', 'work-orders'] });
      toast.success(t('Work order created.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const completeWorkOrder = useMutation({
    mutationFn: async (woId: string) => {
      const { data, error } = await api.POST('/api/v1/mrp/work-orders/{wo_id}/complete', {
        params: { path: { wo_id: woId } },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (completed) => {
      confirmComplete.close();
      setCompletedBanner(completed);
      void qc.invalidateQueries({ queryKey: ['mrp', 'work-orders'] });
      void qc.invalidateQueries({ queryKey: ['inventory'] });
      toast.success(t('Work order completed: components consumed & finished goods received.'));
    },
    onError: (err) => {
      confirmComplete.close();
      toast.error(extractErrorMessage(err));
    },
  });

  if (!activeCompanyId) {
    return (
      <div className="space-y-5">
        <PageHeader pretitle={t('Inventory')} title={t('Production (MRP)')} />
        <Card>
          <EmptyState
            title={t('No company selected')}
            description={t(
              'Select a legal company from the top bar to manage Bills of Materials and production work orders.',
            )}
          />
        </Card>
      </div>
    );
  }

  const products = productsQ.data ?? [];
  const allWarehouses = warehousesQ.data ?? [];
  const companyWarehouses = allWarehouses.filter((w) => w.company_id === activeCompanyId);
  const whOptions = companyWarehouses.length > 0 ? companyWarehouses : allWarehouses;
  const costCenters = costCentersQ.data ?? [];
  const boms = bomsQ.data ?? [];
  const workOrders = workOrdersQ.data ?? [];

  const prodById = new Map(products.map((p) => [p.id, p]));
  const whById = new Map(allWarehouses.map((w) => [w.id, w]));
  const bomById = new Map(boms.map((b) => [b.id, b]));
  const ccById = new Map(costCenters.map((c) => [c.id, c]));

  return (
    <div className="space-y-5">
      <PageHeader pretitle={t('Inventory')} title={t('Production (MRP)')} />

      <div className="inline-flex flex-wrap rounded-md border border-border bg-surface p-1 gap-1">
        {(
          [
            { id: 'work-orders', label: t('Work Orders'), icon: <IconTools size={15} /> },
            {
              id: 'boms',
              label: t('Bills of Materials (BOM)'),
              icon: <IconStack2 size={15} />,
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

      {completedBanner && (
        <Alert tone="success">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div>
              <strong>{completedBanner.order_number}</strong> {t('completed')} ·{' '}
              {t('Produced Qty')}:{' '}
              <strong className="tabular-nums">
                {formatDecimal(completedBanner.produced_quantity)}
              </strong>{' '}
              · {t('Consumed Material Cost')}:{' '}
              <strong className="tabular-nums">
                {formatMoney(completedBanner.total_material_cost, 'AZN')}
              </strong>{' '}
              · {t('Unit Production Cost')}:{' '}
              <strong className="tabular-nums">
                {formatMoney(completedBanner.unit_production_cost, 'AZN')}
              </strong>
            </div>
            <Button size="sm" variant="secondary" onClick={() => setCompletedBanner(null)}>
              {t('Dismiss')}
            </Button>
          </div>
        </Alert>
      )}

      {subTab === 'work-orders' ? (
        <Card>
          <CardHeader
            title={t('Production Work Orders')}
            subtitle={t(
              'Complete a work order to consume BOM raw materials from inventory and receive finished goods at calculated unit production cost.',
            )}
            action={
              canWrite && (
                <Button
                  size="sm"
                  variant="primary"
                  disabled={boms.length === 0}
                  onClick={() => {
                    setFormError('');
                    setWoBomId(boms[0]?.id ?? '');
                    setWoWarehouseId(whOptions[0]?.id ?? '');
                    setWoCostCenterId('');
                    setWoPlannedQty('1');
                    setWoModalOpen(true);
                  }}
                >
                  <IconPlus size={14} />
                  {t('New Work Order')}
                </Button>
              )
            }
          />

          {workOrdersQ.isError && (
            <QueryError
              error={workOrdersQ.error}
              onRetry={() => void workOrdersQ.refetch()}
              retryLabel={t('Retry')}
            />
          )}

          {workOrders.length === 0 && !workOrdersQ.isLoading && !workOrdersQ.isError ? (
            <EmptyState
              title={t('No work orders yet')}
              description={t(
                'Create a Bill of Materials first, then schedule a Work Order to manufacture finished goods.',
              )}
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                    <th className="px-5 py-2.5">{t('Order #')}</th>
                    <th className="px-4 py-2.5">{t('BOM / Finished Good')}</th>
                    <th className="px-4 py-2.5">{t('Warehouse / Cost Center')}</th>
                    <th className="px-4 py-2.5 text-right">{t('Planned / Produced')}</th>
                    <th className="px-4 py-2.5 text-right">{t('Material Cost')}</th>
                    <th className="px-4 py-2.5 text-right">{t('Unit Production Cost')}</th>
                    <th className="px-4 py-2.5">{t('Status')}</th>
                    <th className="px-5 py-2.5 text-right">{t('Actions')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-sm">
                  {workOrders.map((wo) => {
                    const bom = bomById.get(wo.bom_id);
                    const finProd = bom ? prodById.get(bom.finished_product_id) : undefined;
                    const wh = whById.get(wo.warehouse_id);
                    const cc = wo.cost_center_id ? ccById.get(wo.cost_center_id) : undefined;
                    const isCompleted = wo.status === 'completed';
                    return (
                      <tr key={wo.id} className="hover:bg-surface-subtle/60">
                        <td className="px-5 py-3">
                          <div className="font-mono text-xs font-semibold text-primary">
                            {wo.order_number}
                          </div>
                          <div className="text-[11px] text-ink-muted tabular-nums">
                            {formatDateTime(wo.created_at)}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-xs">
                          <div className="font-medium text-ink">
                            {bom ? `${bom.code} · ${bom.name}` : wo.bom_id}
                          </div>
                          {finProd && (
                            <div className="text-ink-muted">
                              {finProd.sku} · {finProd.name}
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3 text-xs">
                          <div className="text-ink">{wh ? wh.name : wo.warehouse_id}</div>
                          <div className="text-ink-muted">
                            {cc ? `${cc.code} · ${cc.name}` : '—'}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums text-xs">
                          <div className="text-ink">{formatDecimal(wo.planned_quantity)}</div>
                          <div className="text-success font-medium">
                            {formatDecimal(wo.produced_quantity)}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums font-medium text-ink">
                          {formatMoney(wo.total_material_cost, 'AZN')}
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums font-semibold text-primary">
                          {formatMoney(wo.unit_production_cost, 'AZN')}
                        </td>
                        <td className="px-4 py-3">
                          <Badge tone={isCompleted ? 'success' : 'warning'}>
                            {isCompleted ? t('Completed') : t('Planned')}
                          </Badge>
                        </td>
                        <td className="px-5 py-3 text-right">
                          {canWrite && !isCompleted ? (
                            <Button
                              size="sm"
                              variant="primary"
                              onClick={() => confirmComplete.ask(wo)}
                            >
                              <IconCheck size={14} />
                              {t('Complete Work Order')}
                            </Button>
                          ) : (
                            <span className="text-xs text-ink-subtle">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ) : (
        <Card>
          <CardHeader
            title={t('Bills of Materials (BOM)')}
            subtitle={t('Define finished goods recipes and raw material component quantities.')}
            action={
              canWrite && (
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => {
                    setFormError('');
                    setBomCode('');
                    setBomName('');
                    setFinishedProductId(products[0]?.id ?? '');
                    setOutputQty('1');
                    setBomLines([
                      {
                        id: 1,
                        component_product_id: products[1]?.id ?? products[0]?.id ?? '',
                        quantity: '1',
                        unit_cost_estimate: '0',
                      },
                    ]);
                    setNextLineId(2);
                    setBomModalOpen(true);
                  }}
                >
                  <IconPlus size={14} />
                  {t('New BOM')}
                </Button>
              )
            }
          />

          {bomsQ.isError && (
            <QueryError
              error={bomsQ.error}
              onRetry={() => void bomsQ.refetch()}
              retryLabel={t('Retry')}
            />
          )}

          {boms.length === 0 && !bomsQ.isLoading && !bomsQ.isError ? (
            <EmptyState
              title={t('No Bills of Materials yet')}
              description={t(
                'Create a BOM specifying the finished product and its raw material components.',
              )}
            />
          ) : (
            <div className="divide-y divide-border">
              {boms.map((bom) => {
                const finProd = prodById.get(bom.finished_product_id);
                const compLines = bom.lines ?? [];
                return (
                  <div key={bom.id} className="p-4 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-primary">
                            {bom.code}
                          </span>
                          <span className="text-sm font-semibold text-ink">{bom.name}</span>
                          <Badge tone={bom.is_active ? 'success' : 'neutral'}>
                            {bom.is_active ? t('Active') : t('Inactive')}
                          </Badge>
                        </div>
                        <div className="text-xs text-ink-muted mt-0.5">
                          {t('Finished Product')}:{' '}
                          <strong className="text-ink">
                            {finProd ? `${finProd.sku} · ${finProd.name}` : bom.finished_product_id}
                          </strong>{' '}
                          · {t('Output Qty')}:{' '}
                          <strong className="tabular-nums">{formatDecimal(bom.output_quantity)}</strong>
                        </div>
                      </div>
                    </div>

                    {compLines.length > 0 && (
                      <div className="rounded-md border border-border overflow-x-auto">
                        <table className="w-full text-left border-collapse text-xs">
                          <thead>
                            <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                              <th className="px-3 py-1.5">{t('Component')}</th>
                              <th className="px-3 py-1.5 text-right">{t('Quantity')}</th>
                              <th className="px-3 py-1.5 text-right">{t('Est. Unit Cost')}</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border">
                            {compLines.map((ln) => {
                              const comp = prodById.get(ln.component_product_id);
                              return (
                                <tr key={ln.id}>
                                  <td className="px-3 py-1.5 text-ink">
                                    {comp
                                      ? `${comp.sku} · ${comp.name}`
                                      : ln.component_product_id}
                                  </td>
                                  <td className="px-3 py-1.5 text-right tabular-nums">
                                    {formatDecimal(ln.quantity)}
                                  </td>
                                  <td className="px-3 py-1.5 text-right tabular-nums text-ink-muted">
                                    {formatMoney(ln.unit_cost_estimate, 'AZN')}
                                  </td>
                                </tr>
                              );
                            })}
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
      )}

      {/* Create BOM Modal */}
      <Modal open={bomModalOpen} onClose={() => setBomModalOpen(false)} title={t('New BOM')} size="lg">
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createBom.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('BOM Code')} required>
              <Input
                required
                placeholder="BOM-DESK-01"
                value={bomCode}
                onChange={(e) => setBomCode(e.target.value)}
              />
            </Field>
            <Field label={t('Name')} required>
              <Input
                required
                placeholder={t('Office Desk Assembly')}
                value={bomName}
                onChange={(e) => setBomName(e.target.value)}
              />
            </Field>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2">
              <Field label={t('Finished Product')} required>
                <Select
                  required
                  value={finishedProductId}
                  onChange={(e) => setFinishedProductId(e.target.value)}
                >
                  <option value="">— {t('Select product')} —</option>
                  {products.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.sku} · {p.name}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
            <Field label={t('Output Qty')} required>
              <Input
                required
                className="tabular-nums"
                value={outputQty}
                onChange={(e) => setOutputQty(e.target.value)}
              />
            </Field>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-ink">{t('Components')}</span>
              <Button
                size="sm"
                onClick={() => {
                  setBomLines((prev) => [
                    ...prev,
                    { id: nextLineId, component_product_id: '', quantity: '1', unit_cost_estimate: '0' },
                  ]);
                  setNextLineId((n) => n + 1);
                }}
              >
                <IconPlus size={14} />
                {t('Add Component')}
              </Button>
            </div>
            <div className="space-y-2">
              {bomLines.map((ln) => (
                <div key={ln.id} className="grid grid-cols-12 gap-2 items-center">
                  <div className="col-span-6">
                    <Select
                      required
                      value={ln.component_product_id}
                      onChange={(e) =>
                        setBomLines((prev) =>
                          prev.map((x) =>
                            x.id === ln.id ? { ...x, component_product_id: e.target.value } : x,
                          ),
                        )
                      }
                    >
                      <option value="">— {t('Select component')} —</option>
                      {products.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.sku} · {p.name}
                        </option>
                      ))}
                    </Select>
                  </div>
                  <div className="col-span-2">
                    <Input
                      required
                      className="tabular-nums"
                      placeholder={t('Qty')}
                      value={ln.quantity}
                      onChange={(e) =>
                        setBomLines((prev) =>
                          prev.map((x) => (x.id === ln.id ? { ...x, quantity: e.target.value } : x)),
                        )
                      }
                    />
                  </div>
                  <div className="col-span-3">
                    <Input
                      className="tabular-nums"
                      placeholder={t('Est. Unit Cost')}
                      value={ln.unit_cost_estimate}
                      onChange={(e) =>
                        setBomLines((prev) =>
                          prev.map((x) =>
                            x.id === ln.id ? { ...x, unit_cost_estimate: e.target.value } : x,
                          ),
                        )
                      }
                    />
                  </div>
                  <div className="col-span-1 text-right">
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={bomLines.length === 1}
                      onClick={() => setBomLines((prev) => prev.filter((x) => x.id !== ln.id))}
                    >
                      <IconTrash size={14} />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setBomModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createBom.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Create Work Order Modal */}
      <Modal
        open={woModalOpen}
        onClose={() => setWoModalOpen(false)}
        title={t('New Work Order')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createWorkOrder.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <Field label={t('Bill of Materials (BOM)')} required>
            <Select required value={woBomId} onChange={(e) => setWoBomId(e.target.value)}>
              <option value="">— {t('Select BOM')} —</option>
              {boms.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t('Warehouse')} required>
            <Select
              required
              value={woWarehouseId}
              onChange={(e) => setWoWarehouseId(e.target.value)}
            >
              <option value="">— {t('Select warehouse')} —</option>
              {whOptions.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} · {w.name}
                </option>
              ))}
            </Select>
          </Field>
          {costCenters.length > 0 && (
            <Field label={t('Cost Center (optional)')}>
              <Select
                value={woCostCenterId}
                onChange={(e) => setWoCostCenterId(e.target.value)}
              >
                <option value="">— {t('None')} —</option>
                {costCenters.map((cc) => (
                  <option key={cc.id} value={cc.id}>
                    {cc.code} · {cc.name}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          <Field label={t('Planned Quantity')} required>
            <Input
              required
              className="tabular-nums"
              value={woPlannedQty}
              onChange={(e) => setWoPlannedQty(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setWoModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createWorkOrder.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={confirmComplete.target !== null}
        title={t('Complete Work Order')}
        message={
          confirmComplete.target
            ? `${t('Complete work order')} ${confirmComplete.target.order_number}? ${t('BOM components will be consumed from inventory and finished goods will be received at calculated unit production cost.')}`
            : ''
        }
        confirmLabel={t('Complete Work Order')}
        variant="primary"
        loading={completeWorkOrder.isPending}
        onCancel={confirmComplete.close}
        onConfirm={() => {
          if (confirmComplete.target) completeWorkOrder.mutate(confirmComplete.target.id);
        }}
      />
    </div>
  );
}
