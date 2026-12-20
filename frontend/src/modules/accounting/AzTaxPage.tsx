import { IconCurrencyManat, IconFileSpreadsheet } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/client';
import { formatDecimal, formatMoney } from '../../components/money';
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Input,
  PageHeader,
  QueryError,
} from '../../components/ui';
import { useT } from '../../i18n';

export function AzTaxPage({ activeCompanyId }: { activeCompanyId: string | null }) {
  const { t } = useT();
  const today = new Date();
  const [startDate, setStartDate] = useState(
    `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-01`,
  );
  const [endDate, setEndDate] = useState(today.toISOString().slice(0, 10));

  const vatQ = useQuery({
    queryKey: ['accounting', 'vat-summary', activeCompanyId, startDate, endDate],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/accounting/vat-summary', {
        params: {
          query: {
            company_id: activeCompanyId!,
            start_date: startDate,
            end_date: endDate,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const simpQ = useQuery({
    queryKey: ['accounting', 'simplified-tax', activeCompanyId, startDate, endDate],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/accounting/simplified-tax-summary', {
        params: {
          query: {
            company_id: activeCompanyId!,
            start_date: startDate,
            end_date: endDate,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const rulesQ = useQuery({
    queryKey: ['localization', 'AZ', 'tax-rules', endDate],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/localization/{country_code}/tax-rules', {
        params: { path: { country_code: 'AZ' }, query: { as_of: endDate } },
      });
      if (error) throw error;
      return data;
    },
  });

  const [loadFx, setLoadFx] = useState(false);
  const fxQ = useQuery({
    queryKey: ['localization', 'AZ', 'fx-rates', endDate],
    enabled: loadFx,
    retry: false,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/localization/AZ/fx-rates', {
        params: { query: { as_of: endDate } },
      });
      if (error) throw error;
      return data;
    },
  });

  const vatRows = vatQ.data ?? [];
  const simpRows = simpQ.data ?? [];
  const rules = rulesQ.data ?? [];
  const fxRates = (fxQ.data?.rates ?? []).slice(0, 8);
  const exportUrl = activeCompanyId
    ? `/api/v1/exports/az-tax.xlsx?company_id=${encodeURIComponent(activeCompanyId)}&start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(endDate)}`
    : null;

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('Accounting')}
        title={t('AZ Tax & VAT')}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Input
              type="date"
              className="h-8 w-36 text-xs"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
            <span className="text-xs text-ink-muted">→</span>
            <Input
              type="date"
              className="h-8 w-36 text-xs"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
            {exportUrl && (
              <a
                href={exportUrl}
                download
                className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
              >
                <IconFileSpreadsheet size={15} />
                {t('Export Excel')}
              </a>
            )}
          </div>
        }
      />

      <Card>
        <CardHeader
          title={t('Simplified Tax (2%)')}
          subtitle={t('For Azerbaijan micro & small businesses (Tax Code Art. 220.1) — 2% on issued gross turnover.')}
        />
        {simpQ.isError && (
          <QueryError
            error={simpQ.error}
            onRetry={() => void simpQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {simpRows.length === 0 && !simpQ.isLoading && !simpQ.isError ? (
          <EmptyState
            title={t('No records found')}
            description="Issue an invoice within this date range to calculate Simplified Tax."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Currency')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Invoices')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Gross Turnover')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Rate')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Simplified Tax Payable')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {simpRows.map((row) => (
                  <tr key={row.currency}>
                    <td className="px-5 py-3 font-semibold text-ink">{row.currency}</td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                      {row.invoice_count}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink">
                      {formatMoney(row.gross_turnover, row.currency)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                      {formatDecimal(row.tax_rate_percent)}%
                    </td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums text-primary">
                      {formatMoney(row.simplified_tax_payable, row.currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader
          title={t('ƏDV (VAT 18%) Summary — Output vs Input')}
          subtitle={t('Calculated from issued Sales Invoices (less Credit Notes) and posted Vendor Bills.')}
        />
        {vatQ.isError && (
          <QueryError
            error={vatQ.error}
            onRetry={() => void vatQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {vatRows.length === 0 && !vatQ.isLoading && !vatQ.isError ? (
          <EmptyState
            title={t('No records found')}
            description="Issue an invoice or post a vendor bill within this date range to calculate ƏDV."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Currency')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Sales Base')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Output ƏDV')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Purchase Base')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Input ƏDV')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Net ƏDV Payable')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {vatRows.map((row) => (
                  <tr key={row.currency}>
                    <td className="px-5 py-3 font-semibold text-ink">{row.currency}</td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                      {formatMoney(row.sales_taxable_base, row.currency)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink">
                      {formatMoney(row.output_vat, row.currency)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                      {formatMoney(row.purchase_taxable_base, row.currency)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink">
                      {formatMoney(row.input_vat, row.currency)}
                    </td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums text-primary">
                      {formatMoney(row.net_vat_payable, row.currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader
          title={t('Azerbaijan Effective-Dated Tax Rules (AZ Pack)')}
          subtitle={t('Tax Code of the Republic of Azerbaijan — active rates for selected period.')}
        />
        {rulesQ.isError && (
          <QueryError
            error={rulesQ.error}
            onRetry={() => void rulesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        <div className="divide-y divide-border">
          {rules.map((r) => (
            <div key={r.code} className="px-5 py-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-ink">{r.code}</span>
                  <span className="text-sm text-ink">{r.name}</span>
                </div>
                <div className="text-xs text-ink-muted mt-0.5">{r.citation}</div>
              </div>
              <Badge tone="primary">{formatDecimal(r.rate_percent)}%</Badge>
            </div>
          ))}
        </div>
      </Card>

      <Card>
        <CardHeader
          title={t('CBAR Official Daily Exchange Rates')}
          subtitle="Central Bank of Azerbaijan (cbar.az) official AZN rates for import/export invoices."
          action={
            <Button size="sm" onClick={() => setLoadFx(true)} disabled={fxQ.isFetching}>
              <IconCurrencyManat size={14} />
              {fxQ.isFetching ? '…' : t('Load CBAR Rates')}
            </Button>
          }
        />
        {fxQ.isError && (
          <QueryError
            error={fxQ.error}
            onRetry={() => void fxQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {fxRates.length > 0 && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 p-4">
            {fxRates.map((r) => (
              <div
                key={r.code}
                className="rounded-md border border-border bg-surface-subtle/50 p-3 text-xs"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-ink">{r.code}</span>
                  <span className="text-ink-muted">×{r.nominal}</span>
                </div>
                <div className="mt-1 text-base font-semibold tabular-nums text-primary">
                  {Number(r.rate_per_unit).toFixed(4)} AZN
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
