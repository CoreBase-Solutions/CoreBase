import {
  IconAlertTriangle,
  IconBuilding,
  IconCheck,
  IconChecklist,
  IconClock,
  IconClockDollar,
  IconPackage,
  IconTruck,
  IconUsers,
} from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { api } from '../../api/client';
import { formatMoney } from '../../components/money';
import { Badge, Button, Card, CardHeader, PageHeader, QueryError } from '../../components/ui';
import { useT } from '../../i18n';

interface OverviewPageProps {
  permissions: string[];
  activeCompanyId: string | null;
  onNavigate: (moduleId: string, tabId: string) => void;
}

interface KpiCardItem {
  key: string;
  label: string;
  value: string;
  subtitle?: string;
  icon: ReactNode;
  onClick?: () => void;
}

export function OverviewPage({ permissions, activeCompanyId, onNavigate }: OverviewPageProps) {
  const { t } = useT();
  const canReadCompanies = permissions.includes('core.company.read');
  const canReadParties = permissions.includes('core.party.read');
  const canReadInvoicing = permissions.includes('invoicing.invoice.read');
  const canReadApprovals = permissions.includes('core.approval.read');
  const canReadInventory = permissions.includes('inventory.stock.read');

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

  const apiStatusIcon = readyQ.isLoading ? (
    <IconClock size={18} className="text-ink-muted" />
  ) : readyQ.isError || !isHealthy ? (
    <IconAlertTriangle size={18} className="text-danger" />
  ) : (
    <IconCheck size={18} className="text-success" />
  );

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
      ? arSummaries.length > 1
        ? `${totalOpenInvoices} ${t('Open')} · +${arSummaries.length - 1} ${t('Currency')}`
        : totalOverdueInvoices > 0
          ? `${totalOpenInvoices} ${t('Open')} · ${totalOverdueInvoices} ${t('Overdue')}`
          : `${totalOpenInvoices} ${t('Open')}`
      : undefined;

  const kpis: KpiCardItem[] = [
    ...(canReadInvoicing
      ? [
          {
            key: 'open-ar',
            label: t('Open AR Receivables'),
            value: arValue,
            subtitle: arSubtitle,
            icon: <IconClockDollar size={18} className="text-primary" />,
            onClick: () => onNavigate('invoicing', 'invoices'),
          },
        ]
      : []),
    ...(canReadApprovals
      ? [
          {
            key: 'pending-approvals',
            label: t('Pending Approvals'),
            value: pendingApprovalsQ.isLoading ? '…' : String(pendingApprovalsQ.data ?? '—'),
            subtitle: t('Awaiting decision'),
            icon: <IconChecklist size={18} className="text-warning" />,
            onClick: () => onNavigate('workspace', 'approvals'),
          },
        ]
      : []),
    ...(canReadInventory && activeCompanyId
      ? [
          {
            key: 'inventory-valuation',
            label: t('Inventory Valuation'),
            value: valuationQ.isLoading
              ? '…'
              : valuationQ.data
                ? formatMoney(valuationQ.data.total_value, valuationQ.data.currency)
                : '—',
            subtitle: valuationQ.data
              ? `${valuationQ.data.rows.length} ${t('Valued Positions')}`
              : undefined,
            icon: <IconPackage size={18} className="text-primary" />,
            onClick: () => onNavigate('inventory', 'stock'),
          },
        ]
      : []),
    {
      key: 'companies',
      label: t('Companies'),
      value: canReadCompanies ? String(companiesQ.data ?? '—') : '—',
      icon: <IconBuilding size={18} className="text-primary" />,
      onClick: canReadCompanies ? () => onNavigate('workspace', 'companies') : undefined,
    },
    {
      key: 'customers',
      label: t('Customers'),
      value: canReadParties ? String(customersQ.data ?? '—') : '—',
      icon: <IconUsers size={18} className="text-primary" />,
      onClick: canReadParties ? () => onNavigate('workspace', 'parties') : undefined,
    },
    {
      key: 'vendors',
      label: t('Vendors'),
      value: canReadParties ? String(vendorsQ.data ?? '—') : '—',
      icon: <IconTruck size={18} className="text-primary" />,
      onClick: canReadParties ? () => onNavigate('workspace', 'parties') : undefined,
    },
    {
      key: 'api-status',
      label: t('API Status'),
      value: apiStatusValue,
      icon: apiStatusIcon,
    },
  ];

  return (
    <div>
      <PageHeader
        pretitle={t('Workspace')}
        title={t('Overview')}
        actions={
          <>
            {canReadParties && (
              <Button variant="primary" onClick={() => onNavigate('workspace', 'parties')}>
                {t('Parties')}
              </Button>
            )}
            {canReadCompanies && (
              <Button onClick={() => onNavigate('workspace', 'companies')}>
                {t('Companies & Branches')}
              </Button>
            )}
          </>
        }
      />

      {firstError !== null && (
        <Card className="mb-5">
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

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-5">
        {kpis.map((s) => (
          <Card
            key={s.key}
            className={`p-4 ${s.onClick ? 'hover:border-primary/40 transition-colors' : ''}`}
          >
            {s.onClick ? (
              <button
                type="button"
                onClick={s.onClick}
                className="w-full text-left cursor-pointer"
              >
                <div className="flex items-center justify-between text-xs font-medium text-ink-muted">
                  <span>{s.label}</span>
                  {s.icon}
                </div>
                <div className="mt-2 text-2xl font-semibold text-ink tabular-nums">{s.value}</div>
                {s.subtitle && (
                  <div className="mt-1 text-xs text-ink-muted tabular-nums">{s.subtitle}</div>
                )}
              </button>
            ) : (
              <>
                <div className="flex items-center justify-between text-xs font-medium text-ink-muted">
                  <span>{s.label}</span>
                  {s.icon}
                </div>
                <div className="mt-2 text-2xl font-semibold text-ink tabular-nums">{s.value}</div>
                {s.subtitle && (
                  <div className="mt-1 text-xs text-ink-muted tabular-nums">{s.subtitle}</div>
                )}
              </>
            )}
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader
          title="CoreBase Enterprise Workspace"
          subtitle="Private-server modular ERP · PostgreSQL RLS, double-entry accounting, and Azerbaijan tax localization active."
          action={
            <Badge
              tone={
                readyQ.isLoading
                  ? 'neutral'
                  : readyQ.isError || !isHealthy
                    ? 'danger'
                    : 'success'
              }
            >
              {readyQ.isLoading
                ? t('Checking…')
                : readyQ.isError
                  ? t('Offline')
                  : isHealthy
                    ? t('Active')
                    : t('Degraded')}
            </Badge>
          }
        />
        <div className="p-5 text-sm text-ink-muted space-y-2">
          <p>
            Select any module on the left dark icon rail (CRM, Sales, Invoicing, Inventory,
            Purchase, Accounting) and switch between its vertical tabs beside it.
          </p>
        </div>
      </Card>
    </div>
  );
}
