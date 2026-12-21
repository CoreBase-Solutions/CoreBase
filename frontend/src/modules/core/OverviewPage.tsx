import {
  IconAlertTriangle,
  IconArrowRight,
  IconBuilding,
  IconBuildingBank,
  IconBuildingFactory2,
  IconCashBanknote,
  IconCashRegister,
  IconCheck,
  IconChecklist,
  IconClock,
  IconClockDollar,
  IconFileInvoice,
  IconInfoCircle,
  IconLayoutDashboard,
  IconPackage,
  IconReportMoney,
  IconSparkles,
  IconTruck,
  IconUsers,
  IconWallet,
} from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { api } from '../../api/client';
import { DonutGauge, GroupedBarChart, HorizontalProgressBars } from '../../components/charts';
import { formatMoney } from '../../components/money';
import {
  Badge,
  Button,
  Card,
  CardHeader,
  PageHeader,
  QueryError,
  StatCard,
} from '../../components/ui';
import { useT } from '../../i18n';

interface OverviewPageProps {
  permissions: string[];
  activeCompanyId: string | null;
  onNavigate: (moduleId: string, tabId: string) => void;
}

interface QuickActionTile {
  key: string;
  title: string;
  subtitle: string;
  icon: ReactNode;
  tone: 'primary' | 'success' | 'warning' | 'neutral';
  moduleId: string;
  tabId: string;
  visible: boolean;
}

const TILE_ICON_BG: Record<QuickActionTile['tone'], string> = {
  primary: 'bg-primary-soft text-primary border-primary/15',
  success: 'bg-success-soft text-success border-success/15',
  warning: 'bg-warning-soft text-warning border-warning/15',
  neutral: 'bg-surface-subtle text-ink border-border',
};

function compactAmount(raw: string): string {
  const num = Number(raw);
  if (!Number.isFinite(num)) return raw;
  const abs = Math.abs(num);
  if (abs >= 1_000_000) return `${(num / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${(num / 1_000).toFixed(1)}k`;
  return num.toFixed(0);
}

