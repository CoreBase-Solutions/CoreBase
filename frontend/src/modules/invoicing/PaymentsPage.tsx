import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/client';
import { formatMoney } from '../../components/money';
import { Badge, Card, EmptyState, PageHeader, Pagination } from '../../components/ui';
import { useT } from '../../i18n';

const PAGE_SIZE = 25;

export function PaymentsPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const [method, setMethod] = useState<'all' | 'bank_transfer' | 'cash' | 'card' | 'other'>('all');
  const [offset, setOffset] = useState(0);

  const listQ = useQuery({
    queryKey: ['invoicing', 'payments-ledger', method, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/invoicing/payments', {
        params: {
          query: {
            method: method === 'all' ? undefined : method,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const partiesQ = useQuery({
    queryKey: ['parties', 'lookup'],
    enabled: permissions.includes('core.party.read'),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/parties', {
        params: { query: { limit: 100 } },
      });
      if (error) throw error;
      return data.items;
    },
  });

  const partyNames = new Map((partiesQ.data ?? []).map((p) => [p.id, p.name]));
  const items = listQ.data?.items ?? [];
  const total = listQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader pretitle={t('Invoicing')} title={t('Payments')} />

      <Card>
        <div className="px-5 py-3.5 border-b border-border">
          <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'bank_transfer', 'cash', 'card', 'other'] as const).map((k) => (
              <button
                key={k}
                type="button"
                onClick={() => {
                  setMethod(k);
                  setOffset(0);
                }}
                className={`px-3 h-8 font-medium capitalize cursor-pointer ${
                  method === k
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                {k.replace('_', ' ')}
              </button>
            ))}
          </div>
        </div>

        {items.length === 0 && !listQ.isLoading ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Date</th>
                  <th className="px-4 py-2.5">Invoice #</th>
                  <th className="px-4 py-2.5">Customer</th>
                  <th className="px-4 py-2.5">Method</th>
                  <th className="px-4 py-2.5">Reference</th>
                  <th className="px-5 py-2.5 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((p) => (
                  <tr key={p.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 tabular-nums text-ink-muted">{p.payment_date}</td>
                    <td className="px-4 py-3 font-mono text-xs text-ink">
                      {p.invoice_number ?? p.invoice_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3 text-ink-muted">
                      {partyNames.get(p.party_id) ?? p.party_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge>{p.method.replace('_', ' ')}</Badge>
                    </td>
                    <td className="px-4 py-3 text-ink-muted">{p.reference ?? '—'}</td>
                    <td className="px-5 py-3 text-right font-medium tabular-nums text-success">
                      {formatMoney(p.amount, p.currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <Pagination
          total={total}
          limit={PAGE_SIZE}
          offset={offset}
          onChange={setOffset}
          prevLabel={t('Previous')}
          nextLabel={t('Next')}
        />
      </Card>
    </div>
  );
}
