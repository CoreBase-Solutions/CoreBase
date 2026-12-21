import {
  IconAlertOctagon,
  IconAlertTriangle,
  IconDatabaseImport,
  IconDownload,
  IconFileCode,
  IconInfoCircle,
  IconLeaf,
  IconPlus,
  IconQrcode,
  IconRefresh,
  IconSparkles,
  IconTruck,
  IconUpload,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import type { ChangeEvent, FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import {
  formatDecimal,
  formatMoney,
  isPositiveDecimal,
  parseDecimalScaled,
} from '../../components/money';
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

export type ComplianceTab = 'copilot' | 'waybills' | 'track-trace' | 'esg' | 'migrate-1c';

type TrackTraceStatus = components['schemas']['TrackTraceStatusIn']['status'];
type EsgScope = components['schemas']['EsgCreateIn']['scope'];
type EsgCategory = components['schemas']['EsgCreateIn']['category'];
type OneCAccountIn = components['schemas']['OneCAccountIn'];
type OneCPartyIn = components['schemas']['OneCPartyIn'];
type OneCProductIn = components['schemas']['OneCProductIn'];
type OneCMigrationOut = components['schemas']['OneCMigrationOut'];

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

const ESG_CATEGORIES: Array<{
  value: EsgCategory;
  label: string;
  defaultScope: EsgScope;
  unit: string;
  factor: string;
}> = [
  {
    value: 'fuel_diesel',
    label: 'Diesel Fuel (L)',
    defaultScope: 'scope_1',
    unit: 'L',
    factor: '2.68',
  },
  {
    value: 'fuel_petrol',
    label: 'Petrol Fuel (L)',
    defaultScope: 'scope_1',
    unit: 'L',
    factor: '2.31',
  },
  {
    value: 'natural_gas',
    label: 'Natural Gas (m³)',
    defaultScope: 'scope_1',
    unit: 'm3',
    factor: '2.02',
  },
  {
    value: 'electricity_grid',
    label: 'Grid Electricity (kWh)',
    defaultScope: 'scope_2',
    unit: 'kWh',
    factor: '0.42',
  },
];

const TRACK_TRACE_STATUSES: Array<{ value: TrackTraceStatus; label: string }> = [
  { value: 'in_stock', label: 'In Stock' },
  { value: 'sold', label: 'Sold' },
  { value: 'exported', label: 'Exported' },
  { value: 'written_off', label: 'Written Off' },
];

const SAMPLE_1C_PAYLOAD = {
  accounts: [
    { code: '223.1', name: 'Bank Accounts AZN (1C Import)', account_type: 'asset' },
    { code: '211.1', name: 'Trade Receivables AZN (1C Import)', account_type: 'asset' },
    { code: '531.1', name: 'Trade Payables AZN (1C Import)', account_type: 'liability' },
  ],
  parties: [
    { name: 'Baku Logistics MMC', tax_id: '1400123451', is_customer: true, is_vendor: false },
    { name: 'Absheron Supply MMC', tax_id: '1700987651', is_customer: false, is_vendor: true },
  ],
  products: [
    { sku: '1C-OIL-5L', name: 'Synthetic Engine Oil 5L', unit: 'EA' },
    { sku: '1C-PKG-BOX', name: 'Export Corrugated Box', unit: 'EA' },
  ],
};

function defaultEsgYear(): number {
  const yr = new Date().getFullYear();
  return Math.min(2040, Math.max(2024, yr));
}

function trackTraceTone(status: string): 'success' | 'primary' | 'warning' | 'danger' | 'neutral' {
  if (status === 'in_stock') return 'success';
  if (status === 'sold') return 'primary';
  if (status === 'exported') return 'warning';
  if (status === 'written_off') return 'danger';
  return 'neutral';
}

function trackTraceLabel(status: string, t: (key: string) => string): string {
  const found = TRACK_TRACE_STATUSES.find((s) => s.value === status);
  return found ? t(found.label) : status;
}

function waybillStatusTone(status: string): 'success' | 'primary' | 'warning' | 'danger' | 'neutral' {
  if (status === 'delivered') return 'success';
  if (status === 'issued') return 'primary';
  if (status === 'draft') return 'warning';
  if (status === 'cancelled') return 'danger';
  return 'neutral';
}

function waybillStatusLabel(status: string, t: (key: string) => string): string {
  if (status === 'delivered') return t('Delivered');
  if (status === 'issued') return t('Issued');
  if (status === 'draft') return t('Draft');
  if (status === 'cancelled') return t('Cancelled');
  return status;
}

function esgCategoryLabel(category: string, t: (key: string) => string): string {
  const found = ESG_CATEGORIES.find((c) => c.value === category);
  return found ? t(found.label) : category;
}

export function ComplianceCopilotPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const [activeTab, setActiveTab] = useState<ComplianceTab>('copilot');

  const canDraft = permissions.includes('accounting.entry.draft');
  const canSetup = permissions.includes('accounting.setup.write');
  const canReadProducts = permissions.includes('inventory.product.read');

  return (
    <div className="space-y-5">
      <PageHeader pretitle={t('Accounting')} title={t('CFO Copilot & Compliance')} />

      <div className="inline-flex flex-wrap rounded-md border border-border bg-surface p-1 gap-1">
        {(
          [
            { id: 'copilot', label: t('CFO Copilot'), icon: <IconSparkles size={15} /> },
            { id: 'waybills', label: t('E-ƏNQ & SAF-T'), icon: <IconTruck size={15} /> },
            {
              id: 'track-trace',
              label: t('Track & Trace (DataMatrix)'),
              icon: <IconQrcode size={15} />,
            },
            { id: 'esg', label: t('ESG / Green Finance'), icon: <IconLeaf size={15} /> },
            {
              id: 'migrate-1c',
              label: t('1C Bulk Migration'),
              icon: <IconDatabaseImport size={15} />,
            },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id)}
            className={`inline-flex items-center gap-1.5 px-3.5 h-8 rounded text-xs font-medium transition-colors cursor-pointer ${
              activeTab === tab.id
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
              'Select a legal company from the top bar to access CFO Copilot and compliance tools.',
            )}
          />
        </Card>
      ) : activeTab === 'copilot' ? (
        <CfoCopilotTab activeCompanyId={activeCompanyId} />
      ) : activeTab === 'waybills' ? (
        <WaybillsSaftTab activeCompanyId={activeCompanyId} canDraft={canDraft} />
      ) : activeTab === 'track-trace' ? (
        <TrackTraceTab
          activeCompanyId={activeCompanyId}
          canDraft={canDraft}
          canReadProducts={canReadProducts}
        />
      ) : activeTab === 'esg' ? (
        <EsgTab activeCompanyId={activeCompanyId} canDraft={canDraft} />
      ) : (
        <OneCMigrationTab activeCompanyId={activeCompanyId} canSetup={canSetup} />
      )}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 1: CFO Copilot & 30/60/90-Day Forecast                                 */
/* -------------------------------------------------------------------------- */

function CfoCopilotTab({ activeCompanyId }: { activeCompanyId: string }) {
  const { t } = useT();

  const copilotQ = useQuery({
    queryKey: ['compliance', 'cfo-copilot', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/compliance/cfo-copilot', {
        params: { query: { company_id: activeCompanyId } },
      });
      if (error) throw error;
      return data;
    },
  });

  const data = copilotQ.data;
  const cur = data?.currency ?? 'AZN';
  const alerts = data?.alerts ?? [];
  const criticalCount = alerts.filter((a) => a.severity === 'critical').length;
  const warningCount = alerts.filter((a) => a.severity === 'warning').length;

  return (
    <div className="space-y-5">
      {copilotQ.isError && (
        <Card>
          <QueryError
            error={copilotQ.error}
            onRetry={() => void copilotQ.refetch()}
            retryLabel={t('Retry')}
          />
        </Card>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="p-4">
          <div className="text-xs text-ink-muted">{t('Current Cash & Bank')}</div>
          <div className="mt-1.5 text-xl font-semibold tabular-nums text-ink">
            {data ? formatMoney(data.current_cash_and_bank, cur) : '—'}
          </div>
          {data && (
            <div className="mt-1 text-[11px] text-ink-muted tabular-nums">
              {t('As of Date')}: {data.as_of}
            </div>
          )}
        </Card>

        <Card className="p-4">
          <div className="text-xs text-ink-muted">{t('Open AR')}</div>
          <div className="mt-1.5 text-xl font-semibold tabular-nums text-success">
            {data ? formatMoney(data.open_ar_total, cur) : '—'}
          </div>
          <div className="mt-1 text-[11px] text-ink-muted">{t('Open AR Receivables')}</div>
        </Card>

        <Card className="p-4">
          <div className="text-xs text-ink-muted">{t('Open AP')}</div>
          <div className="mt-1.5 text-xl font-semibold tabular-nums text-warning">
            {data ? formatMoney(data.open_ap_total, cur) : '—'}
          </div>
          <div className="mt-1 text-[11px] text-ink-muted">{t('Vendor Bills')}</div>
        </Card>

        <Card className="p-4">
          <div className="text-xs text-ink-muted">{t('Active Employees')}</div>
          <div className="mt-1.5 text-xl font-semibold tabular-nums text-primary">
            {data ? data.active_employees : '—'}
          </div>
          <div className="mt-1 text-[11px] text-ink-muted">{t('HR & Payroll')}</div>
        </Card>
      </div>

      {/* 30/60/90-Day Cashflow Forecast */}
      <Card>
        <CardHeader
          title={t('30/60/90-Day Cashflow Forecast')}
          subtitle={t(
            'Projected cash inflows, outflows, net cash flow, and closing balance by horizon.',
          )}
          action={
            <Button
              size="sm"
              variant="secondary"
              disabled={copilotQ.isFetching}
              onClick={() => void copilotQ.refetch()}
            >
              <IconRefresh size={14} />
              {t('Refresh')}
            </Button>
          }
        />
        {(data?.forecast ?? []).length === 0 && !copilotQ.isLoading && !copilotQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Horizon')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Expected Inflow')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Expected Outflow')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Net Cash Flow')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Projected Closing Balance')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {(data?.forecast ?? []).map((bucket) => {
                  const netNeg = parseDecimalScaled(bucket.net_cash_flow) < 0n;
                  const closingNeg = parseDecimalScaled(bucket.projected_closing_balance) < 0n;
                  return (
                    <tr key={bucket.horizon_days} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3 font-medium text-ink">
                        <Badge tone="primary">
                          {bucket.horizon_days} {t('days')}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-success font-medium">
                        +{formatMoney(bucket.expected_inflow, cur)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-danger font-medium">
                        -{formatMoney(bucket.expected_outflow, cur)}
                      </td>
                      <td
                        className={`px-4 py-3 text-right tabular-nums font-semibold ${
                          netNeg ? 'text-danger' : 'text-success'
                        }`}
                      >
                        {netNeg ? '' : '+'}
                        {formatMoney(bucket.net_cash_flow, cur)}
                      </td>
                      <td
                        className={`px-5 py-3 text-right tabular-nums font-semibold ${
                          closingNeg ? 'text-danger' : 'text-ink'
                        }`}
                      >
                        {formatMoney(bucket.projected_closing_balance, cur)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Proactive Risk & Tax Alerts */}
      <Card>
        <CardHeader
          title={t('Proactive Risk & Tax Alerts')}
          subtitle={t(
            'Automated liquidity, VAT threshold, overdue AR/AP, and inventory expiry checks.',
          )}
          action={
            <Badge
              tone={
                criticalCount > 0 ? 'danger' : warningCount > 0 ? 'warning' : 'success'
              }
            >
              {alerts.length} {t('alerts')}
            </Badge>
          }
        />
        {alerts.length === 0 && !copilotQ.isLoading && !copilotQ.isError ? (
          <EmptyState
            title={t('No active risk alerts')}
            description={t('Cash flow, VAT threshold, and compliance indicators look healthy.')}
          />
        ) : (
          <div className="p-5 space-y-3">
            {alerts.map((alert) => {
              const isCritical = alert.severity === 'critical';
              const isWarning = alert.severity === 'warning';
              const cardStyles = isCritical
                ? 'border-danger/30 bg-danger-soft/40'
                : isWarning
                  ? 'border-warning/30 bg-warning-soft/40'
                  : 'border-primary/25 bg-primary-soft/30';
              return (
                <div
                  key={`${alert.code}-${alert.title}`}
                  className={`rounded-md border p-3.5 flex items-start gap-3 ${cardStyles}`}
                >
                  {isCritical ? (
                    <IconAlertOctagon size={18} className="text-danger shrink-0 mt-0.5" />
                  ) : isWarning ? (
                    <IconAlertTriangle size={18} className="text-warning shrink-0 mt-0.5" />
                  ) : (
                    <IconInfoCircle size={18} className="text-primary shrink-0 mt-0.5" />
                  )}
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge
                        tone={isCritical ? 'danger' : isWarning ? 'warning' : 'primary'}
                      >
                        {isCritical ? t('Critical') : isWarning ? t('Warning') : t('Info')}
                      </Badge>
                      <span className="font-semibold text-sm text-ink">{alert.title}</span>
                      <span className="font-mono text-[11px] text-ink-muted">{alert.code}</span>
                    </div>
                    <p className="text-xs text-ink-muted leading-relaxed">{alert.detail}</p>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 2: AYNA E-ƏNQ Waybills & SAF-T XML                                     */
/* -------------------------------------------------------------------------- */

function WaybillsSaftTab({
  activeCompanyId,
  canDraft,
}: {
  activeCompanyId: string;
  canDraft: boolean;
}) {
  const { t, formatDateTime } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const today = new Date();
  const todayIso = today.toISOString().slice(0, 10);
  const [dateFrom, setDateFrom] = useState(`${today.getFullYear()}-01-01`);
  const [dateTo, setDateTo] = useState(todayIso);

  const [modalOpen, setModalOpen] = useState(false);
  const [formError, setFormError] = useState('');
  const [dispatchDate, setDispatchDate] = useState(todayIso);
  const [driverName, setDriverName] = useState('');
  const [driverLicense, setDriverLicense] = useState('');
  const [vehiclePlate, setVehiclePlate] = useState('');
  const [originAddress, setOriginAddress] = useState('');
  const [destinationAddress, setDestinationAddress] = useState('');
  const [cargoDescription, setCargoDescription] = useState('');
  const [cargoWeightKg, setCargoWeightKg] = useState('0');

  const waybillsQ = useQuery({
    queryKey: ['compliance', 'waybills', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/compliance/waybills', {
        params: { query: { company_id: activeCompanyId } },
      });
      if (error) throw error;
      return data;
    },
  });

  const createWaybill = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/compliance/waybills', {
        body: {
          company_id: activeCompanyId,
          dispatch_date: dispatchDate,
          driver_name: driverName.trim(),
          driver_license: driverLicense.trim() || null,
          vehicle_plate: vehiclePlate.trim().toUpperCase(),
          origin_address: originAddress.trim(),
          destination_address: destinationAddress.trim(),
          cargo_description: cargoDescription.trim(),
          cargo_weight_kg: cargoWeightKg.trim() || '0',
          linked_invoice_id: null,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['compliance', 'waybills'] });
      setModalOpen(false);
      toast.success(t('Transport waybill created.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  function openCreateModal() {
    setFormError('');
    setDispatchDate(todayIso);
    setDriverName('');
    setDriverLicense('');
    setVehiclePlate('');
    setOriginAddress('');
    setDestinationAddress('');
    setCargoDescription('');
    setCargoWeightKg('0');
    setModalOpen(true);
  }

  const dateRangeValid = Boolean(dateFrom && dateTo && dateFrom <= dateTo);
  const saftXmlUrl = dateRangeValid
    ? `/api/v1/compliance/saft.xml?company_id=${encodeURIComponent(activeCompanyId)}&date_from=${encodeURIComponent(dateFrom)}&date_to=${encodeURIComponent(dateTo)}`
    : null;

  const waybills = waybillsQ.data ?? [];

  return (
    <div className="space-y-5">
      {/* 1-Click SAF-T 2.0 E-Audit XML Panel */}
      <Card>
        <CardHeader
          title={t('SAF-T 2.0 E-Audit XML Export')}
          subtitle={t(
            'Generate OECD SAF-T 2.0 XML audit archive (Chart of Accounts, Posted GL Entries & Issued Invoices) for DVX remote tax audits.',
          )}
        />
        <div className="p-5 space-y-3">
          <div className="flex flex-wrap items-end gap-3">
            <div className="w-44">
              <Field label={t('Date From')} required>
                <Input
                  type="date"
                  value={dateFrom}
                  onChange={(e) => setDateFrom(e.target.value)}
                />
              </Field>
            </div>
            <div className="w-44">
              <Field label={t('Date To')} required>
                <Input
                  type="date"
                  value={dateTo}
                  onChange={(e) => setDateTo(e.target.value)}
                />
              </Field>
            </div>
            {saftXmlUrl ? (
              <a
                href={saftXmlUrl}
                download
                className="inline-flex items-center gap-1.5 h-9 px-3.5 rounded-md border border-primary bg-primary text-sm font-medium text-white hover:bg-primary-hover transition-colors shadow-2xs"
              >
                <IconFileCode size={16} />
                {t('Download SAF-T 2.0 XML')}
              </a>
            ) : (
              <Button variant="primary" disabled>
                <IconFileCode size={16} />
                {t('Download SAF-T 2.0 XML')}
              </Button>
            )}
          </div>
          {!dateRangeValid && (
            <Alert tone="warning">{t('Date From must be on or before Date To.')}</Alert>
          )}
        </div>
      </Card>

      {/* AYNA E-ƏNQ Waybills */}
      <Card>
        <CardHeader
          title={t('AYNA E-ƏNQ Transport Waybills')}
          subtitle={t(
            'Issue electronic freight waybills (E-ƏNQ) and export AYNA-compliant XML declarations.',
          )}
          action={
            canDraft && (
              <Button size="sm" variant="primary" onClick={openCreateModal}>
                <IconPlus size={14} />
                {t('New Waybill')}
              </Button>
            )
          }
        />

        {waybillsQ.isError && (
          <QueryError
            error={waybillsQ.error}
            onRetry={() => void waybillsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {waybills.length === 0 && !waybillsQ.isLoading && !waybillsQ.isError ? (
          <EmptyState
            title={t('No transport waybills yet')}
            description={t('Create your first AYNA E-ƏNQ freight waybill to export XML.')}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Waybill #')}</th>
                  <th className="px-4 py-2.5">{t('Driver & Vehicle')}</th>
                  <th className="px-4 py-2.5">{t('Route')}</th>
                  <th className="px-4 py-2.5">{t('Cargo & Weight')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {waybills.map((wb) => {
                  const xmlUrl = `/api/v1/compliance/waybills/${encodeURIComponent(wb.id)}/eenq.xml`;
                  return (
                    <tr key={wb.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3">
                        <div className="font-mono text-xs font-semibold text-primary">
                          {wb.waybill_number}
                        </div>
                        <div className="text-xs text-ink-muted tabular-nums">
                          {wb.dispatch_date}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <div className="font-medium text-ink">{wb.driver_name}</div>
                        <div className="text-ink-muted font-mono">
                          {wb.vehicle_plate}
                          {wb.driver_license ? ` · ${wb.driver_license}` : ''}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs text-ink">
                        <div className="truncate max-w-[220px]" title={wb.origin_address}>
                          {wb.origin_address}
                        </div>
                        <div
                          className="text-ink-muted truncate max-w-[220px]"
                          title={wb.destination_address}
                        >
                          → {wb.destination_address}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <div className="text-ink">{wb.cargo_description}</div>
                        <div className="text-ink-muted tabular-nums">
                          {formatDecimal(wb.cargo_weight_kg)} kg
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-col items-start gap-1">
                          <Badge tone={waybillStatusTone(wb.status)}>
                            {waybillStatusLabel(wb.status, t)}
                          </Badge>
                          {wb.xml_exported_at && (
                            <span
                              className="text-[11px] text-ink-muted"
                              title={formatDateTime(wb.xml_exported_at)}
                            >
                              {t('XML Exported')}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-5 py-3 text-right">
                        <a
                          href={xmlUrl}
                          download
                          onClick={() => {
                            window.setTimeout(() => {
                              void qc.invalidateQueries({ queryKey: ['compliance', 'waybills'] });
                            }, 800);
                          }}
                          className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
                        >
                          <IconDownload size={14} />
                          {t('Export E-ƏNQ XML')}
                        </a>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={t('New Transport Waybill (E-ƏNQ)')}
        size="lg"
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createWaybill.mutate();
          }}
          className="space-y-4"
        >
          {formError && <Alert>{formError}</Alert>}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label={t('Dispatch Date')} required>
              <Input
                required
                type="date"
                value={dispatchDate}
                onChange={(e) => setDispatchDate(e.target.value)}
              />
            </Field>
            <Field label={t('Vehicle Plate')} required>
              <Input
                required
                minLength={2}
                maxLength={32}
                className="font-mono uppercase"
                placeholder="99-AA-123"
                value={vehiclePlate}
                onChange={(e) => setVehiclePlate(e.target.value)}
              />
            </Field>
            <Field label={t('Cargo Weight (kg)')}>
              <Input
                className="tabular-nums"
                placeholder="1250.00"
                value={cargoWeightKg}
                onChange={(e) => setCargoWeightKg(e.target.value)}
              />
            </Field>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('Driver Name')} required>
              <Input
                required
                maxLength={200}
                placeholder="Elvin Məmmədov"
                value={driverName}
                onChange={(e) => setDriverName(e.target.value)}
              />
            </Field>
            <Field label={t('Driver License')}>
              <Input
                maxLength={64}
                className="font-mono"
                placeholder="AZ-DL-123456"
                value={driverLicense}
                onChange={(e) => setDriverLicense(e.target.value)}
              />
            </Field>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('Origin Address')} required>
              <Input
                required
                maxLength={300}
                placeholder="Bakı ş., Nizami r., Heydər Əliyev pr. 115"
                value={originAddress}
                onChange={(e) => setOriginAddress(e.target.value)}
              />
            </Field>
            <Field label={t('Destination Address')} required>
              <Input
                required
                maxLength={300}
                placeholder="Sumqayıt ş., Sənaye zonası 4"
                value={destinationAddress}
                onChange={(e) => setDestinationAddress(e.target.value)}
              />
            </Field>
          </div>

          <Field label={t('Cargo Description')} required>
            <Input
              required
              maxLength={300}
              placeholder="Sənaye avadanlığı və ehtiyat hissələri"
              value={cargoDescription}
              onChange={(e) => setCargoDescription(e.target.value)}
            />
          </Field>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setModalOpen(false)}>
              {t('Cancel')}
            </Button>
            <Button type="submit" variant="primary" disabled={createWaybill.isPending}>
              {createWaybill.isPending ? t('Processing…') : t('Create Waybill')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 3: DataMatrix Track & Trace (Markalanma)                               */
/* -------------------------------------------------------------------------- */

function TrackTraceTab({
  activeCompanyId,
  canDraft,
  canReadProducts,
}: {
  activeCompanyId: string;
  canDraft: boolean;
  canReadProducts: boolean;
}) {
  const { t, formatDateTime } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<'all' | TrackTraceStatus>('all');
  const [search, setSearch] = useState('');
  const [modalOpen, setModalOpen] = useState(false);
  const [formError, setFormError] = useState('');

  // Form fields
  const [datamatrixCode, setDatamatrixCode] = useState('');
  const [gtin, setGtin] = useState('');
  const [serial, setSerial] = useState('');
  const [batchLot, setBatchLot] = useState('');
  const [productId, setProductId] = useState('');

  const codesQ = useQuery({
    queryKey: ['compliance', 'track-trace', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/compliance/track-trace', {
        params: { query: { company_id: activeCompanyId } },
      });
      if (error) throw error;
      return data;
    },
  });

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

  const registerMutation = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/compliance/track-trace', {
        body: {
          company_id: activeCompanyId,
          product_id: productId || null,
          datamatrix_code: datamatrixCode.trim(),
          gtin: gtin.trim() || null,
          serial: serial.trim() || null,
          batch_lot: batchLot.trim() || null,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['compliance', 'track-trace'] });
      setModalOpen(false);
      toast.success(t('DataMatrix code registered.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const statusMutation = useMutation({
    mutationFn: async ({ codeId, status }: { codeId: string; status: TrackTraceStatus }) => {
      const { data, error } = await api.PATCH('/api/v1/compliance/track-trace/{code_id}/status', {
        params: { path: { code_id: codeId } },
        body: { status },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['compliance', 'track-trace'] });
      toast.success(t('Track & trace status updated.'));
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  });

  function openRegisterModal() {
    setFormError('');
    setDatamatrixCode('');
    setGtin('');
    setSerial('');
    setBatchLot('');
    setProductId('');
    setModalOpen(true);
  }

  const products = productsQ.data ?? [];
  const productById = new Map(products.map((p) => [p.id, p]));

  const allCodes = codesQ.data ?? [];
  const q = search.trim().toLowerCase();
  const filteredCodes = allCodes.filter((item) => {
    if (statusFilter !== 'all' && item.status !== statusFilter) return false;
    if (!q) return true;
    return (
      item.datamatrix_code.toLowerCase().includes(q) ||
      (item.gtin ?? '').toLowerCase().includes(q) ||
      (item.serial ?? '').toLowerCase().includes(q) ||
      (item.batch_lot ?? '').toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title={t('DataMatrix Track & Trace (Markalanma)')}
          subtitle={t(
            'Register GS1 DataMatrix serialization codes and manage lifecycle status for excise and mandatory marking compliance.',
          )}
          action={
            canDraft && (
              <Button size="sm" variant="primary" onClick={openRegisterModal}>
                <IconPlus size={14} />
                {t('Register DataMatrix')}
              </Button>
            )
          }
        />

        <div className="px-5 py-3 border-b border-border flex flex-wrap items-center justify-between gap-3 bg-surface-subtle/30">
          <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
            {(
              [
                { id: 'all', label: t('All') },
                ...TRACK_TRACE_STATUSES.map((s) => ({ id: s.value, label: t(s.label) })),
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setStatusFilter(f.id)}
                className={`px-2.5 h-8 font-medium cursor-pointer ${
                  statusFilter === f.id
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          <Input
            className="h-8 w-64 text-xs"
            placeholder={t('Search DataMatrix, GTIN, serial, lot…')}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        {codesQ.isError && (
          <QueryError
            error={codesQ.error}
            onRetry={() => void codesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {filteredCodes.length === 0 && !codesQ.isLoading && !codesQ.isError ? (
          <EmptyState
            title={t('No DataMatrix codes registered yet')}
            description={t(
              'Register serialized GS1 DataMatrix codes to track inventory lifecycle from stock to sale or export.',
            )}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('DataMatrix Code')}</th>
                  <th className="px-4 py-2.5">{t('GTIN')}</th>
                  <th className="px-4 py-2.5">{t('Serial / Batch Lot')}</th>
                  <th className="px-4 py-2.5">{t('Product')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5">{t('Registered')}</th>
                  {canDraft && <th className="px-5 py-2.5 text-right">{t('Actions')}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {filteredCodes.map((item) => {
                  const prod = item.product_id ? productById.get(item.product_id) : undefined;
                  return (
                    <tr key={item.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3 font-mono text-xs font-semibold text-ink">
                        <div
                          className="truncate max-w-[240px]"
                          title={item.datamatrix_code}
                        >
                          {item.datamatrix_code}
                        </div>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-ink-muted">
                        {item.gtin || '—'}
                      </td>
                      <td className="px-4 py-3 text-xs font-mono">
                        <div className="text-ink">{item.serial || '—'}</div>
                        <div className="text-ink-muted">{item.batch_lot || '—'}</div>
                      </td>
                      <td className="px-4 py-3 text-xs text-ink-muted">
                        {prod ? `${prod.sku} · ${prod.name}` : '—'}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={trackTraceTone(item.status)}>
                          {trackTraceLabel(item.status, t)}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-xs text-ink-muted tabular-nums">
                        {formatDateTime(item.created_at)}
                      </td>
                      {canDraft && (
                        <td className="px-5 py-3 text-right">
                          <Select
                            aria-label={`${t('Status')} ${item.datamatrix_code}`}
                            className="h-8 w-36 text-xs ml-auto"
                            value={item.status}
                            disabled={statusMutation.isPending}
                            onChange={(e) => {
                              const nextStatus = e.target.value as TrackTraceStatus;
                              if (nextStatus !== item.status) {
                                statusMutation.mutate({ codeId: item.id, status: nextStatus });
                              }
                            }}
                          >
                            {TRACK_TRACE_STATUSES.map((s) => (
                              <option key={s.value} value={s.value}>
                                {t(s.label)}
                              </option>
                            ))}
                          </Select>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={t('Register DataMatrix Code')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            registerMutation.mutate();
          }}
          className="space-y-4"
        >
          {formError && <Alert>{formError}</Alert>}

          <Field label={t('DataMatrix Code')} required>
            <Input
              required
              minLength={4}
              maxLength={160}
              className="font-mono"
              placeholder="010476000000001521SER00001"
              value={datamatrixCode}
              onChange={(e) => setDatamatrixCode(e.target.value)}
            />
          </Field>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('GTIN')}>
              <Input
                maxLength={32}
                className="font-mono"
                placeholder="04760000000015"
                value={gtin}
                onChange={(e) => setGtin(e.target.value)}
              />
            </Field>
            <Field label={t('Serial Number')}>
              <Input
                maxLength={64}
                className="font-mono"
                placeholder="SER00001"
                value={serial}
                onChange={(e) => setSerial(e.target.value)}
              />
            </Field>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('Batch / Lot')}>
              <Input
                maxLength={64}
                className="font-mono"
                placeholder="LOT-2026-01"
                value={batchLot}
                onChange={(e) => setBatchLot(e.target.value)}
              />
            </Field>
            {canReadProducts && (
              <Field label={t('Product (optional)')}>
                <Select value={productId} onChange={(e) => setProductId(e.target.value)}>
                  <option value="">{t('No product linked')}</option>
                  {products.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.sku} — {p.name}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setModalOpen(false)}>
              {t('Cancel')}
            </Button>
            <Button type="submit" variant="primary" disabled={registerMutation.isPending}>
              {registerMutation.isPending ? t('Processing…') : t('Register Code')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 4: ESG Scope 1 & 2 Carbon Footprint                                    */
/* -------------------------------------------------------------------------- */

function EsgTab({ activeCompanyId, canDraft }: { activeCompanyId: string; canDraft: boolean }) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const [selectedYear, setSelectedYear] = useState<number>(defaultEsgYear);
  const [periodMonth, setPeriodMonth] = useState<number>(() => new Date().getMonth() + 1);
  const [scope, setScope] = useState<EsgScope>('scope_1');
  const [category, setCategory] = useState<EsgCategory>('fuel_diesel');
  const [activityAmount, setActivityAmount] = useState('');
  const [notes, setNotes] = useState('');
  const [formError, setFormError] = useState('');

  const summaryQ = useQuery({
    queryKey: ['compliance', 'esg-summary', activeCompanyId, selectedYear],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/compliance/esg-summary', {
        params: { query: { company_id: activeCompanyId, year: selectedYear } },
      });
      if (error) throw error;
      return data;
    },
  });

  const emissionsQ = useQuery({
    queryKey: ['compliance', 'esg-emissions', activeCompanyId, selectedYear],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/compliance/esg-emissions', {
        params: { query: { company_id: activeCompanyId, year: selectedYear } },
      });
      if (error) throw error;
      return data;
    },
  });

  const recordMutation = useMutation({
    mutationFn: async () => {
      if (!isPositiveDecimal(activityAmount)) {
        throw new Error(t('Activity amount must be greater than zero.'));
      }
      const { data, error } = await api.POST('/api/v1/compliance/esg-emissions', {
        body: {
          company_id: activeCompanyId,
          period_year: selectedYear,
          period_month: periodMonth,
          scope,
          category,
          activity_amount: activityAmount.trim(),
          notes: notes.trim() || null,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['compliance', 'esg-summary'] });
      void qc.invalidateQueries({ queryKey: ['compliance', 'esg-emissions'] });
      setActivityAmount('');
      setNotes('');
      setFormError('');
      toast.success(t('ESG emission activity recorded.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const summary = summaryQ.data;
  const rows = emissionsQ.data ?? [];
  const selectedCatMeta = ESG_CATEGORIES.find((c) => c.value === category) ?? ESG_CATEGORIES[0];

  const yearOptions = Array.from({ length: 11 }, (_, idx) => 2024 + idx);

  return (
    <div className="space-y-5">
      {/* Annual Summary Header & KPIs */}
      <Card>
        <CardHeader
          title={t('ESG Scope 1 & 2 Carbon Footprint')}
          subtitle={t(
            'Annual GHG Protocol Scope 1 (direct fuel) and Scope 2 (purchased electricity) emissions summary.',
          )}
          action={
            <div className="flex items-center gap-2">
              <span className="text-xs text-ink-muted">{t('Year')}:</span>
              <Select
                aria-label={t('Year')}
                className="h-8 w-28 text-xs"
                value={String(selectedYear)}
                onChange={(e) => setSelectedYear(Number.parseInt(e.target.value, 10))}
              >
                {yearOptions.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </Select>
            </div>
          }
        />

        {summaryQ.isError && (
          <QueryError
            error={summaryQ.error}
            onRetry={() => void summaryQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 p-5">
          <div className="rounded-md border border-border bg-surface-subtle/50 p-3.5">
            <div className="text-xs text-ink-muted">{t('Scope 1 Emissions (Direct)')}</div>
            <div className="mt-1.5 text-lg font-semibold tabular-nums text-ink">
              {summary ? `${formatDecimal(summary.scope_1_kg_co2e)} kg CO2e` : '—'}
            </div>
          </div>

          <div className="rounded-md border border-border bg-surface-subtle/50 p-3.5">
            <div className="text-xs text-ink-muted">{t('Scope 2 Emissions (Indirect Energy)')}</div>
            <div className="mt-1.5 text-lg font-semibold tabular-nums text-ink">
              {summary ? `${formatDecimal(summary.scope_2_kg_co2e)} kg CO2e` : '—'}
            </div>
          </div>

          <div className="rounded-md border border-success/30 bg-success-soft/30 p-3.5">
            <div className="text-xs text-ink-muted">{t('Total Carbon Footprint')}</div>
            <div className="mt-1.5 text-lg font-semibold tabular-nums text-success">
              {summary ? `${formatDecimal(summary.total_tonnes_co2e)} t CO2e` : '—'}
            </div>
          </div>

          <div className="rounded-md border border-primary/30 bg-primary-soft/30 p-3.5">
            <div className="text-xs text-ink-muted">{t('Recorded Activities')}</div>
            <div className="mt-1.5 text-lg font-semibold tabular-nums text-primary">
              {summary ? summary.record_count : '—'}
            </div>
          </div>
        </div>
      </Card>

      {/* Record Emission Activity Form */}
      {canDraft && (
        <Card>
          <CardHeader
            title={t('Record ESG Emission Activity')}
            subtitle={t(
              'Log monthly fuel, natural gas, or grid electricity consumption to auto-calculate CO2e.',
            )}
          />
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              setFormError('');
              recordMutation.mutate();
            }}
            className="p-5 space-y-4"
          >
            {formError && <Alert>{formError}</Alert>}

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
              <Field label={t('Month')} required>
                <Select
                  value={String(periodMonth)}
                  onChange={(e) => setPeriodMonth(Number.parseInt(e.target.value, 10))}
                >
                  {MONTHS.map((m) => (
                    <option key={m.value} value={m.value}>
                      {t(m.label)}
                    </option>
                  ))}
                </Select>
              </Field>

              <Field label={t('Category')} required>
                <Select
                  value={category}
                  onChange={(e) => {
                    const nextCat = e.target.value as EsgCategory;
                    setCategory(nextCat);
                    const meta = ESG_CATEGORIES.find((c) => c.value === nextCat);
                    if (meta) setScope(meta.defaultScope);
                  }}
                >
                  {ESG_CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {t(c.label)}
                    </option>
                  ))}
                </Select>
              </Field>

              <Field label={t('Scope')} required>
                <Select
                  value={scope}
                  onChange={(e) => setScope(e.target.value as EsgScope)}
                >
                  <option value="scope_1">{t('Scope 1 (Direct)')}</option>
                  <option value="scope_2">{t('Scope 2 (Indirect Energy)')}</option>
                </Select>
              </Field>

              <Field label={`${t('Activity Amount')} (${selectedCatMeta.unit})`} required>
                <Input
                  required
                  className="tabular-nums"
                  placeholder={`1000 (${selectedCatMeta.factor} kg/${selectedCatMeta.unit})`}
                  value={activityAmount}
                  onChange={(e) => setActivityAmount(e.target.value)}
                />
              </Field>

              <Field label={t('Notes')}>
                <Input
                  maxLength={500}
                  placeholder="Fleet diesel / Office utility bill"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                />
              </Field>
            </div>

            <div className="flex items-center justify-end">
              <Button type="submit" variant="primary" disabled={recordMutation.isPending}>
                <IconPlus size={15} />
                {recordMutation.isPending ? t('Processing…') : t('Record Emission')}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Emission Ledger Table */}
      <Card>
        <CardHeader
          title={t('Emission Ledger')}
          subtitle={t('Recorded Scope 1 & 2 emission entries for the selected reporting year.')}
        />

        {emissionsQ.isError && (
          <QueryError
            error={emissionsQ.error}
            onRetry={() => void emissionsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {rows.length === 0 && !emissionsQ.isLoading && !emissionsQ.isError ? (
          <EmptyState
            title={t('No ESG emissions recorded for this year')}
            description={t(
              'Use the form above to record diesel, petrol, natural gas, or electricity consumption.',
            )}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Period')}</th>
                  <th className="px-4 py-2.5">{t('Scope')}</th>
                  <th className="px-4 py-2.5">{t('Category')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Activity')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Emission Factor')}</th>
                  <th className="px-4 py-2.5 text-right">{t('CO2e (kg)')}</th>
                  <th className="px-5 py-2.5">{t('Notes')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {rows.map((row) => (
                  <tr key={row.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-2.5 font-mono text-xs font-semibold text-ink tabular-nums">
                      {row.period_year}-{String(row.period_month).padStart(2, '0')}
                    </td>
                    <td className="px-4 py-2.5">
                      <Badge tone={row.scope === 'scope_1' ? 'primary' : 'success'}>
                        {row.scope === 'scope_1'
                          ? t('Scope 1 (Direct)')
                          : t('Scope 2 (Indirect Energy)')}
                      </Badge>
                    </td>
                    <td className="px-4 py-2.5 text-xs text-ink">
                      {esgCategoryLabel(row.category, t)}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-xs text-ink">
                      {formatDecimal(row.activity_amount)} {row.activity_unit}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-xs text-ink-muted">
                      {formatDecimal(row.emission_factor_kg_co2e)} kg/{row.activity_unit}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums font-semibold text-ink">
                      {formatDecimal(row.co2e_kg)}
                    </td>
                    <td className="px-5 py-2.5 text-xs text-ink-muted">
                      {row.notes || '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 5: 1C Bulk Migration                                                   */
/* -------------------------------------------------------------------------- */

function OneCMigrationTab({
  activeCompanyId,
  canSetup,
}: {
  activeCompanyId: string;
  canSetup: boolean;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [jsonText, setJsonText] = useState('');
  const [parseError, setParseError] = useState('');
  const [result, setResult] = useState<OneCMigrationOut | null>(null);

  const migrateMutation = useMutation({
    mutationFn: async (payload: {
      accounts: OneCAccountIn[];
      parties: OneCPartyIn[];
      products: OneCProductIn[];
    }) => {
      const { data, error } = await api.POST('/api/v1/compliance/migrate-1c', {
        body: {
          company_id: activeCompanyId,
          accounts: payload.accounts,
          parties: payload.parties,
          products: payload.products,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (data) => {
      setResult(data);
      setParseError('');
      void qc.invalidateQueries({ queryKey: ['parties'] });
      void qc.invalidateQueries({ queryKey: ['inventory', 'products'] });
      void qc.invalidateQueries({ queryKey: ['accounting'] });
      void qc.invalidateQueries({ queryKey: ['compliance', 'cfo-copilot'] });
      toast.success(t('1C migration completed.'));
    },
    onError: (err) => setParseError(extractErrorMessage(err)),
  });

  function handleLoadSample() {
    setJsonText(JSON.stringify(SAMPLE_1C_PAYLOAD, null, 2));
    setParseError('');
    setResult(null);
    toast.success(t('Sample 1C JSON loaded.'));
  }

  async function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      setJsonText(text);
      setParseError('');
      setResult(null);
    } catch {
      setParseError(t('Invalid JSON syntax.'));
    } finally {
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setParseError('');

    let parsed: unknown;
    try {
      parsed = JSON.parse(jsonText);
    } catch {
      setParseError(t('Invalid JSON syntax.'));
      return;
    }

    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      setParseError(t('JSON root must be an object with accounts, parties, or products arrays.'));
      return;
    }

    const obj = parsed as Record<string, unknown>;
    const accounts = Array.isArray(obj.accounts) ? (obj.accounts as OneCAccountIn[]) : [];
    const parties = Array.isArray(obj.parties) ? (obj.parties as OneCPartyIn[]) : [];
    const products = Array.isArray(obj.products) ? (obj.products as OneCProductIn[]) : [];

    if (accounts.length === 0 && parties.length === 0 && products.length === 0) {
      setParseError(t('Provide at least one account, party, or product to migrate.'));
      return;
    }

    migrateMutation.mutate({ accounts, parties, products });
  }

  const totalImported = result
    ? result.accounts_imported + result.parties_imported + result.products_imported
    : 0;
  const totalSkipped = result
    ? result.accounts_skipped + result.parties_skipped + result.products_skipped
    : 0;

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title={t('1C Bulk Migration (JSON)')}
          subtitle={t(
            'Idempotently import Chart of Accounts, Counterparties (Customers/Vendors), and Products from a 1C:Enterprise JSON export.',
          )}
          action={
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" variant="secondary" onClick={handleLoadSample}>
                <IconFileCode size={14} />
                {t('Load Sample 1C JSON')}
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => fileInputRef.current?.click()}
              >
                <IconUpload size={14} />
                {t('Upload JSON File')}
              </Button>
              <input
                ref={fileInputRef}
                type="file"
                accept=".json,application/json"
                className="hidden"
                onChange={(e) => void handleFileChange(e)}
              />
            </div>
          }
        />

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          {!canSetup && (
            <Alert tone="warning">
              {t('Accounting setup write permission is required to execute 1C bulk migration.')}
            </Alert>
          )}
          {parseError && <Alert>{parseError}</Alert>}

          <Field label={t('1C Export JSON Payload')} required>
            <textarea
              required
              rows={12}
              value={jsonText}
              onChange={(e) => setJsonText(e.target.value)}
              placeholder={JSON.stringify(SAMPLE_1C_PAYLOAD, null, 2)}
              className="w-full rounded-md border border-border-strong bg-surface p-3 font-mono text-xs text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/15"
            />
          </Field>

          <p className="text-xs text-ink-muted">
            {t(
              'Paste JSON containing accounts, parties, and/or products arrays. Existing codes, VOENs, and SKUs are safely skipped.',
            )}
          </p>

          <div className="flex justify-end">
            <Button
              type="submit"
              variant="primary"
              disabled={!canSetup || migrateMutation.isPending || !jsonText.trim()}
            >
              <IconDatabaseImport size={15} />
              {migrateMutation.isPending ? t('Migrating…') : t('Run 1C Migration')}
            </Button>
          </div>
        </form>
      </Card>

      {result && (
        <Card>
          <CardHeader title={t('Migration Summary')} />
          <div className="p-5 pb-3">
            <Alert tone="success">{t('1C migration completed.')}</Alert>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Entity')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Imported')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Skipped')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                <tr className="hover:bg-surface-subtle/60">
                  <td className="px-5 py-2.5 font-medium text-ink">{t('Accounts')}</td>
                  <td className="px-4 py-2.5 text-right tabular-nums text-success font-semibold">
                    {result.accounts_imported}
                  </td>
                  <td className="px-5 py-2.5 text-right tabular-nums text-ink-muted">
                    {result.accounts_skipped}
                  </td>
                </tr>
                <tr className="hover:bg-surface-subtle/60">
                  <td className="px-5 py-2.5 font-medium text-ink">{t('Parties')}</td>
                  <td className="px-4 py-2.5 text-right tabular-nums text-success font-semibold">
                    {result.parties_imported}
                  </td>
                  <td className="px-5 py-2.5 text-right tabular-nums text-ink-muted">
                    {result.parties_skipped}
                  </td>
                </tr>
                <tr className="hover:bg-surface-subtle/60">
                  <td className="px-5 py-2.5 font-medium text-ink">{t('Products')}</td>
                  <td className="px-4 py-2.5 text-right tabular-nums text-success font-semibold">
                    {result.products_imported}
                  </td>
                  <td className="px-5 py-2.5 text-right tabular-nums text-ink-muted">
                    {result.products_skipped}
                  </td>
                </tr>
                <tr className="bg-surface-subtle/60 font-semibold">
                  <td className="px-5 py-2.5 text-ink">{t('Total')}</td>
                  <td className="px-4 py-2.5 text-right tabular-nums text-primary">
                    {totalImported}
                  </td>
                  <td className="px-5 py-2.5 text-right tabular-nums text-ink-muted">
                    {totalSkipped}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
