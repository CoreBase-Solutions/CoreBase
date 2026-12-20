import { IconHistory, IconPaperclip } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../api/client';
import { useT } from '../i18n';
import { AttachmentsPanel } from './AttachmentsPanel';
import { Badge, QueryError } from './ui';

/**
 * Odoo-inspired unified Document Chatter combining Attachments + immutable Audit Timeline.
 */
export function DocumentChatter({
  resourceType,
  resourceId,
  permissions,
  canWrite,
}: {
  resourceType: string;
  resourceId: string;
  permissions: string[];
  canWrite: boolean;
}) {
  const { t, formatDateTime } = useT();
  const canAudit = permissions.includes('core.audit.read');
  const [tab, setTab] = useState<'history' | 'attachments'>('history');

  const historyQ = useQuery({
    queryKey: ['audit-logs', 'doc', resourceType, resourceId],
    enabled: canAudit,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/audit-logs', {
        params: {
          query: {
            resource_type: resourceType,
            resource_id: resourceId,
            limit: 25,
          },
        },
      });
      if (error) throw error;
      return data.items;
    },
  });

  const events = historyQ.data ?? [];

  return (
    <div className="border-t border-border pt-3 space-y-3 no-print">
      <div className="flex items-center justify-between gap-2">
        <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
          {canAudit && (
            <button
              type="button"
              onClick={() => setTab('history')}
              className={`inline-flex items-center gap-1.5 px-3 h-7 font-medium cursor-pointer ${
                tab === 'history'
                  ? 'bg-primary-soft text-primary'
                  : 'bg-surface text-ink-muted hover:text-ink'
              }`}
            >
              <IconHistory size={13} />
              {t('History')} ({events.length})
            </button>
          )}
          <button
            type="button"
            onClick={() => setTab('attachments')}
            className={`inline-flex items-center gap-1.5 px-3 h-7 font-medium cursor-pointer ${
              tab === 'attachments' || !canAudit
                ? 'bg-primary-soft text-primary'
                : 'bg-surface text-ink-muted hover:text-ink'
            }`}
          >
            <IconPaperclip size={13} />
            {t('Attachments')}
          </button>
        </div>
      </div>

      {tab === 'history' && canAudit ? (
        historyQ.isError ? (
          <QueryError
            error={historyQ.error}
            onRetry={() => void historyQ.refetch()}
            retryLabel={t('Retry')}
          />
        ) : events.length === 0 && !historyQ.isLoading ? (
          <div className="text-xs text-ink-muted">{t('No records found')}</div>
        ) : (
          <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
            {events.map((ev) => {
              const summary = Object.entries(ev.payload ?? {})
                .slice(0, 4)
                .map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
                .join(' · ');
              return (
                <div
                  key={ev.id}
                  className="flex items-start justify-between gap-3 rounded-md border border-border bg-surface-subtle/40 px-3 py-2 text-xs"
                >
                  <div className="min-w-0">
                    <Badge tone="primary">{ev.action}</Badge>
                    {summary && (
                      <div className="mt-1 font-mono text-[11px] text-ink-muted truncate">
                        {summary}
                      </div>
                    )}
                  </div>
                  <span className="text-[11px] text-ink-subtle tabular-nums shrink-0">
                    {formatDateTime(ev.created_at)}
                  </span>
                </div>
              );
            })}
          </div>
        )
      ) : (
        <AttachmentsPanel
          resourceType={resourceType}
          resourceId={resourceId}
          canWrite={canWrite}
        />
      )}
    </div>
  );
}
