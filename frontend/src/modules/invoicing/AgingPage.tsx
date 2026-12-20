import { IconFileSpreadsheet } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/client';
import { usePartiesLookup } from '../../api/queries';
import { formatMoney } from '../../components/money';
import { Card, CardHeader, EmptyState, Input, PageHeader, QueryError } from '../../components/ui';
import { useT } from '../../i18n';

export function AgingPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const [asOf, setAsOf] = useState(() => new Date().toISOString().slice(0, 10));

  const agingQ = useQuery({
    queryKey: ['invoicing', 'aging', asOf],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/invoicing/aging', {
        params: { query: { as_of: asOf } },
      });
      if (error) throw error;
      return data;
    },
  });

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));

  const partyNames = new Map((partiesQ.data ?? []).map((p) => [p.id, p.name]));
  const rows = agingQ.data ?? [];

  return (
    <div>
      <PageHeader
        pretitle={t('Invoicing')}
        title={t('Receivables & Aging')}
        actions={
          <div className="flex items-center gap-2">
            <span className="text-xs text-ink-muted">{t('As of')}</span>
            <Input
              type="date"
              className="h-8 w-40 text-xs"
              value={asOf}
              onChange={(e) => setAsOf(e.target.value)}
            />
            <a
              href={`/api/v1/exports/aging.xlsx?as_of=${encodeURIComponent(asOf)}`}
              download
              className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
            >
              <IconFileSpreadsheet size={15} />
              {t('Export Excel')}
            </a>
          </div>
        }
      />

      <Card>
        <CardHeader
          title="Open Customer Balances by Overdue Bucket"
          subtitle="Grouped strictly by currency (never summed across currencies)."
        />
        {agingQ.isError && (
          <QueryError
            error={agingQ.error}
            onRetry={() => void agingQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {rows.length === 0 && !agingQ.isLoading && !agingQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Customer</th>
                  <th className="px-4 py-2.5 text-right">Current</th>
                  <th className="px-4 py-2.5 text-right">1–30 d</th>
                  <th className="px-4 py-2.5 text-right">31–60 d</th>
                  <th className="px-4 py-2.5 text-right">61+ d</th>
                  <th className="px-5 py-2.5 text-right">Total Due</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {rows.map((r) => (
                  <tr key={`${r.party_id}-${r.currency}`} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-medium text-ink">
                      {partyNames.get(r.party_id) ?? r.party_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                      {formatMoney(r.current_due, r.currency)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-warning">
                      {formatMoney(r.days_1_30, r.currency)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-danger">
                      {formatMoney(r.days_31_60, r.currency)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-danger font-medium">
                      {formatMoney(r.days_61_plus, r.currency)}
                    </td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums text-ink">
                      {formatMoney(r.total_due, r.currency)}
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