export function OverviewPage({ permissions, activeCompanyId, onNavigate }: OverviewPageProps) {
  const { t } = useT();
  const canReadCompanies = permissions.includes('core.company.read');
  const canReadParties = permissions.includes('core.party.read');
  const canReadInvoicing = permissions.includes('invoicing.invoice.read');
  const canReadApprovals = permissions.includes('core.approval.read');
  const canReadInventory = permissions.includes('inventory.stock.read');
  const canReadAccounting = permissions.includes('accounting.entry.read');

  const companiesQ = useQuery({
    queryKey: ['companies', 'count'],
    enabled: canReadCompanies,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/companies', { params: { query: { limit: 1 } } });
      if (error) throw error;
      return data.total;
    },
  });

  const customersQ = useQuery({
    queryKey: ['parties', 'customers-count'],
    enabled: canReadParties,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/parties', {
        params: { query: { is_customer: true, limit: 1 } },
      });
      if (error) throw error;
      return data.total;
    },
  });

  const vendorsQ = useQuery({
    queryKey: ['parties', 'vendors-count'],
    enabled: canReadParties,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/parties', {
        params: { query: { is_vendor: true, limit: 1 } },
      });
      if (error) throw error;
      return data.total;
    },
  });

  const invoicingSummaryQ = useQuery({
    queryKey: ['invoicing', 'summary'],
    enabled: canReadInvoicing,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/invoicing/summary');
      if (error) throw error;
      return data;
    },
  });

  const pendingApprovalsQ = useQuery({
    queryKey: ['approvals', 'pending-count'],
    enabled: canReadApprovals,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/approvals', {
        params: { query: { status: 'pending', limit: 1 } },
      });
      if (error) throw error;
      return data.total;
    },
  });

  const valuationQ = useQuery({
    queryKey: ['inventory', 'valuation', activeCompanyId, ''],
    enabled: Boolean(canReadInventory && activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/inventory/valuation', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (error) throw error;
      return data;
    },
  });

  const copilotQ = useQuery({
    queryKey: ['compliance', 'cfo-copilot', activeCompanyId],
    enabled: Boolean(canReadAccounting && activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/compliance/cfo-copilot', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (error) throw error;
      return data;
    },
  });

  const vatThresholdQ = useQuery({
    queryKey: ['localization', 'az', 'vat-threshold', activeCompanyId, '0'],
    enabled: Boolean(canReadInvoicing && activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/localization/AZ/vat-threshold', {
        params: { query: { company_id: activeCompanyId!, pos_cashless_turnover_azn: '0' } },
      });
      if (error) throw error;
      return data;
    },
  });

  const readyQ = useQuery({
    queryKey: ['system', 'ready'],
    retry: false,
    refetchInterval: 30_000,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/ready');
      if (error) throw error;
      return data;
    },
  });

  const isHealthy = readyQ.data?.status === 'ok';
  const apiStatusValue = readyQ.isLoading
    ? t('Checking…')
    : readyQ.isError
      ? t('Offline')
      : isHealthy
        ? t('Healthy')
        : t('Degraded');

  const firstError =
    (readyQ.isError && readyQ.error) ||
    (companiesQ.isError && companiesQ.error) ||
    (customersQ.isError && customersQ.error) ||
    (vendorsQ.isError && vendorsQ.error) ||
    (invoicingSummaryQ.isError && invoicingSummaryQ.error) ||
    (pendingApprovalsQ.isError && pendingApprovalsQ.error) ||
    (valuationQ.isError && valuationQ.error) ||
    null;

  const arSummaries = invoicingSummaryQ.data ?? [];
  const primaryAr = arSummaries[0];
  const totalOpenInvoices = arSummaries.reduce((acc, row) => acc + row.open_count, 0);
  const totalOverdueInvoices = arSummaries.reduce((acc, row) => acc + row.overdue_count, 0);
  const arValue = !canReadInvoicing
    ? '—'
    : invoicingSummaryQ.isLoading
      ? '…'
      : primaryAr
        ? formatMoney(primaryAr.total_due, primaryAr.currency)
        : formatMoney('0.00', 'AZN');
  const arSubtitle =
    canReadInvoicing && !invoicingSummaryQ.isLoading
      ? totalOverdueInvoices > 0
        ? `${totalOpenInvoices} ${t('Open')} · ${totalOverdueInvoices} ${t('Overdue')}`
        : `${totalOpenInvoices} ${t('Open')}`
      : undefined;

  const copilot = copilotQ.data;
  const vatData = vatThresholdQ.data;
  const vatPct = vatData ? Number(vatData.percent_used) : 0;
  const vatTone: 'success' | 'warning' | 'danger' =
    vatData?.alert_level === 'exceeded_100' || vatData?.alert_level === 'critical_90'
      ? 'danger'
      : vatData?.alert_level === 'warning_80'
        ? 'warning'
        : 'success';

  const allQuickActions: QuickActionTile[] = [
    {
      key: 'invoices',
      title: t('Invoices & e-Qaimə'),
      subtitle: t('Issue VAT invoices, PDF & DVX XML'),
      icon: <IconFileInvoice size={20} />,
      tone: 'primary',
      moduleId: 'invoicing',
      tabId: 'invoices',
      visible: canReadInvoicing,
    },
    {
      key: 'treasury',
      title: t('Treasury & Cash'),
      subtitle: t('Cashbook KMO/KMI, Bank CSV & Expenses'),
      icon: <IconBuildingBank size={20} />,
      tone: 'success',
      moduleId: 'accounting',
      tabId: 'treasury',
      visible: canReadAccounting,
    },
    {
      key: 'hr',
      title: t('HR & Payroll'),
      subtitle: t('2026–2028 AZ payroll, EMAS & payslips'),
      icon: <IconCashBanknote size={20} />,
      tone: 'primary',
      moduleId: 'hr',
      tabId: 'payroll',
      visible: canReadAccounting,
    },
    {
      key: 'pos',
      title: t('POS & NKA E-Kassa'),
      subtitle: t('Fiscal checkout, shifts & X/Z-reports'),
      icon: <IconCashRegister size={20} />,
      tone: 'warning',
      moduleId: 'pos',
      tabId: 'register',
      visible: canReadAccounting,
    },
    {
      key: 'tax',
      title: t('AZ 2026 Tax & Reports'),
      subtitle: t('Art. 175 VAT, GL, Cash Flow & Akt Sverki'),
      icon: <IconReportMoney size={20} />,
      tone: 'primary',
      moduleId: 'accounting',
      tabId: 'tax-reports',
      visible: canReadAccounting,
    },
    {
      key: 'inventory',
      title: t('Inventory, WMS & MRP'),
      subtitle: t('AVCO/FIFO stock, FEFO lots, YGB & BOMs'),
      icon: <IconPackage size={20} />,
      tone: 'neutral',
      moduleId: 'inventory',
      tabId: 'stock',
      visible: canReadInventory,
    },
    {
      key: 'assets',
      title: t('Fixed Assets'),
      subtitle: t('Parallel IFRS & Art. 114 depreciation'),
      icon: <IconBuildingFactory2 size={20} />,
      tone: 'neutral',
      moduleId: 'accounting',
      tabId: 'assets',
      visible: canReadAccounting,
    },
    {
      key: 'copilot',
      title: t('CFO Copilot & Compliance'),
      subtitle: t('Forecast, E-ƏNQ, SAF-T XML, ESG & 1C'),
      icon: <IconSparkles size={20} />,
      tone: 'success',
      moduleId: 'accounting',
      tabId: 'compliance',
      visible: canReadAccounting,
    },
  ];
  const quickActions = allQuickActions.filter((item) => item.visible);

  return (
    <div className="space-y-6">
      <PageHeader
        pretitle={t('Workspace')}
        title={t('Executive Overview')}
        description={t(
          'Live liquidity, receivables, Azerbaijan 2026 tax compliance, and direct module launchpad.',
        )}
        icon={<IconLayoutDashboard size={22} />}
        actions={
          <>
            {canReadInvoicing && (
              <Button variant="primary" onClick={() => onNavigate('invoicing', 'invoices')}>
                <IconFileInvoice size={16} />
                {t('Invoices')}
              </Button>
            )}
            {canReadAccounting && (
              <Button onClick={() => onNavigate('pos', 'register')}>
                <IconCashRegister size={16} />
                {t('POS / E-Kassa')}
              </Button>
            )}
            {canReadAccounting && (
              <Button onClick={() => onNavigate('accounting', 'compliance')}>
                <IconSparkles size={16} />
                {t('CFO Copilot')}
              </Button>
            )}
          </>
        }
      />

      {firstError !== null && (
        <Card>
          <QueryError
            error={firstError}
            onRetry={() => {
              if (readyQ.isError) void readyQ.refetch();
              if (companiesQ.isError) void companiesQ.refetch();
              if (customersQ.isError) void customersQ.refetch();
              if (vendorsQ.isError) void vendorsQ.refetch();
              if (invoicingSummaryQ.isError) void invoicingSummaryQ.refetch();
              if (pendingApprovalsQ.isError) void pendingApprovalsQ.refetch();
              if (valuationQ.isError) void valuationQ.refetch();
            }}
            retryLabel={t('Retry')}
          />
        </Card>
      )}

      {/* Balanced 4-Card Hero KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-5">
        {canReadAccounting && activeCompanyId ? (
          <StatCard
            label={t('Current Cash & Bank')}
            value={
              copilotQ.isLoading
                ? '…'
                : copilot
                  ? formatMoney(copilot.current_cash_and_bank, copilot.currency)
                  : formatMoney('0.00', 'AZN')
            }
            subtitle={
              copilot
                ? `${t('Open AP')}: ${formatMoney(copilot.open_ap_total, copilot.currency)}`
                : undefined
            }
            icon={<IconWallet size={20} />}
            tone="success"
            onClick={() => onNavigate('accounting', 'treasury')}
          />
        ) : (
          <StatCard
            label={t('Companies')}
            value={canReadCompanies ? String(companiesQ.data ?? '—') : '—'}
            subtitle={t('Legal entities')}
            icon={<IconBuilding size={20} />}
            tone="primary"
            onClick={canReadCompanies ? () => onNavigate('workspace', 'companies') : undefined}
          />
        )}

        <StatCard
          label={t('Open AR Receivables')}
          value={arValue}
          subtitle={arSubtitle}
          icon={<IconClockDollar size={20} />}
          tone={totalOverdueInvoices > 0 ? 'warning' : 'primary'}
          onClick={canReadInvoicing ? () => onNavigate('invoicing', 'invoices') : undefined}
        />

        {canReadInventory && activeCompanyId ? (
          <StatCard
            label={t('Inventory Valuation')}
            value={
              valuationQ.isLoading
                ? '…'
                : valuationQ.data
                  ? formatMoney(valuationQ.data.total_value, valuationQ.data.currency)
                  : formatMoney('0.00', 'AZN')
            }
            subtitle={
              valuationQ.data
                ? `${valuationQ.data.rows.length} ${t('Valued Positions')}`
                : undefined
            }
            icon={<IconPackage size={20} />}
            tone="primary"
            onClick={() => onNavigate('inventory', 'stock')}
          />
        ) : (
          <StatCard
            label={t('Customers')}
            value={canReadParties ? String(customersQ.data ?? '—') : '—'}
            subtitle={`${t('Vendors')}: ${canReadParties ? String(vendorsQ.data ?? '—') : '—'}`}
            icon={<IconUsers size={20} />}
            tone="primary"
            onClick={canReadParties ? () => onNavigate('workspace', 'parties') : undefined}
          />
        )}

        <StatCard
          label={t('Pending Approvals')}
          value={
            canReadApprovals
              ? pendingApprovalsQ.isLoading
                ? '…'
                : String(pendingApprovalsQ.data ?? 0)
              : '—'
          }
          subtitle={
            copilot
              ? `${copilot.active_employees} ${t('Active Employees')}`
              : t('Awaiting decision')
          }
          icon={<IconChecklist size={20} />}
          tone={(pendingApprovalsQ.data ?? 0) > 0 ? 'warning' : 'neutral'}
          onClick={canReadApprovals ? () => onNavigate('workspace', 'approvals') : undefined}
        />
      </div>

      {/* Executive Visual Analytics Row (7 / 5 asymmetric split) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <Card className="lg:col-span-7 flex flex-col">
          <CardHeader
            title={
              copilot
                ? t('30 / 60 / 90-Day Cashflow Forecast')
                : t('Workspace Activity Snapshot')
            }
            subtitle={
              copilot
                ? t('Expected AR inflows vs AP outflows and projected cash closing balance')
                : t('Live entity and commercial counters across your active tenant')
            }
            action={
              canReadAccounting ? (
                <Button size="sm" variant="ghost" onClick={() => onNavigate('accounting', 'compliance')}>
                  {t('Open CFO Copilot')}
                  <IconArrowRight size={14} />
                </Button>
              ) : undefined
            }
          />
          <div className="p-6 flex-1 flex flex-col justify-center">
            {copilot && copilot.forecast.length > 0 ? (
              <GroupedBarChart
                legendA={t('Expected Inflow')}
                legendB={t('Expected Outflow')}
                toneA="success"
                toneB="warning"
                items={copilot.forecast.map((b) => ({
                  label: `${b.horizon_days} ${t('Days')}`,
                  seriesA: Number(b.expected_inflow),
                  seriesB: Number(b.expected_outflow),
                  seriesALabel: compactAmount(b.expected_inflow),
                  seriesBLabel: compactAmount(b.expected_outflow),
                  footerLabel: `${t('Closing')}: ${formatMoney(b.projected_closing_balance, copilot.currency)}`,
                }))}
              />
            ) : (
              <HorizontalProgressBars
                rows={[
                  {
                    key: 'companies',
                    label: t('Companies'),
                    value: companiesQ.data ?? 0,
                    valueLabel: String(companiesQ.data ?? 0),
                    tone: 'primary',
                    icon: <IconBuilding size={15} className="text-primary" />,
                  },
                  {
                    key: 'customers',
                    label: t('Customers'),
                    value: customersQ.data ?? 0,
                    valueLabel: String(customersQ.data ?? 0),
                    tone: 'success',
                    icon: <IconUsers size={15} className="text-success" />,
                  },
                  {
                    key: 'vendors',
                    label: t('Vendors'),
                    value: vendorsQ.data ?? 0,
                    valueLabel: String(vendorsQ.data ?? 0),
                    tone: 'warning',
                    icon: <IconTruck size={15} className="text-warning" />,
                  },
                  {
                    key: 'open-inv',
                    label: t('Open Invoices'),
                    value: totalOpenInvoices,
                    valueLabel: String(totalOpenInvoices),
                    tone: 'primary',
                    icon: <IconFileInvoice size={15} className="text-primary" />,
                  },
                ]}
              />
            )}
          </div>
        </Card>

        <Card className="lg:col-span-5 flex flex-col">
          <CardHeader
            title={t('AZ 200k VAT Monitor & Risk Radar')}
            subtitle={t('Rolling 12-month turnover & proactive compliance alerts')}
            action={
              canReadAccounting ? (
                <Button size="sm" variant="ghost" onClick={() => onNavigate('accounting', 'tax-reports')}>
                  {t('Tax Reports')}
                  <IconArrowRight size={14} />
                </Button>
              ) : undefined
            }
          />
          <div className="p-6 flex-1 flex flex-col justify-between gap-5">
            <div className="flex flex-col sm:flex-row items-center gap-5">
              <DonutGauge
                percent={vatPct}
                label={`${vatPct.toFixed(0)}%`}
                sublabel={t('of 200k AZN')}
                tone={vatTone}
              />
              <div className="space-y-1.5 text-center sm:text-left min-w-0">
                <div className="text-xs font-medium text-ink-muted">
                  {t('Rolling 12m Effective Turnover')}
                </div>
                <div className="text-xl font-bold text-ink tabular-nums">
                  {vatData ? formatMoney(vatData.effective_turnover_azn, 'AZN') : formatMoney('0.00', 'AZN')}
                </div>
                <div className="pt-1">
                  <Badge tone={vatTone}>
                    {vatData?.alert_level === 'exceeded_100'
                      ? t('Exceeded 100%')
                      : vatData?.alert_level === 'critical_90'
                        ? t('Critical (90%+)')
                        : vatData?.alert_level === 'warning_80'
                          ? t('Warning (80%+)')
                          : t('Within Safe Limit')}
                  </Badge>
                </div>
              </div>
            </div>

            <div className="space-y-2 border-t border-border pt-4">
              {copilot && copilot.alerts.length > 0 ? (
                copilot.alerts.slice(0, 3).map((alert) => (
                  <div
                    key={alert.code}
                    className={`flex items-start gap-2.5 rounded-lg border px-3 py-2 text-xs ${
                      alert.severity === 'critical'
                        ? 'bg-danger-soft border-danger/25 text-danger'
                        : alert.severity === 'warning'
                          ? 'bg-warning-soft border-warning/25 text-warning'
                          : 'bg-surface-subtle border-border text-ink-muted'
                    }`}
                  >
                    {alert.severity === 'info' ? (
                      <IconInfoCircle size={15} className="shrink-0 mt-0.5" />
                    ) : (
                      <IconAlertTriangle size={15} className="shrink-0 mt-0.5" />
                    )}
                    <div className="min-w-0">
                      <div className="font-semibold truncate">{alert.title}</div>
                      <div className="opacity-85 truncate">{alert.detail}</div>
                    </div>
                  </div>
                ))
              ) : (
                <div className="flex items-center gap-2 text-xs text-success bg-success-soft border border-success/20 rounded-lg px-3 py-2.5">
                  <IconCheck size={15} className="shrink-0" />
                  <span className="font-medium">{t('No critical compliance alerts detected.')}</span>
                </div>
              )}
            </div>
          </div>
        </Card>
      </div>

      {/* Quick Actions & Module Launchpad Grid */}
      {quickActions.length > 0 && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-ink tracking-tight">
              {t('Quick Actions & Modules')}
            </h2>
            <span className="text-xs text-ink-muted hidden sm:inline">
              {t('Press Ctrl+K anytime for instant search')}
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            {quickActions.map((tile) => (
              <button
                key={tile.key}
                type="button"
                onClick={() => onNavigate(tile.moduleId, tile.tabId)}
                className="group bg-surface border border-border hover:border-primary/45 rounded-xl p-4 text-left transition-all shadow-xs hover:shadow-sm cursor-pointer flex items-start gap-3.5"
              >
                <div
                  className={`w-10 h-10 rounded-xl border flex items-center justify-center shrink-0 ${TILE_ICON_BG[tile.tone]}`}
                >
                  {tile.icon}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-ink group-hover:text-primary transition-colors truncate">
                      {tile.title}
                    </span>
                    <IconArrowRight
                      size={15}
                      className="text-ink-subtle group-hover:text-primary group-hover:translate-x-0.5 transition-all shrink-0"
                    />
                  </div>
                  <p className="text-xs text-ink-muted mt-1 line-clamp-2 leading-relaxed">
                    {tile.subtitle}
                  </p>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Compact Directory & System Status Strip */}
      <Card className="px-6 py-4">
        <div className="flex flex-wrap items-center justify-between gap-4 text-xs">
          <div className="flex flex-wrap items-center gap-6">
            <span className="inline-flex items-center gap-2 text-ink-muted">
              <IconBuilding size={15} className="text-primary" />
              <span>{t('Companies')}:</span>
              <strong className="text-ink tabular-nums">
                {canReadCompanies ? String(companiesQ.data ?? '—') : '—'}
              </strong>
            </span>
            <span className="inline-flex items-center gap-2 text-ink-muted">
              <IconUsers size={15} className="text-primary" />
              <span>{t('Customers')}:</span>
              <strong className="text-ink tabular-nums">
                {canReadParties ? String(customersQ.data ?? '—') : '—'}
              </strong>
            </span>
            <span className="inline-flex items-center gap-2 text-ink-muted">
              <IconTruck size={15} className="text-primary" />
              <span>{t('Vendors')}:</span>
              <strong className="text-ink tabular-nums">
                {canReadParties ? String(vendorsQ.data ?? '—') : '—'}
              </strong>
            </span>
          </div>

          <div className="flex items-center gap-2">
            {readyQ.isLoading ? (
              <IconClock size={15} className="text-ink-muted" />
            ) : readyQ.isError || !isHealthy ? (
              <IconAlertTriangle size={15} className="text-danger" />
            ) : (
              <IconCheck size={15} className="text-success" />
            )}
            <span className="text-ink-muted">{t('API Status')}:</span>
            <Badge
              tone={
                readyQ.isLoading
                  ? 'neutral'
                  : readyQ.isError || !isHealthy
                    ? 'danger'
                    : 'success'
              }
            >
              {apiStatusValue}
            </Badge>
          </div>
        </div>
      </Card>
    </div>
  );
}
