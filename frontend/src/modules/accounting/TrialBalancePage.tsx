import { IconFileSpreadsheet } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/client';
import { formatDecimal, isZeroDecimal, subDecimals } from '../../components/money';
import {
  Badge,
  Card,
  CardHeader,
  EmptyState,
  Input,
  Modal,
  PageHeader,
  QueryError,
} from '../../components/ui';
import { useT } from '../../i18n';

export function TrialBalancePage({ activeCompanyId }: { activeCompanyId: string | null }) {
  const { t } = useT();
  const [asOf, setAsOf] = useState(() => new Date().toISOString().slice(0, 10));
  const [selectedAcct, setSelectedAcct] = useState<{ id: string; code: string; name: string } | null>(
    null,
  );

  const tbQ = useQuery({
    queryKey: ['accounting', 'trial-balance', activeCompanyId, asOf],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/accounting/trial-balance', {
        params: { query: { company_id: activeCompanyId!, as_of: asOf } },
      });
      if (error) throw error;
      return data;
    },
  });

  const activityQ = useQuery({
    queryKey: ['accounting', 'activity', selectedAcct?.id, asOf],
    enabled: Boolean(selectedAcct),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/accounting/accounts/{account_id}/activity', {
        params: {
          path: { account_id: selectedAcct!.id },
          query: { as_of: asOf, limit: 50 },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const tb = tbQ.data;
  const rows = tb?.rows ?? [];
  const netDiff = tb ? subDecimals(tb.total_debit, tb.total_credit) : '0.00';
  const balanced = tb ? isZeroDecimal(netDiff) : true;

  return (
    <div>
      <PageHeader
        pretitle={t('Accounting')}
        title={t('Trial Balance')}
        actions={
          <div className="flex items-center gap-2">
            <span className="text-xs text-ink-muted">{t('As of')}</span>
            <Input
              type="date"
              className="h-8 w-40 text-xs"
              value={asOf}
              onChange={(e) => setAsOf(e.target.value)}
            />
            {activeCompanyId && (
              <a
                href={`/api/v1/exports/trial-balance.xlsx?company_id=${encodeURIComponent(activeCompanyId)}&as_of=${encodeURIComponent(asOf)}`}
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
          title={`Posted Balances through ${asOf}`}
          subtitle="Click any account to inspect posted journal lines."
          action={
            tb && (
              <Badge tone={balanced ? 'success' : 'danger'}>
                {balanced ? 'Balanced' : 'Out of balance'}
              </Badge>
            )
          }
        />

        {tbQ.isError && (
          <QueryError
            error={tbQ.error}
            onRetry={() => void tbQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {rows.length === 0 && !tbQ.isLoading && !tbQ.isError ? (
          <EmptyState
            title={t('No records found')}
            description="Seed or create your Chart of Accounts in Setup first."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Code')}</th>
                  <th className="px-4 py-2.5">Account</th>
                  <th className="px-4 py-2.5">{t('Type')}</th>
                  <th className="px-4 py-2.5 text-right">Debit</th>
                  <th className="px-4 py-2.5 text-right">Credit</th>
                  <th className="px-5 py-2.5 text-right">Net Balance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {rows.map((r) => (
                  <tr
                    key={r.account_id}
                    onClick={() =>
                      setSelectedAcct({ id: r.account_id, code: r.code, name: r.name })
                    }
                    className="hover:bg-primary-soft/40 cursor-pointer"
                  >
                    <td className="px-5 py-2.5 font-mono text-xs text-ink">{r.code}</td>
                    <td className="px-4 py-2.5 font-medium text-ink">{r.name}</td>
                    <td className="px-4 py-2.5 capitalize text-xs text-ink-muted">
                      {r.account_type}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-ink-muted">
                      {formatDecimal(r.total_debit)}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-ink-muted">
                      {formatDecimal(r.total_credit)}
                    </td>
                    <td className="px-5 py-2.5 text-right font-medium tabular-nums text-ink">
                      {formatDecimal(r.net_balance)}
                    </td>
                  </tr>
                ))}
              </tbody>
              {tb && (
                <tfoot>
                  <tr className="border-t-2 border-border bg-surface-subtle font-semibold text-sm">
                    <td colSpan={3} className="px-5 py-3 text-ink">
                      Total
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink">
                      {formatDecimal(tb.total_debit)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink">
                      {formatDecimal(tb.total_credit)}
                    </td>
                    <td className="px-5 py-3 text-right tabular-nums text-ink">
                      {formatDecimal(netDiff)}
                    </td>
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
        )}
      </Card>

      <Modal
        open={selectedAcct !== null}
        onClose={() => setSelectedAcct(null)}
        size="xl"
        title={`${t('Account Activity')} · ${selectedAcct?.code ?? ''} ${selectedAcct?.name ?? ''}`}
      >
        {activityQ.isError ? (
          <QueryError
            error={activityQ.error}
            onRetry={() => void activityQ.refetch()}
            retryLabel={t('Retry')}
          />
        ) : (activityQ.data?.items ?? []).length === 0 && !activityQ.isLoading ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto border border-border rounded-md">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-surface-subtle border-b border-border text-ink-muted">
                  <th className="px-3 py-2">{t('Date')}</th>
                  <th className="px-3 py-2">{t('Entry #')}</th>
                  <th className="px-3 py-2">{t('Description')}</th>
                  <th className="px-3 py-2">{t('Currency')}</th>
                  <th className="px-3 py-2 text-right">{t('FX Rate')}</th>
                  <th className="px-3 py-2 text-right">{t('Debit')}</th>
                  <th className="px-3 py-2 text-right">{t('Credit')}</th>
                  <th className="px-3 py-2 text-right">{t('Base Debit')}</th>
                  <th className="px-3 py-2 text-right">{t('Base Credit')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {(activityQ.data?.items ?? []).map((ln, idx) => (
                  <tr key={`${ln.entry_id}-${idx}`}>
                    <td className="px-3 py-2 tabular-nums text-ink-muted">{ln.entry_date}</td>
                    <td className="px-3 py-2 font-mono text-ink">{ln.entry_number}</td>
                    <td className="px-3 py-2 text-ink">{ln.description || ln.reference || '—'}</td>
                    <td className="px-3 py-2 font-mono text-ink-muted">{ln.currency}</td>
                    <td className="px-3 py-2 text-right tabular-nums text-ink-muted">
                      {formatDecimal(ln.fx_rate)}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums text-ink">
                      {formatDecimal(ln.debit)}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums text-ink">
                      {formatDecimal(ln.credit)}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums text-ink-muted">
                      {formatDecimal(ln.base_debit)}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums text-ink-muted">
                      {formatDecimal(ln.base_credit)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Modal>
    </div>
  );
}
