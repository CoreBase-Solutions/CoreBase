import { IconSearch } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/client';
import {
  Badge,
  Card,
  EmptyState,
  Input,
  PageHeader,
  Pagination,
  QueryError,
  Select,
} from '../../components/ui';
import { useDebouncedValue } from '../../components/useDebouncedValue';
import { useT } from '../../i18n';

const PAGE_SIZE = 25;

export function AuditLogPage() {
  const { t, formatDateTime } = useT();
  const [actionFilter, setActionFilter] = useState('');
  const debouncedAction = useDebouncedValue(actionFilter, 300);
  const [resourceFilter, setResourceFilter] = useState('');
  const [offset, setOffset] = useState(0);

  const logsQ = useQuery({
    queryKey: ['audit-logs', debouncedAction, resourceFilter, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/audit-logs', {
        params: {
          query: {
            action: debouncedAction.trim() || undefined,
            resource_type: resourceFilter || undefined,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const items = logsQ.data?.items ?? [];
  const total = logsQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader pretitle={t('Settings')} title={t('Audit Log')} />

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-border">
          <div className="w-full sm:w-52">
            <Select
              className="h-8 text-xs"
              value={resourceFilter}
              onChange={(e) => {
                setResourceFilter(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">{t('All resources')}</option>
              <option value="session">session</option>
              <option value="user">user</option>
              <option value="company">company</option>
              <option value="party">party</option>
              <option value="invoice">invoice</option>
              <option value="journal_entry">journal_entry</option>
              <option value="stock_document">stock_document</option>
              <option value="purchase_order">purchase_order</option>
              <option value="approval">approval</option>
            </Select>
          </div>

          <div className="relative w-full sm:w-72">
            <IconSearch
              size={15}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-subtle"
            />
            <Input
              className="pl-8 h-8 text-xs"
              placeholder={`${t('Search')} action…`}
              value={actionFilter}
              onChange={(e) => {
                setActionFilter(e.target.value);
                setOffset(0);
              }}
            />
          </div>
        </div>

        {logsQ.isError && (
          <QueryError
            error={logsQ.error}
            onRetry={() => void logsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !logsQ.isLoading && !logsQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Timestamp')}</th>
                  <th className="px-4 py-2.5">{t('Action')}</th>
                  <th className="px-4 py-2.5">{t('Resource')}</th>
                  <th className="px-4 py-2.5">{t('Details')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-xs">
                {items.map((row) => (
                  <tr key={row.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-2.5 tabular-nums text-ink-muted whitespace-nowrap">
                      {formatDateTime(row.created_at)}
                    </td>
                    <td className="px-4 py-2.5">
                      <Badge tone="primary">{row.action}</Badge>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-ink whitespace-nowrap">
                      {row.resource_type} · {row.resource_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-ink-muted max-w-md truncate">
                      {Object.keys(row.payload ?? {}).length > 0
                        ? JSON.stringify(row.payload)
                        : '—'}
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
