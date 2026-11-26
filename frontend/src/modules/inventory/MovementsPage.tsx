import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/client';
import { formatDecimal } from '../../components/money';
import { Badge, Card, EmptyState, PageHeader, Pagination } from '../../components/ui';
import { useT } from '../../i18n';

const PAGE_SIZE = 25;

export function MovementsPage() {
  const { t } = useT();
  const [typeFilter, setTypeFilter] = useState<string>('all');
  const [offset, setOffset] = useState(0);

  const ledgerQ = useQuery({
    queryKey: ['inventory', 'ledger', typeFilter, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/inventory/ledger', {
        params: {
          query: {
            movement_type: typeFilter === 'all' ? undefined : typeFilter,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const items = ledgerQ.data?.items ?? [];
  const total = ledgerQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader pretitle={t('Inventory')} title={t('Movements')} />

      <Card>
        <div className="px-5 py-3.5 border-b border-border">
          <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
            {['all', 'receipt', 'shipment', 'transfer_in', 'transfer_out', 'adjustment', 'reversal'].map(
              (key) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => {
                    setTypeFilter(key);
                    setOffset(0);
                  }}
                  className={`px-3 h-8 font-medium capitalize cursor-pointer ${
                    typeFilter === key
                      ? 'bg-primary-soft text-primary'
                      : 'bg-surface text-ink-muted hover:text-ink'
                  }`}
                >
                  {key.replace('_', ' ')}
                </button>
              ),
            )}
          </div>
        </div>

        {items.length === 0 && !ledgerQ.isLoading ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Date</th>
                  <th className="px-4 py-2.5">{t('Type')}</th>
                  <th className="px-4 py-2.5 text-right">Delta</th>
                  <th className="px-4 py-2.5 text-right">Balance After</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((e) => {
                  const isNeg = e.quantity_delta.startsWith('-');
                  return (
                    <tr key={e.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3 text-xs text-ink-muted tabular-nums">
                        {e.created_at.slice(0, 19).replace('T', ' ')}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={isNeg ? 'warning' : 'success'}>
                          {e.movement_type.replace('_', ' ')}
                        </Badge>
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-medium tabular-nums ${
                          isNeg ? 'text-danger' : 'text-success'
                        }`}
                      >
                        {isNeg ? '' : '+'}
                        {formatDecimal(e.quantity_delta)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink">
                        {formatDecimal(e.balance_after)}
                      </td>
                    </tr>
                  );
                })}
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
