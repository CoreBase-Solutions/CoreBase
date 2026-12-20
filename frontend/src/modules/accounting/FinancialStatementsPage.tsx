import { IconFileSpreadsheet } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/client';
import { formatMoney } from '../../components/money';
import { Badge, Card, CardHeader, EmptyState, Input, PageHeader, QueryError } from '../../components/ui';
import { useT } from '../../i18n';

export function FinancialStatementsPage({ activeCompanyId }: { activeCompanyId: string | null }) {
  const { t } = useT();
  const today = new Date();
  const [dateFrom, setDateFrom] = useState(`${today.getFullYear()}-01-01`);
  const [dateTo, setDateTo] = useState(today.toISOString().slice(0, 10));

  const fsQ = useQuery({
    queryKey: ['accounting', 'financial-statements', activeCompanyId, dateFrom, dateTo],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/accounting/financial-statements', {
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

  const fs = fsQ.data;
  const pnl = fs?.income_statement;
  const bs = fs?.balance_sheet;
  const cur = fs?.currency ?? 'AZN';
  const exportUrl = activeCompanyId
    ? `/api/v1/exports/financial-statements.xlsx?company_id=${encodeURIComponent(activeCompanyId)}&date_from=${encodeURIComponent(dateFrom)}&date_to=${encodeURIComponent(dateTo)}`
    : null;

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('Accounting')}
        title={t('Financial Statements')}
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

      {fsQ.isError && (
        <Card>
          <QueryError
            error={fsQ.error}
            onRetry={() => void fsQ.refetch()}
            retryLabel={t('Retry')}
          />
        </Card>
      )}

      {!fs && !fsQ.isLoading && !fsQ.isError ? (
        <Card>
          <EmptyState title={t('No records found')} />
        </Card>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
          <Card>
            <CardHeader
              title={t('Profit & Loss')}
              subtitle={`${dateFrom} → ${dateTo}`}
              action={
                pnl && (
                  <Badge tone={Number(pnl.net_income) >= 0 ? 'success' : 'danger'}>
                    {t('Net Income')}: {formatMoney(pnl.net_income, cur)}
                  </Badge>
                )
              }
            />
            {pnl && (
              <div className="divide-y divide-border text-sm">
                <div className="px-5 py-2 bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  {t('Revenues')}
                </div>
                {pnl.revenues.length === 0 ? (
                  <div className="px-5 py-3 text-xs text-ink-muted">{t('No records found')}</div>
                ) : (
                  pnl.revenues.map((r) => (
                    <div key={r.account_id} className="px-5 py-2.5 flex justify-between gap-2">
                      <div>
                        <span className="font-mono text-xs text-ink-muted mr-2">{r.code}</span>
                        <span className="text-ink">{r.name}</span>
                      </div>
                      <span className="tabular-nums font-medium text-ink">
                        {formatMoney(r.balance, cur)}
                      </span>
                    </div>
                  ))
                )}
                <div className="px-5 py-2.5 flex justify-between font-semibold bg-surface-subtle/60">
                  <span>{t('Total Revenue')}</span>
                  <span className="tabular-nums">{formatMoney(pnl.total_revenue, cur)}</span>
                </div>

                <div className="px-5 py-2 bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  {t('Expenses')}
                </div>
                {pnl.expenses.length === 0 ? (
                  <div className="px-5 py-3 text-xs text-ink-muted">{t('No records found')}</div>
                ) : (
                  pnl.expenses.map((r) => (
                    <div key={r.account_id} className="px-5 py-2.5 flex justify-between gap-2">
                      <div>
                        <span className="font-mono text-xs text-ink-muted mr-2">{r.code}</span>
                        <span className="text-ink">{r.name}</span>
                      </div>
                      <span className="tabular-nums font-medium text-ink">
                        {formatMoney(r.balance, cur)}
                      </span>
                    </div>
                  ))
                )}
                <div className="px-5 py-2.5 flex justify-between font-semibold bg-surface-subtle/60">
                  <span>{t('Total Expense')}</span>
                  <span className="tabular-nums">{formatMoney(pnl.total_expense, cur)}</span>
                </div>

                <div className="px-5 py-3 flex justify-between font-semibold text-base bg-primary-soft/40">
                  <span className="text-ink">{t('Net Income')}</span>
                  <span className="tabular-nums text-primary">
                    {formatMoney(pnl.net_income, cur)}
                  </span>
                </div>
              </div>
            )}
          </Card>

          <Card>
            <CardHeader
              title={t('Balance Sheet')}
              subtitle={`${t('As of')} ${dateTo}`}
              action={
                bs && (
                  <Badge tone={bs.is_balanced ? 'success' : 'danger'}>
                    {bs.is_balanced ? t('Balanced') : t('Out of balance')}
                  </Badge>
                )
              }
            />
            {bs && (
              <div className="divide-y divide-border text-sm">
                <div className="px-5 py-2 bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  {t('Assets')}
                </div>
                {bs.assets.length === 0 ? (
                  <div className="px-5 py-3 text-xs text-ink-muted">{t('No records found')}</div>
                ) : (
                  bs.assets.map((r) => (
                    <div key={r.account_id} className="px-5 py-2.5 flex justify-between gap-2">
                      <div>
                        <span className="font-mono text-xs text-ink-muted mr-2">{r.code}</span>
                        <span className="text-ink">{r.name}</span>
                      </div>
                      <span className="tabular-nums font-medium text-ink">
                        {formatMoney(r.balance, cur)}
                      </span>
                    </div>
                  ))
                )}
                <div className="px-5 py-2.5 flex justify-between font-semibold bg-surface-subtle/60">
                  <span>{t('Total Assets')}</span>
                  <span className="tabular-nums">{formatMoney(bs.total_assets, cur)}</span>
                </div>

                <div className="px-5 py-2 bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  {t('Liabilities')}
                </div>
                {bs.liabilities.length === 0 ? (
                  <div className="px-5 py-3 text-xs text-ink-muted">{t('No records found')}</div>
                ) : (
                  bs.liabilities.map((r) => (
                    <div key={r.account_id} className="px-5 py-2.5 flex justify-between gap-2">
                      <div>
                        <span className="font-mono text-xs text-ink-muted mr-2">{r.code}</span>
                        <span className="text-ink">{r.name}</span>
                      </div>
                      <span className="tabular-nums font-medium text-ink">
                        {formatMoney(r.balance, cur)}
                      </span>
                    </div>
                  ))
                )}
                <div className="px-5 py-2.5 flex justify-between font-semibold bg-surface-subtle/60">
                  <span>{t('Total Liabilities')}</span>
                  <span className="tabular-nums">{formatMoney(bs.total_liabilities, cur)}</span>
                </div>

                <div className="px-5 py-2 bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  {t('Equity')}
                </div>
                {bs.equity.map((r) => (
                  <div key={r.account_id} className="px-5 py-2.5 flex justify-between gap-2">
                    <div>
                      <span className="font-mono text-xs text-ink-muted mr-2">{r.code}</span>
                      <span className="text-ink">{r.name}</span>
                    </div>
                    <span className="tabular-nums font-medium text-ink">
                      {formatMoney(r.balance, cur)}
                    </span>
                  </div>
                ))}
                <div className="px-5 py-2.5 flex justify-between gap-2">
                  <span className="text-ink">{t('Current Earnings')}</span>
                  <span className="tabular-nums font-medium text-ink">
                    {formatMoney(bs.current_earnings, cur)}
                  </span>
                </div>
                <div className="px-5 py-3 flex justify-between font-semibold text-base bg-primary-soft/40">
                  <span className="text-ink">{t('Total Liabilities & Equity')}</span>
                  <span className="tabular-nums text-primary">
                    {formatMoney(bs.total_liabilities_and_equity, cur)}
                  </span>
                </div>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
