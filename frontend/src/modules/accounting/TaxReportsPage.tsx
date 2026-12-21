import {
  IconBook,
  IconCalculator,
  IconCheck,
  IconFileSpreadsheet,
  IconFileTypePdf,
  IconReceiptTax,
  IconReportMoney,
  IconScale,
  IconShieldCheck,
  IconX,
} from '@tabler/icons-react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { usePartiesLookup } from '../../api/queries';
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
  PageHeader,
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

const WHT_KINDS = [
  { value: 'dividend', label: 'Dividend (5%)' },
  { value: 'interest', label: 'Interest (10%)' },
  { value: 'rent', label: 'Rent (10%)' },
  { value: 'royalty', label: 'Royalty (10%)' },
  { value: 'non_resident_service', label: 'Non-Resident Service (10%)' },
  { value: 'international_freight', label: 'International Freight (6%)' },
  { value: 'insurance', label: 'Insurance (4%)' },
  { value: 'low_tax_jurisdiction', label: 'Low-Tax Jurisdiction (14%)' },
] as const;

export function TaxReportsPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const today = new Date();
  const [dateFrom, setDateFrom] = useState(`${today.getFullYear()}-01-01`);
  const [dateTo, setDateTo] = useState(today.toISOString().slice(0, 10));
  const [activeTab, setActiveTab] = useState<'vat' | 'calculators' | 'reports'>('vat');

  // VAT Threshold state
  const [posCashlessInput, setPosCashlessInput] = useState('0');

  // Calculators state
  const [voenInput, setVoenInput] = useState('');
  const [ptGross, setPtGross] = useState('100000');
  const [ptDeductible, setPtDeductible] = useState('60000');
  const [ptNonDeductible, setPtNonDeductible] = useState('0');
  const [ptIsMicro, setPtIsMicro] = useState(true);
  const [ptEmployees, setPtEmployees] = useState('3');
  const [ptSocialDebt, setPtSocialDebt] = useState(false);

  const [whtGross, setWhtGross] = useState('10000');
  const [whtKind, setWhtKind] = useState<string>('dividend');
  const [whtCurrency, setWhtCurrency] = useState('AZN');

  // Official Reports state
  const [reportSubTab, setReportSubTab] = useState<'gl' | 'cashflow' | 'reconciliation'>('gl');
  const [selectedPartyId, setSelectedPartyId] = useState('');

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));
  const parties = partiesQ.data ?? [];
  const effectivePartyId = selectedPartyId || parties[0]?.id || '';

  const vatThresholdQ = useQuery({
    queryKey: ['localization', 'AZ', 'vat-threshold', activeCompanyId, dateTo, posCashlessInput],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/localization/AZ/vat-threshold', {
        params: {
          query: {
            company_id: activeCompanyId!,
            as_of: dateTo,
            pos_cashless_turnover_azn: posCashlessInput.trim() || '0',
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const art175Q = useQuery({
    queryKey: ['localization', 'AZ', 'vat-art175', activeCompanyId, dateFrom, dateTo],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/localization/AZ/vat-art175-summary', {
        params: {
          query: {
            company_id: activeCompanyId!,
            date_from: dateFrom,
            date_to: dateTo,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const glQ = useQuery({
    queryKey: ['accounting', 'general-ledger', activeCompanyId, dateFrom, dateTo],
    enabled: Boolean(activeCompanyId && activeTab === 'reports' && reportSubTab === 'gl'),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/accounting/general-ledger', {
        params: {
          query: {
            company_id: activeCompanyId!,
            date_from: dateFrom,
            date_to: dateTo,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const cashFlowQ = useQuery({
    queryKey: ['accounting', 'cash-flow', activeCompanyId, dateFrom, dateTo],
    enabled: Boolean(activeCompanyId && activeTab === 'reports' && reportSubTab === 'cashflow'),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/accounting/cash-flow', {
        params: {
          query: {
            company_id: activeCompanyId!,
            date_from: dateFrom,
            date_to: dateTo,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const reconQ = useQuery({
    queryKey: ['accounting', 'reconciliation-act', activeCompanyId, effectivePartyId, dateFrom, dateTo],
    enabled: Boolean(
      activeCompanyId &&
        effectivePartyId &&
        activeTab === 'reports' &&
        reportSubTab === 'reconciliation',
    ),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/accounting/reconciliation-act', {
        params: {
          query: {
            company_id: activeCompanyId!,
            party_id: effectivePartyId,
            date_from: dateFrom,
            date_to: dateTo,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const voenMutation = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/localization/AZ/voen-validate', {
        body: { voen: voenInput.trim() },
      });
      if (error) throw error;
      return data;
    },
  });

  const profitTaxMutation = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/localization/AZ/profit-tax-calculate', {
        body: {
          gross_revenue: ptGross.trim() || '0',
          deductible_expenses: ptDeductible.trim() || '0',
          non_deductible_expenses: ptNonDeductible.trim() || '0',
          is_micro_enterprise: ptIsMicro,
          avg_employees: Math.max(0, Number.parseInt(ptEmployees, 10) || 0),
          has_social_insurance_debt: ptSocialDebt,
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const whtMutation = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/localization/AZ/wht-calculate', {
        body: {
          gross_amount: whtGross.trim() || '0',
          payment_kind: whtKind,
          currency: whtCurrency.trim().toUpperCase() || 'AZN',
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const taxReturnXlsxUrl = activeCompanyId
    ? `/api/v1/localization/AZ/tax-return.xlsx?company_id=${encodeURIComponent(activeCompanyId)}&date_from=${encodeURIComponent(dateFrom)}&date_to=${encodeURIComponent(dateTo)}`
    : null;

  const reconPdfUrl =
    activeCompanyId && effectivePartyId
      ? `/api/v1/accounting/reconciliation-act.pdf?company_id=${encodeURIComponent(activeCompanyId)}&party_id=${encodeURIComponent(effectivePartyId)}&date_from=${encodeURIComponent(dateFrom)}&date_to=${encodeURIComponent(dateTo)}`
      : null;

  const threshold = vatThresholdQ.data;
  const thresholdPct = Math.min(100, Math.max(0, Number(threshold?.percent_used ?? 0)));
  const thresholdTone =
    threshold?.alert_level === 'exceeded_100' || threshold?.alert_level === 'critical_90'
      ? 'danger'
      : threshold?.alert_level === 'warning_80'
        ? 'warning'
        : 'success';
  const thresholdBarCls =
    thresholdTone === 'danger'
      ? 'bg-danger'
      : thresholdTone === 'warning'
        ? 'bg-warning'
        : 'bg-success';

  const thresholdLabel =
    threshold?.alert_level === 'exceeded_100'
      ? t('Exceeded 100%')
      : threshold?.alert_level === 'critical_90'
        ? t('Critical (90%+)')
        : threshold?.alert_level === 'warning_80'
          ? t('Warning (80%+)')
          : t('Safe');

  const art175 = art175Q.data;

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('Accounting')}
        title={t('AZ 2026 Tax & Reports')}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Input
              type="date"
              className="h-8 w-36 text-xs"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
            />
            <span className="text-xs text-ink-muted">→</span>
            <Input
              type="date"
              className="h-8 w-36 text-xs"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
            />
            {taxReturnXlsxUrl && (
              <a
                href={taxReturnXlsxUrl}
                download
                className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
              >
                <IconFileSpreadsheet size={15} />
                {t('Tax Return XLSX')}
              </a>
            )}
          </div>
        }
      />

      <div className="inline-flex flex-wrap rounded-md border border-border bg-surface p-1 gap-1">
        {(
          [
            { id: 'vat', label: t('VAT Monitor & Art. 175'), icon: <IconReceiptTax size={15} /> },
            { id: 'calculators', label: t('AZ 2026 Calculators'), icon: <IconCalculator size={15} /> },
            { id: 'reports', label: t('Official Financial Reports'), icon: <IconBook size={15} /> },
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

      {activeTab === 'vat' && (
        <div className="space-y-5">
          {!activeCompanyId ? (
            <Card>
              <EmptyState title={t('No company selected')} />
            </Card>
          ) : (
            <>
              <Card>
                <CardHeader
                  title={t('200,000 AZN VAT Registration Threshold Monitor')}
                  subtitle={t('Rolling 12-month taxable turnover with AZ 2026 0.5x retail/catering POS cashless factor.')}
                  action={
                    threshold && (
                      <Badge tone={thresholdTone}>
                        {thresholdLabel} · {formatDecimal(threshold.percent_used)}%
                      </Badge>
                    )
                  }
                />
                {vatThresholdQ.isError && (
                  <QueryError
                    error={vatThresholdQ.error}
                    onRetry={() => void vatThresholdQ.refetch()}
                    retryLabel={t('Retry')}
                  />
                )}
                <div className="p-5 space-y-4">
                  <div className="max-w-xs">
                    <Field label={t('POS Cashless Turnover (AZN, 0.5x factor)')}>
                      <Input
                        className="tabular-nums"
                        value={posCashlessInput}
                        onChange={(e) => setPosCashlessInput(e.target.value)}
                        placeholder="0.00"
                      />
                    </Field>
                  </div>

                  {threshold && (
                    <>
                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-medium text-ink">
                            {t('Effective Turnover')}:{' '}
                            <strong className="tabular-nums">
                              {formatMoney(threshold.effective_turnover_azn, 'AZN')}
                            </strong>
                          </span>
                          <span className="text-ink-muted tabular-nums">
                            {t('Threshold')}: {formatMoney(threshold.threshold_azn, 'AZN')}
                          </span>
                        </div>
                        <div className="h-3 w-full rounded-full bg-surface-subtle border border-border overflow-hidden">
                          <div
                            className={`h-full transition-all duration-300 ${thresholdBarCls}`}
                            style={{ width: `${thresholdPct}%` }}
                          />
                        </div>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 pt-1">
                        <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                          <div className="text-[11px] text-ink-muted">
                            {t('12m Standard Turnover')}
                          </div>
                          <div className="mt-1 text-base font-semibold tabular-nums text-ink">
                            {formatMoney(threshold.rolling_12m_standard_azn, 'AZN')}
                          </div>
                        </div>
                        <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                          <div className="text-[11px] text-ink-muted">
                            {t('12m POS Cashless (0.5x)')}
                          </div>
                          <div className="mt-1 text-base font-semibold tabular-nums text-ink">
                            {formatMoney(threshold.rolling_12m_pos_cashless_azn, 'AZN')}
                          </div>
                        </div>
                        <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                          <div className="text-[11px] text-ink-muted">
                            {t('Effective Turnover')}
                          </div>
                          <div className="mt-1 text-base font-semibold tabular-nums text-primary">
                            {formatMoney(threshold.effective_turnover_azn, 'AZN')}
                          </div>
                        </div>
                        <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                          <div className="text-[11px] text-ink-muted">{t('As of Date')}</div>
                          <div className="mt-1 text-base font-semibold tabular-nums text-ink">
                            {threshold.as_of}
                          </div>
                        </div>
                      </div>
                    </>
                  )}
                </div>
              </Card>

              <Card>
                <CardHeader
                  title={t('Art. 175 VAT Summary (e-Qaimə & Deposit Eligibility)')}
                  subtitle={t('Strict AZ Tax Code Art. 175: input VAT credit requires e-Qaimə, non-cash principal payment, and VAT deposit transfer.')}
                  action={
                    taxReturnXlsxUrl && (
                      <a
                        href={taxReturnXlsxUrl}
                        download
                        className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border border-primary bg-primary text-xs font-medium text-white hover:bg-primary-hover transition-colors"
                      >
                        <IconFileSpreadsheet size={15} />
                        {t('Download Tax Return XLSX')}
                      </a>
                    )
                  }
                />
                {art175Q.isError && (
                  <QueryError
                    error={art175Q.error}
                    onRetry={() => void art175Q.refetch()}
                    retryLabel={t('Retry')}
                  />
                )}
                {art175 && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 p-5">
                    <div className="rounded-md border border-border bg-surface-subtle/50 p-3.5">
                      <div className="text-xs text-ink-muted">{t('Output ƏDV')}</div>
                      <div className="mt-1.5 text-lg font-semibold tabular-nums text-ink">
                        {formatMoney(art175.output_vat_azn, 'AZN')}
                      </div>
                    </div>
                    <div className="rounded-md border border-success/30 bg-success-soft/30 p-3.5">
                      <div className="flex items-center justify-between text-xs text-ink-muted">
                        <span>{t('Eligible Input ƏDV')}</span>
                        <Badge tone="success">{art175.eligible_bill_count} {t('bills')}</Badge>
                      </div>
                      <div className="mt-1.5 text-lg font-semibold tabular-nums text-success">
                        {formatMoney(art175.eligible_input_vat_azn, 'AZN')}
                      </div>
                    </div>
                    <div className="rounded-md border border-warning/30 bg-warning-soft/30 p-3.5">
                      <div className="flex items-center justify-between text-xs text-ink-muted">
                        <span>{t('Ineligible Input ƏDV')}</span>
                        <Badge tone="warning">{art175.ineligible_bill_count} {t('bills')}</Badge>
                      </div>
                      <div className="mt-1.5 text-lg font-semibold tabular-nums text-warning">
                        {formatMoney(art175.ineligible_input_vat_azn, 'AZN')}
                      </div>
                    </div>
                    <div className="rounded-md border border-primary/30 bg-primary-soft/40 p-3.5">
                      <div className="text-xs text-ink-muted">{t('Net ƏDV Payable')}</div>
                      <div className="mt-1.5 text-lg font-semibold tabular-nums text-primary">
                        {formatMoney(art175.net_vat_payable_azn, 'AZN')}
                      </div>
                    </div>
                  </div>
                )}
              </Card>
            </>
          )}
        </div>
      )}

      {activeTab === 'calculators' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* VOEN Validator */}
          <Card>
            <CardHeader
              title={t('VOEN Validator')}
              subtitle={t('Validate 10-digit Azerbaijan Tax ID (ending 1 = Legal Entity, 2 = Individual).')}
            />
            <form
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                voenMutation.mutate();
              }}
              className="p-5 space-y-3.5"
            >
              <div className="flex items-end gap-2">
                <div className="flex-1">
                  <Field label={t('VOEN (10 digits)')} required>
                    <Input
                      required
                      maxLength={32}
                      className="font-mono"
                      placeholder="1400123451"
                      value={voenInput}
                      onChange={(e) => setVoenInput(e.target.value)}
                    />
                  </Field>
                </div>
                <Button type="submit" variant="primary" disabled={voenMutation.isPending}>
                  <IconShieldCheck size={15} />
                  {t('Validate')}
                </Button>
              </div>
              {voenMutation.isError && (
                <Alert>{extractErrorMessage(voenMutation.error)}</Alert>
              )}
              {voenMutation.data && (
                <Alert tone={voenMutation.data.is_valid ? 'success' : 'danger'}>
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      {voenMutation.data.is_valid ? <IconCheck size={16} /> : <IconX size={16} />}
                      <span className="font-medium">{voenMutation.data.message}</span>
                    </div>
                    {voenMutation.data.voen_type && (
                      <Badge tone="primary">{voenMutation.data.voen_type}</Badge>
                    )}
                  </div>
                </Alert>
              )}
            </form>
          </Card>

          {/* WHT (ÖMV) Calculator */}
          <Card>
            <CardHeader
              title={t('Withholding Tax (ÖMV) Calculator')}
              subtitle={t('Calculate Azerbaijan withholding tax at source by payment category.')}
            />
            <form
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                whtMutation.mutate();
              }}
              className="p-5 space-y-3.5"
            >
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <Field label={t('Gross Amount')} required>
                  <Input
                    required
                    className="tabular-nums"
                    value={whtGross}
                    onChange={(e) => setWhtGross(e.target.value)}
                  />
                </Field>
                <Field label={t('Payment Kind')} required>
                  <Select value={whtKind} onChange={(e) => setWhtKind(e.target.value)}>
                    {WHT_KINDS.map((k) => (
                      <option key={k.value} value={k.value}>
                        {t(k.label)}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label={t('Currency')} required>
                  <Input
                    required
                    maxLength={3}
                    value={whtCurrency}
                    onChange={(e) => setWhtCurrency(e.target.value)}
                  />
                </Field>
              </div>
              <Button type="submit" variant="primary" disabled={whtMutation.isPending}>
                <IconCalculator size={15} />
                {t('Calculate WHT')}
              </Button>
              {whtMutation.isError && <Alert>{extractErrorMessage(whtMutation.error)}</Alert>}
              {whtMutation.data && (
                <div className="rounded-md border border-border bg-surface-subtle/60 p-3.5 grid grid-cols-3 gap-3 text-xs">
                  <div>
                    <div className="text-ink-muted">{t('Rate')}</div>
                    <div className="mt-1 text-sm font-semibold tabular-nums">
                      {formatDecimal(whtMutation.data.rate_percent)}%
                    </div>
                  </div>
                  <div>
                    <div className="text-ink-muted">{t('WHT Amount')}</div>
                    <div className="mt-1 text-sm font-semibold tabular-nums text-danger">
                      {formatMoney(whtMutation.data.wht_amount, whtMutation.data.currency)}
                    </div>
                  </div>
                  <div>
                    <div className="text-ink-muted">{t('Net Payable')}</div>
                    <div className="mt-1 text-sm font-semibold tabular-nums text-success">
                      {formatMoney(whtMutation.data.net_payable, whtMutation.data.currency)}
                    </div>
                  </div>
                </div>
              )}
            </form>
          </Card>

          {/* Profit Tax + 75% Micro Relief Calculator */}
          <Card className="lg:col-span-2">
            <CardHeader
              title={t('Profit Tax & 75% Micro-Enterprise Relief Calculator')}
              subtitle={t('Standard 20% corporate profit tax or 5% effective rate with 75% micro relief (Tax Code Art. 106.1.20: >= 3 employees & zero DSMF debt).')}
            />
            <form
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                profitTaxMutation.mutate();
              }}
              className="p-5 space-y-4"
            >
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                <Field label={t('Gross Revenue (AZN)')} required>
                  <Input
                    required
                    className="tabular-nums"
                    value={ptGross}
                    onChange={(e) => setPtGross(e.target.value)}
                  />
                </Field>
                <Field label={t('Deductible Expenses')} required>
                  <Input
                    required
                    className="tabular-nums"
                    value={ptDeductible}
                    onChange={(e) => setPtDeductible(e.target.value)}
                  />
                </Field>
                <Field label={t('Non-Deductible Expenses')}>
                  <Input
                    className="tabular-nums"
                    value={ptNonDeductible}
                    onChange={(e) => setPtNonDeductible(e.target.value)}
                  />
                </Field>
                <Field label={t('Average Employees')}>
                  <Input
                    type="number"
                    min={0}
                    className="tabular-nums"
                    value={ptEmployees}
                    onChange={(e) => setPtEmployees(e.target.value)}
                  />
                </Field>
              </div>

              <div className="flex flex-wrap items-center gap-5 text-xs">
                <label className="inline-flex items-center gap-2 cursor-pointer text-ink">
                  <input
                    type="checkbox"
                    checked={ptIsMicro}
                    onChange={(e) => setPtIsMicro(e.target.checked)}
                    className="rounded border-border-strong"
                  />
                  <span>{t('Micro-enterprise status')}</span>
                </label>
                <label className="inline-flex items-center gap-2 cursor-pointer text-ink">
                  <input
                    type="checkbox"
                    checked={ptSocialDebt}
                    onChange={(e) => setPtSocialDebt(e.target.checked)}
                    className="rounded border-border-strong"
                  />
                  <span>{t('Has social insurance (DSMF) debt')}</span>
                </label>
                <Button type="submit" variant="primary" disabled={profitTaxMutation.isPending}>
                  <IconCalculator size={15} />
                  {t('Calculate Profit Tax')}
                </Button>
              </div>

              {profitTaxMutation.isError && (
                <Alert>{extractErrorMessage(profitTaxMutation.error)}</Alert>
              )}

              {profitTaxMutation.data && (
                <div className="space-y-3">
                  <Alert tone={profitTaxMutation.data.micro_relief_applied ? 'success' : 'warning'}>
                    {profitTaxMutation.data.relief_reason}
                  </Alert>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                    <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                      <div className="text-ink-muted">{t('Accounting Profit')}</div>
                      <div className="mt-1 text-base font-semibold tabular-nums">
                        {formatMoney(profitTaxMutation.data.accounting_profit, 'AZN')}
                      </div>
                    </div>
                    <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                      <div className="text-ink-muted">{t('Taxable Profit')}</div>
                      <div className="mt-1 text-base font-semibold tabular-nums">
                        {formatMoney(profitTaxMutation.data.taxable_profit, 'AZN')}
                      </div>
                    </div>
                    <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                      <div className="text-ink-muted">{t('Effective Rate')}</div>
                      <div className="mt-1 text-base font-semibold tabular-nums">
                        {formatDecimal(profitTaxMutation.data.effective_rate_percent)}%
                      </div>
                    </div>
                    <div className="rounded-md border border-primary/30 bg-primary-soft/40 p-3">
                      <div className="text-ink-muted">{t('Tax Payable')}</div>
                      <div className="mt-1 text-base font-semibold tabular-nums text-primary">
                        {formatMoney(profitTaxMutation.data.tax_payable, 'AZN')}
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </form>
          </Card>
        </div>
      )}

      {activeTab === 'reports' && (
        <div className="space-y-5">
          <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
            {(
              [
                { id: 'gl', label: t('General Ledger'), icon: <IconBook size={14} /> },
                { id: 'cashflow', label: t('IAS 7 Cash Flow'), icon: <IconReportMoney size={14} /> },
                { id: 'reconciliation', label: t('Reconciliation Act (Akt Sverki)'), icon: <IconScale size={14} /> },
              ] as const
            ).map((sub) => (
              <button
                key={sub.id}
                type="button"
                onClick={() => setReportSubTab(sub.id)}
                className={`inline-flex items-center gap-1.5 px-3.5 h-8 font-medium cursor-pointer ${
                  reportSubTab === sub.id
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                {sub.icon}
                {sub.label}
              </button>
            ))}
          </div>

          {!activeCompanyId ? (
            <Card>
              <EmptyState title={t('No company selected')} />
            </Card>
          ) : reportSubTab === 'gl' ? (
            <Card>
              <CardHeader
                title={t('General Ledger')}
                subtitle={`${dateFrom} → ${dateTo}`}
              />
              {glQ.isError && (
                <QueryError
                  error={glQ.error}
                  onRetry={() => void glQ.refetch()}
                  retryLabel={t('Retry')}
                />
              )}
              {(glQ.data?.rows ?? []).length === 0 && !glQ.isLoading && !glQ.isError ? (
                <EmptyState title={t('No records found')} />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse">
                    <thead>
                      <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                        <th className="px-5 py-2.5">{t('Code')}</th>
                        <th className="px-4 py-2.5">{t('Name')}</th>
                        <th className="px-4 py-2.5">{t('Type')}</th>
                        <th className="px-4 py-2.5 text-right">{t('Opening Balance')}</th>
                        <th className="px-4 py-2.5 text-right">{t('Period Debit')}</th>
                        <th className="px-4 py-2.5 text-right">{t('Period Credit')}</th>
                        <th className="px-5 py-2.5 text-right">{t('Closing Balance')}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border text-sm">
                      {(glQ.data?.rows ?? []).map((row) => {
                        const cur = glQ.data?.currency ?? 'AZN';
                        return (
                          <tr key={row.account_id} className="hover:bg-surface-subtle/60">
                            <td className="px-5 py-2.5 font-mono text-xs font-semibold text-ink">
                              {row.code}
                            </td>
                            <td className="px-4 py-2.5 text-ink">{row.name}</td>
                            <td className="px-4 py-2.5 text-xs capitalize text-ink-muted">
                              {row.account_type}
                            </td>
                            <td className="px-4 py-2.5 text-right tabular-nums text-ink-muted">
                              {formatMoney(row.opening_balance, cur)}
                            </td>
                            <td className="px-4 py-2.5 text-right tabular-nums text-ink">
                              {formatMoney(row.period_debit, cur)}
                            </td>
                            <td className="px-4 py-2.5 text-right tabular-nums text-ink">
                              {formatMoney(row.period_credit, cur)}
                            </td>
                            <td className="px-5 py-2.5 text-right tabular-nums font-semibold text-ink">
                              {formatMoney(row.closing_balance, cur)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          ) : reportSubTab === 'cashflow' ? (
            <Card>
              <CardHeader
                title={t('IAS 7 Cash Flow Statement')}
                subtitle={`${dateFrom} → ${dateTo}`}
              />
              {cashFlowQ.isError && (
                <QueryError
                  error={cashFlowQ.error}
                  onRetry={() => void cashFlowQ.refetch()}
                  retryLabel={t('Retry')}
                />
              )}
              {!cashFlowQ.data && !cashFlowQ.isLoading && !cashFlowQ.isError ? (
                <EmptyState title={t('No records found')} />
              ) : (
                cashFlowQ.data && (
                  <div className="divide-y divide-border text-sm">
                    {[
                      { label: t('Opening Cash'), value: cashFlowQ.data.opening_cash, bold: false },
                      {
                        label: t('Operating Activities'),
                        value: cashFlowQ.data.operating_cash_flow,
                        bold: false,
                      },
                      {
                        label: t('Investing Activities'),
                        value: cashFlowQ.data.investing_cash_flow,
                        bold: false,
                      },
                      {
                        label: t('Financing Activities'),
                        value: cashFlowQ.data.financing_cash_flow,
                        bold: false,
                      },
                      {
                        label: t('Net Cash Change'),
                        value: cashFlowQ.data.net_cash_change,
                        bold: true,
                      },
                      {
                        label: t('Closing Cash'),
                        value: cashFlowQ.data.closing_cash,
                        bold: true,
                        highlight: true,
                      },
                    ].map((row) => (
                      <div
                        key={row.label}
                        className={`px-5 py-3 flex items-center justify-between gap-2 ${
                          row.highlight
                            ? 'bg-primary-soft/40 text-base font-semibold'
                            : row.bold
                              ? 'bg-surface-subtle/60 font-semibold'
                              : ''
                        }`}
                      >
                        <span className="text-ink">{row.label}</span>
                        <span
                          className={`tabular-nums ${row.highlight ? 'text-primary' : 'text-ink'}`}
                        >
                          {formatMoney(row.value, cashFlowQ.data.currency)}
                        </span>
                      </div>
                    ))}
                  </div>
                )
              )}
            </Card>
          ) : (
            <Card>
              <CardHeader
                title={t('Party Reconciliation Act (Akt Sverki)')}
                subtitle={t('Counterparty statement of account with printable official reconciliation PDF.')}
                action={
                  <div className="flex flex-wrap items-center gap-2">
                    <Select
                      aria-label={t('Party')}
                      className="h-8 w-56 text-xs"
                      value={effectivePartyId}
                      onChange={(e) => setSelectedPartyId(e.target.value)}
                    >
                      {parties.length === 0 ? (
                        <option value="">{t('No parties available')}</option>
                      ) : (
                        parties.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))
                      )}
                    </Select>
                    {reconPdfUrl && (
                      <a
                        href={reconPdfUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border border-primary bg-primary text-xs font-medium text-white hover:bg-primary-hover transition-colors"
                      >
                        <IconFileTypePdf size={15} />
                        {t('Download PDF')}
                      </a>
                    )}
                  </div>
                }
              />

              {reconQ.isError && (
                <QueryError
                  error={reconQ.error}
                  onRetry={() => void reconQ.refetch()}
                  retryLabel={t('Retry')}
                />
              )}

              {!effectivePartyId ? (
                <EmptyState title={t('Select a party to generate Akt Sverki')} />
              ) : reconQ.data ? (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 px-5 pt-4 text-xs">
                    <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                      <div className="text-ink-muted">{t('Opening Balance')}</div>
                      <div className="mt-1 text-sm font-semibold tabular-nums">
                        {formatMoney(reconQ.data.opening_balance, reconQ.data.currency)}
                      </div>
                    </div>
                    <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                      <div className="text-ink-muted">{t('Total Debit')}</div>
                      <div className="mt-1 text-sm font-semibold tabular-nums">
                        {formatMoney(reconQ.data.total_debit, reconQ.data.currency)}
                      </div>
                    </div>
                    <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                      <div className="text-ink-muted">{t('Total Credit')}</div>
                      <div className="mt-1 text-sm font-semibold tabular-nums">
                        {formatMoney(reconQ.data.total_credit, reconQ.data.currency)}
                      </div>
                    </div>
                    <div className="rounded-md border border-primary/30 bg-primary-soft/40 p-3">
                      <div className="text-ink-muted">{t('Closing Balance')}</div>
                      <div className="mt-1 text-sm font-semibold tabular-nums text-primary">
                        {formatMoney(reconQ.data.closing_balance, reconQ.data.currency)}
                      </div>
                    </div>
                  </div>

                  {reconQ.data.lines.length === 0 ? (
                    <EmptyState title={t('No records found')} />
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left border-collapse">
                        <thead>
                          <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                            <th className="px-5 py-2.5">{t('Date')}</th>
                            <th className="px-4 py-2.5">{t('Entry #')}</th>
                            <th className="px-4 py-2.5">{t('Description')}</th>
                            <th className="px-4 py-2.5 text-right">{t('Debit')}</th>
                            <th className="px-4 py-2.5 text-right">{t('Credit')}</th>
                            <th className="px-5 py-2.5 text-right">{t('Running Balance')}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border text-sm">
                          {reconQ.data.lines.map((ln, idx) => (
                            <tr
                              key={`${ln.entry_date}-${ln.entry_number ?? idx}-${idx}`}
                              className="hover:bg-surface-subtle/60"
                            >
                              <td className="px-5 py-2.5 tabular-nums text-xs text-ink-muted">
                                {ln.entry_date}
                              </td>
                              <td className="px-4 py-2.5 font-mono text-xs text-ink">
                                {ln.entry_number ?? ln.reference ?? '—'}
                              </td>
                              <td className="px-4 py-2.5 text-ink">{ln.description}</td>
                              <td className="px-4 py-2.5 text-right tabular-nums text-ink">
                                {formatMoney(ln.debit, reconQ.data.currency)}
                              </td>
                              <td className="px-4 py-2.5 text-right tabular-nums text-ink">
                                {formatMoney(ln.credit, reconQ.data.currency)}
                              </td>
                              <td className="px-5 py-2.5 text-right tabular-nums font-medium text-ink">
                                {formatMoney(ln.running_balance, reconQ.data.currency)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              ) : null}
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
