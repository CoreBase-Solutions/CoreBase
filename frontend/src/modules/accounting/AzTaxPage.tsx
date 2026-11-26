import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/client';
import { formatDecimal, formatMoney } from '../../components/money';
import { Badge, Card, CardHeader, EmptyState, Input, PageHeader } from '../../components/ui';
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

  const vatRows = vatQ.data ?? [];
  const rules = rulesQ.data ?? [];

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('Accounting')}
        title={t('AZ Tax & VAT')}
        actions={
          <div className="flex items-center gap-2">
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
          </div>
        }
      />

      <Card>
        <CardHeader
          title="ƏDV (VAT) Summary — Output vs Input"
          subtitle="Calculated from issued Sales Invoices (less Credit Notes) and posted Vendor Bills."
        />
        {vatRows.length === 0 ? (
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
                  <th className="px-4 py-2.5 text-right">Sales Base</th>
                  <th className="px-4 py-2.5 text-right">Output ƏDV</th>
                  <th className="px-4 py-2.5 text-right">Purchase Base</th>
                  <th className="px-4 py-2.5 text-right">Input ƏDV</th>
                  <th className="px-5 py-2.5 text-right">Net ƏDV Payable</th>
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
          title="Azerbaijan Effective-Dated Tax Rules (AZ Pack)"
          subtitle="Tax Code of the Republic of Azerbaijan — active rates for selected period."
        />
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
    </div>
  );
}
