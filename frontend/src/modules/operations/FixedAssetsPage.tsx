import {
  IconBuildingFactory2,
  IconChartBar,
  IconPlayerPlay,
  IconPlus,
  IconTrash,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
import { formatMoney, parseDecimalScaled, subDecimals, sumDecimals } from '../../components/money';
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

type FixedAssetOut = components['schemas']['FixedAssetOut'];
type FixedAssetCategory = components['schemas']['FixedAssetCreate']['category'];
type DepreciationRunOut = components['schemas']['DepreciationRunOut'];

const ASSET_CATEGORIES: Array<{ value: FixedAssetCategory; label: string; rate: string }> = [
  { value: 'buildings_7', label: 'Buildings & Structures (7%)', rate: '7%' },
  { value: 'machinery_20', label: 'Machinery & Equipment (20%)', rate: '20%' },
  { value: 'vehicles_25', label: 'Vehicles & Transport (25%)', rate: '25%' },
  { value: 'computers_25', label: 'Computers & High-Tech (25%)', rate: '25%' },
  { value: 'other_10', label: 'Other Fixed Assets (10%)', rate: '10%' },
];

const MONTHS: Array<{ value: number; label: string }> = [
  { value: 1, label: 'January' },
  { value: 2, label: 'February' },
  { value: 3, label: 'March' },
  { value: 4, label: 'April' },
  { value: 5, label: 'May' },
  { value: 6, label: 'June' },
  { value: 7, label: 'July' },
  { value: 8, label: 'August' },
  { value: 9, label: 'September' },
  { value: 10, label: 'October' },
  { value: 11, label: 'November' },
  { value: 12, label: 'December' },
];

function categoryLabel(category: string, t: (key: string) => string): string {
  const found = ASSET_CATEGORIES.find((c) => c.value === category);
  return found ? t(found.label) : category;
}

function formatMarginPct(netProfit: string, revenue: string): string {
  const rev = parseDecimalScaled(revenue);
  if (rev <= 0n) return '—';
  const net = parseDecimalScaled(netProfit);
  const scaled = (net * 10000n) / rev;
  const negative = scaled < 0n;
  const mag = negative ? -scaled : scaled;
  const intPart = mag / 100n;
  const fracPart = (mag % 100n).toString().padStart(2, '0');
  return `${negative ? '-' : ''}${intPart.toString()}.${fracPart}%`;
}

export function FixedAssetsPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const [subTab, setSubTab] = useState<'assets' | 'cost-center-pnl'>('assets');

  const canDraft = permissions.includes('accounting.entry.draft');
  const canPost = permissions.includes('accounting.entry.post');

  return (
    <div className="space-y-5">
      <PageHeader pretitle={t('Accounting')} title={t('Fixed Assets')} />

      <div className="inline-flex flex-wrap rounded-md border border-border bg-surface p-1 gap-1">
        {(
          [
            {
              id: 'assets',
              label: t('Fixed Assets Registry'),
              icon: <IconBuildingFactory2 size={15} />,
            },
            {
              id: 'cost-center-pnl',
              label: t('Cost Center P&L'),
              icon: <IconChartBar size={15} />,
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
              'Select a legal company from the top bar to manage fixed assets and cost center P&L.',
            )}
          />
        </Card>
      ) : subTab === 'assets' ? (
        <FixedAssetsRegistryTab
          activeCompanyId={activeCompanyId}
          canDraft={canDraft}
          canPost={canPost}
        />
      ) : (
        <CostCenterPnlTab activeCompanyId={activeCompanyId} />
      )}
    </div>
  );
}

