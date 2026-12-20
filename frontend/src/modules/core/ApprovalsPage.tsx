import { IconCheck, IconX } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { Alert, Badge, Button, Card, EmptyState, PageHeader, Pagination, QueryError } from '../../components/ui';
import { useT } from '../../i18n';

const PAGE_SIZE = 20;

export function ApprovalsPage({
  permissions,
  currentUserId,
}: {
  permissions: string[];
  currentUserId: string;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canDecide = permissions.includes('core.approval.decide');

  const [statusFilter, setStatusFilter] = useState<'pending' | 'all' | 'approved' | 'rejected'>(
    'pending',
  );
  const [offset, setOffset] = useState(0);
  const [actionError, setActionError] = useState('');

  const listQ = useQuery({
    queryKey: ['approvals', statusFilter, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/approvals', {
        params: {
          query: {
            status: statusFilter === 'all' ? undefined : statusFilter,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const decide = useMutation({
    mutationFn: async ({ id, decision }: { id: string; decision: 'approved' | 'rejected' }) => {
      const { data, error } = await api.POST('/api/v1/approvals/{approval_id}/decision', {
        params: { path: { approval_id: id } },
        body: { decision },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      setActionError('');
      qc.invalidateQueries({ queryKey: ['approvals'] });
    },
    onError: (err) => setActionError(extractErrorMessage(err)),
  });

  const items = listQ.data?.items ?? [];
  const total = listQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader pretitle={t('Workspace')} title={t('Approvals')} />

      <Card>
        <div className="px-5 py-3.5 border-b border-border flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
            {(['pending', 'approved', 'rejected', 'all'] as const).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => {
                  setStatusFilter(key);
                  setOffset(0);
                }}
                className={`px-3 h-8 font-medium cursor-pointer ${
                  statusFilter === key
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                {key === 'pending'
                  ? t('Pending')
                  : key === 'approved'
                    ? t('Approved')
                    : key === 'rejected'
                      ? t('Rejected')
                      : t('All')}
              </button>
            ))}
          </div>
        </div>

        {actionError && (
          <div className="p-4">
            <Alert>{actionError}</Alert>
          </div>
        )}

        {listQ.isError && (
          <QueryError
            error={listQ.error}
            onRetry={() => void listQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !listQ.isLoading && !listQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Resource</th>
                  <th className="px-4 py-2.5">Action</th>
                  <th className="px-4 py-2.5">Version</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  {canDecide && <th className="px-4 py-2.5 text-right">{t('Actions')}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((item) => {
                  const tone =
                    item.status === 'approved'
                      ? 'success'
                      : item.status === 'rejected'
                        ? 'danger'
                        : 'warning';
                  const canAct =
                    canDecide && item.status === 'pending' && item.requested_by !== currentUserId;
                  return (
                    <tr key={item.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3">
                        <div className="font-medium text-ink">{item.resource_type}</div>
                        <div className="font-mono text-xs text-ink-muted">{item.resource_id}</div>
                      </td>
                      <td className="px-4 py-3 text-ink">{item.action}</td>
                      <td className="px-4 py-3 text-ink-muted tabular-nums">
                        v{item.resource_version}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={tone}>{item.status}</Badge>
                      </td>
                      {canDecide && (
                        <td className="px-4 py-3 text-right">
                          {canAct ? (
                            <div className="inline-flex gap-1.5">
                              <Button
                                size="sm"
                                variant="primary"
                                disabled={decide.isPending}
                                onClick={() =>
                                  decide.mutate({ id: item.id, decision: 'approved' })
                                }
                              >
                                <IconCheck size={14} />
                                {t('Approve')}
                              </Button>
                              <Button
                                size="sm"
                                variant="danger"
                                disabled={decide.isPending}
                                onClick={() =>
                                  decide.mutate({ id: item.id, decision: 'rejected' })
                                }
                              >
                                <IconX size={14} />
                                {t('Reject')}
                              </Button>
                            </div>
                          ) : (
                            <span className="text-xs text-ink-subtle">—</span>
                          )}
                        </td>
                      )}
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
