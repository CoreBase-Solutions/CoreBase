import { useQuery } from '@tanstack/react-query';
import { api } from '../../api/client';
import { Badge, Card, CardHeader, PageHeader, QueryError } from '../../components/ui';
import { useT } from '../../i18n';

export function LicensePage() {
  const { t } = useT();

  const licQ = useQuery({
    queryKey: ['system', 'license'],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/system/license');
      if (error) throw error;
      return data;
    },
  });

  const lic = licQ.data;

  return (
    <div className="space-y-5">
      <PageHeader pretitle={t('Settings')} title={t('System & License')} />

      {licQ.isError && (
        <Card>
          <QueryError
            error={licQ.error}
            onRetry={() => void licQ.refetch()}
            retryLabel={t('Retry')}
          />
        </Card>
      )}

      {lic && (
        <Card>
          <CardHeader
            title={lic.customer_name}
            subtitle="Private Server License & Deployment Entitlements"
            action={
              <Badge tone={lic.is_valid ? 'success' : 'danger'}>
                {lic.is_valid ? lic.mode : `${lic.mode} (${t('Invalid')})`}
              </Badge>
            }
          />
          <div className="p-5 grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
            <div>
              <div className="text-xs text-ink-muted">Active User Seats</div>
              <div className="text-lg font-semibold text-ink tabular-nums mt-1">
                {lic.active_users} / {lic.max_users}
              </div>
            </div>
            <div>
              <div className="text-xs text-ink-muted">Expiry Date</div>
              <div className="text-lg font-semibold text-ink tabular-nums mt-1">
                {lic.expires_at ?? 'Perpetual / Dev'}
              </div>
            </div>
            <div>
              <div className="text-xs text-ink-muted">Deployment Mode</div>
              <div className="text-lg font-semibold text-ink capitalize mt-1">Private Server</div>
            </div>
          </div>

          <div className="px-5 pb-5">
            <div className="text-xs text-ink-muted mb-2">Licensed Modules</div>
            <div className="flex flex-wrap gap-1.5">
              {lic.licensed_modules.map((m) => (
                <Badge key={m} tone="primary">
                  {m}
                </Badge>
              ))}
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