function FixedAssetsRegistryTab({
  activeCompanyId,
  canDraft,
  canPost,
}: {
  activeCompanyId: string;
  canDraft: boolean;
  canPost: boolean;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const now = new Date();
  const [depYear, setDepYear] = useState(now.getFullYear());
  const [depMonth, setDepMonth] = useState(now.getMonth() + 1);
  const [lastDepRun, setLastDepRun] = useState<DepreciationRunOut | null>(null);
  const [depError, setDepError] = useState('');

  const [createOpen, setCreateOpen] = useState(false);
  const [formError, setFormError] = useState('');
  const [assetCode, setAssetCode] = useState('');
  const [name, setName] = useState('');
  const [category, setCategory] = useState<FixedAssetCategory>('machinery_20');
  const [acqDate, setAcqDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [acqCost, setAcqCost] = useState('');
  const [salvageValue, setSalvageValue] = useState('0');
  const [usefulLifeMonths, setUsefulLifeMonths] = useState('60');
  const [currency, setCurrency] = useState('AZN');

  const confirmDispose = useConfirm<FixedAssetOut>();

  const assetsQ = useQuery({
    queryKey: ['assets', 'list', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/assets', {
        params: { query: { company_id: activeCompanyId } },
      });
      if (error) throw error;
      return data;
    },
  });

  const createAsset = useMutation({
    mutationFn: async () => {
      const parsedLife = Number.parseInt(usefulLifeMonths, 10);
      if (!Number.isFinite(parsedLife) || parsedLife < 1) {
        throw new Error(t('Useful life must be at least 1 month.'));
      }
      const { data, error } = await api.POST('/api/v1/assets', {
        body: {
          company_id: activeCompanyId,
          asset_code: assetCode.trim().toUpperCase(),
          name: name.trim(),
          category,
          acquisition_date: acqDate,
          acquisition_cost: acqCost.trim(),
          salvage_value: salvageValue.trim() || '0',
          useful_life_months: parsedLife,
          currency: currency.trim().toUpperCase() || 'AZN',
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['assets'] });
      setCreateOpen(false);
      toast.success(t('Fixed asset created.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const runDepreciation = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/assets/depreciation-run', {
        body: {
          company_id: activeCompanyId,
          year: depYear,
          month: depMonth,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (res) => {
      setDepError('');
      setLastDepRun(res);
      void qc.invalidateQueries({ queryKey: ['assets'] });
      toast.success(t('Monthly depreciation run posted (Auto-GL triggered).'));
    },
    onError: (err) => {
      const msg = extractErrorMessage(err);
      setDepError(msg);
      toast.error(msg);
    },
  });

  const disposeAsset = useMutation({
    mutationFn: async (assetId: string) => {
      const { data, error } = await api.POST('/api/v1/assets/{asset_id}/dispose', {
        params: { path: { asset_id: assetId } },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      confirmDispose.close();
      void qc.invalidateQueries({ queryKey: ['assets'] });
      toast.success(t('Fixed asset disposed.'));
    },
    onError: (err) => {
      confirmDispose.close();
      toast.error(extractErrorMessage(err));
    },
  });

  const assets = assetsQ.data ?? [];
  const activeAssets = assets.filter((a) => a.status === 'active');
  const displayCurrency = assets[0]?.currency ?? 'AZN';
  const totalAcqCost = sumDecimals(activeAssets.map((a) => a.acquisition_cost));
  const totalIfrsNbv = sumDecimals(activeAssets.map((a) => a.ifrs_nbv));
  const totalTaxNbv = sumDecimals(activeAssets.map((a) => a.tax_nbv));
  const nbvDiff = subDecimals(totalIfrsNbv, totalTaxNbv);

  return (
    <div className="space-y-5">
      {/* KPI summary */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="p-4">
          <div className="text-xs text-ink-muted">{t('Active Assets Cost')}</div>
          <div className="mt-1 text-lg font-semibold tabular-nums text-ink">
            {formatMoney(totalAcqCost, displayCurrency)}
          </div>
          <div className="mt-0.5 text-[11px] text-ink-subtle">
            {activeAssets.length} {t('Active')} · {assets.length - activeAssets.length}{' '}
            {t('Disposed')}
          </div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-ink-muted">{t('IFRS Net Book Value')}</div>
          <div className="mt-1 text-lg font-semibold tabular-nums text-primary">
            {formatMoney(totalIfrsNbv, displayCurrency)}
          </div>
          <div className="mt-0.5 text-[11px] text-ink-subtle">{t('Straight-line depreciation')}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-ink-muted">{t('Tax Art. 114 NBV')}</div>
          <div className="mt-1 text-lg font-semibold tabular-nums text-success">
            {formatMoney(totalTaxNbv, displayCurrency)}
          </div>
          <div className="mt-0.5 text-[11px] text-ink-subtle">
            {t('AZ Tax Code Art. 114 declining balance')}
          </div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-ink-muted">{t('IFRS vs Tax Base Diff')}</div>
          <div className="mt-1 text-lg font-semibold tabular-nums text-ink">
            {formatMoney(nbvDiff, displayCurrency)}
          </div>
          <div className="mt-0.5 text-[11px] text-ink-subtle">
            {t('IAS 12 temporary tax difference')}
          </div>
        </Card>
      </div>

      {/* Monthly Depreciation Run Bar */}
      {canPost && (
        <Card>
          <CardHeader
            title={t('Monthly Depreciation Run (Parallel IFRS + AZ Art. 114)')}
            subtitle={t(
              'Posts monthly IFRS straight-line & AZ Tax Art. 114 depreciation and emits Auto-GL journal accrual.',
            )}
          />
          <div className="p-4 space-y-3">
            {depError && <Alert>{depError}</Alert>}
            <div className="flex flex-wrap items-end gap-3">
              <Field label={t('Year')}>
                <Input
                  type="number"
                  min={2020}
                  max={2040}
                  className="w-28 tabular-nums"
                  value={depYear}
                  onChange={(e) => setDepYear(Number(e.target.value) || now.getFullYear())}
                />
              </Field>
              <Field label={t('Month')}>
                <Select
                  className="w-40"
                  value={depMonth}
                  onChange={(e) => setDepMonth(Number(e.target.value))}
                >
                  {MONTHS.map((m) => (
                    <option key={m.value} value={m.value}>
                      {t(m.label)}
                    </option>
                  ))}
                </Select>
              </Field>
              <Button
                variant="primary"
                disabled={runDepreciation.isPending || activeAssets.length === 0}
                onClick={() => {
                  setDepError('');
                  runDepreciation.mutate();
                }}
              >
                <IconPlayerPlay size={15} />
                {runDepreciation.isPending ? t('Processing…') : t('Run Monthly Depreciation')}
              </Button>
            </div>

            {lastDepRun && (
              <Alert tone="success">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div>
                    <span className="font-semibold">
                      {t('Depreciation posted for')} {lastDepRun.year}-
                      {String(lastDepRun.month).padStart(2, '0')}:
                    </span>{' '}
                    {lastDepRun.assets_depreciated} {t('assets depreciated')} ·{' '}
                    {t('IFRS Depreciation')}:{' '}
                    <span className="font-semibold tabular-nums">
                      {formatMoney(lastDepRun.total_ifrs_depreciation, displayCurrency)}
                    </span>{' '}
                    · {t('Tax Art. 114 Depreciation')}:{' '}
                    <span className="font-semibold tabular-nums">
                      {formatMoney(lastDepRun.total_tax_depreciation, displayCurrency)}
                    </span>
                  </div>
                  <Button size="sm" variant="secondary" onClick={() => setLastDepRun(null)}>
                    {t('Dismiss')}
                  </Button>
                </div>
              </Alert>
            )}
          </div>
        </Card>
      )}

      {/* Assets Table */}
      <Card>
        <CardHeader
          title={t('Fixed Assets Registry')}
          subtitle={t('Parallel IFRS straight-line and AZ Tax Code Art. 114 depreciation ledger.')}
          action={
            canDraft && (
              <Button
                size="sm"
                variant="primary"
                onClick={() => {
                  setFormError('');
                  setAssetCode('');
                  setName('');
                  setCategory('machinery_20');
                  setAcqDate(new Date().toISOString().slice(0, 10));
                  setAcqCost('');
                  setSalvageValue('0');
                  setUsefulLifeMonths('60');
                  setCurrency('AZN');
                  setCreateOpen(true);
                }}
              >
                <IconPlus size={14} />
                {t('New Fixed Asset')}
              </Button>
            )
          }
        />

        {assetsQ.isError && (
          <QueryError
            error={assetsQ.error}
            onRetry={() => void assetsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {assets.length === 0 && !assetsQ.isLoading && !assetsQ.isError ? (
          <EmptyState
            title={t('No fixed assets yet')}
            description={t(
              'Register fixed assets with AZ Tax Code Art. 114 categories to track parallel IFRS and Tax NBV.',
            )}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Asset')}</th>
                  <th className="px-4 py-2.5">{t('Art. 114 Category')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Acquisition Cost')}</th>
                  <th className="px-4 py-2.5 text-right">{t('IFRS NBV')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Tax Art. 114 NBV')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {assets.map((asset) => (
                  <tr key={asset.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3">
                      <div className="font-medium text-ink">{asset.name}</div>
                      <div className="text-xs text-ink-muted font-mono">
                        {asset.asset_code} · {asset.acquisition_date} · {asset.useful_life_months}{' '}
                        {t('mo')}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-xs">
                      <div className="text-ink">{categoryLabel(asset.category, t)}</div>
                      <Badge tone="primary">{asset.tax_rate_percent}%</Badge>
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink">
                      <div>{formatMoney(asset.acquisition_cost, asset.currency)}</div>
                      <div className="text-[11px] text-ink-muted">
                        {t('Salvage')}: {formatMoney(asset.salvage_value, asset.currency)}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      <div className="font-semibold text-primary">
                        {formatMoney(asset.ifrs_nbv, asset.currency)}
                      </div>
                      <div className="text-[11px] text-ink-muted">
                        {t('Accum')}: {formatMoney(asset.ifrs_accum_dep, asset.currency)}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      <div className="font-semibold text-success">
                        {formatMoney(asset.tax_nbv, asset.currency)}
                      </div>
                      <div className="text-[11px] text-ink-muted">
                        {t('Accum')}: {formatMoney(asset.tax_accum_dep, asset.currency)}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={asset.status === 'active' ? 'success' : 'neutral'}>
                        {asset.status === 'active' ? t('Active') : t('Disposed')}
                      </Badge>
                      {asset.disposal_date && (
                        <div className="text-[11px] text-ink-muted mt-0.5 tabular-nums">
                          {asset.disposal_date}
                        </div>
                      )}
                    </td>
                    <td className="px-5 py-3 text-right">
                      {canPost && asset.status === 'active' ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => confirmDispose.ask(asset)}
                        >
                          <IconTrash size={14} />
                          {t('Dispose')}
                        </Button>
                      ) : (
                        <span className="text-xs text-ink-subtle">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Create Fixed Asset Modal */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title={t('New Fixed Asset')}
        size="lg"
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createAsset.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('Asset Code')} required>
              <Input
                required
                placeholder="FA-2026-001"
                value={assetCode}
                onChange={(e) => setAssetCode(e.target.value)}
              />
            </Field>
            <Field label={t('AZ Tax Code Art. 114 Category')} required>
              <Select
                value={category}
                onChange={(e) => setCategory(e.target.value as FixedAssetCategory)}
              >
                {ASSET_CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>
                    {t(c.label)}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label={t('Asset Name')} required>
            <Input
              required
              placeholder={t('CNC Milling Machine / MacBook Pro M4')}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label={t('Acquisition Date')} required>
              <Input
                type="date"
                required
                value={acqDate}
                onChange={(e) => setAcqDate(e.target.value)}
              />
            </Field>
            <Field label={t('Acquisition Cost')} required>
              <Input
                required
                className="tabular-nums"
                placeholder="10000.00"
                value={acqCost}
                onChange={(e) => setAcqCost(e.target.value)}
              />
            </Field>
            <Field label={t('Salvage Value')} required>
              <Input
                required
                className="tabular-nums"
                placeholder="0.00"
                value={salvageValue}
                onChange={(e) => setSalvageValue(e.target.value)}
              />
            </Field>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('Useful Life (Months)')} required>
              <Input
                type="number"
                min={1}
                max={600}
                required
                className="tabular-nums"
                value={usefulLifeMonths}
                onChange={(e) => setUsefulLifeMonths(e.target.value)}
              />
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
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setCreateOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createAsset.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={confirmDispose.target !== null}
        title={t('Dispose Fixed Asset')}
        message={
          confirmDispose.target
            ? `${t('Are you sure you want to dispose')} ${confirmDispose.target.asset_code} (${confirmDispose.target.name})? ${t('Future depreciation runs will exclude this asset.')}`
            : ''
        }
        confirmLabel={t('Dispose')}
        variant="danger"
        loading={disposeAsset.isPending}
        onCancel={confirmDispose.close}
        onConfirm={() => {
          if (confirmDispose.target) disposeAsset.mutate(confirmDispose.target.id);
        }}
      />
    </div>
  );
}

function CostCenterPnlTab({ activeCompanyId }: { activeCompanyId: string }) {
  const { t } = useT();
  const currentYear = new Date().getFullYear();
  const [dateFrom, setDateFrom] = useState(`${currentYear}-01-01`);
  const [dateTo, setDateTo] = useState(`${currentYear}-12-31`);

  const pnlQ = useQuery({
    queryKey: ['accounting', 'cost-center-pnl', activeCompanyId, dateFrom, dateTo],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/accounting/cost-center-pnl', {
        params: {
          query: {
            company_id: activeCompanyId,
            date_from: dateFrom || undefined,
            date_to: dateTo || undefined,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const rows = pnlQ.data?.rows ?? [];
  const currency = pnlQ.data?.currency ?? 'AZN';
  const totalRevenue = sumDecimals(rows.map((r) => r.revenue));
  const totalExpenses = sumDecimals(rows.map((r) => r.expenses));
  const totalNet = sumDecimals(rows.map((r) => r.net_profit));

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title={t('Cost Center P&L')}
          subtitle={t('Profit & Loss performance grouped by analytical Cost Center / Department.')}
          action={
            <div className="flex flex-wrap items-center gap-2">
              <Input
                type="date"
                className="w-36 h-8 text-xs"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                aria-label={t('Date From')}
              />
              <span className="text-xs text-ink-muted">→</span>
              <Input
                type="date"
                className="w-36 h-8 text-xs"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                aria-label={t('Date To')}
              />
            </div>
          }
        />

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 p-4 border-b border-border bg-surface-subtle/40">
          <div>
            <div className="text-xs text-ink-muted">{t('Total Revenue')}</div>
            <div className="mt-1 text-base font-semibold tabular-nums text-success">
              {formatMoney(totalRevenue, currency)}
            </div>
          </div>
          <div>
            <div className="text-xs text-ink-muted">{t('Total Expenses')}</div>
            <div className="mt-1 text-base font-semibold tabular-nums text-danger">
              {formatMoney(totalExpenses, currency)}
            </div>
          </div>
          <div>
            <div className="text-xs text-ink-muted">{t('Net Profit')}</div>
            <div
              className={`mt-1 text-base font-semibold tabular-nums ${
                parseDecimalScaled(totalNet) < 0n ? 'text-danger' : 'text-primary'
              }`}
            >
              {formatMoney(totalNet, currency)}
            </div>
          </div>
        </div>

        {pnlQ.isError && (
          <QueryError
            error={pnlQ.error}
            onRetry={() => void pnlQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {rows.length === 0 && !pnlQ.isLoading && !pnlQ.isError ? (
          <EmptyState
            title={t('No posted P&L activity for this period')}
            description={t(
              'Post journal entries tagged with cost centers to view revenue, expenses, and net profit per cost center.',
            )}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Code')}</th>
                  <th className="px-4 py-2.5">{t('Cost Center')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Revenue')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Expenses')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Net Profit')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Margin %')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {rows.map((row) => {
                  const isNeg = parseDecimalScaled(row.net_profit) < 0n;
                  return (
                    <tr
                      key={row.cost_center_id ?? row.code}
                      className="hover:bg-surface-subtle/60"
                    >
                      <td className="px-5 py-3 font-mono text-xs font-semibold text-primary">
                        {row.code}
                      </td>
                      <td className="px-4 py-3 font-medium text-ink">{row.name}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-success">
                        {formatMoney(row.revenue, currency)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-danger">
                        {formatMoney(row.expenses, currency)}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-semibold tabular-nums ${
                          isNeg ? 'text-danger' : 'text-ink'
                        }`}
                      >
                        {formatMoney(row.net_profit, currency)}
                      </td>
                      <td className="px-5 py-3 text-right tabular-nums text-xs text-ink-muted">
                        {formatMarginPct(row.net_profit, row.revenue)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
