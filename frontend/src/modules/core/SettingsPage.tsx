import type { components } from '../../api/schema';
import { Badge, Card, CardHeader, PageHeader } from '../../components/ui';
import { useT } from '../../i18n';

type MeResponse = components['schemas']['MeResponse'];

export function SettingsPage({ me }: { me: MeResponse }) {
  const { locale, setLocale, t } = useT();

  return (
    <div className="space-y-5">
      <PageHeader pretitle={t('Settings')} title={t('Account')} />

      <Card>
        <CardHeader title={me.display_name} subtitle={me.email} />
        <div className="p-5 grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
          <div>
            <div className="text-xs text-ink-muted">User ID</div>
            <div className="font-mono text-xs text-ink mt-1">{me.user_id}</div>
          </div>
          <div>
            <div className="text-xs text-ink-muted">Tenant ID</div>
            <div className="font-mono text-xs text-ink mt-1">{me.tenant_id}</div>
          </div>
          <div>
            <div className="text-xs text-ink-muted mb-1.5">{t('Language')}</div>
            <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
              <button
                type="button"
                onClick={() => setLocale('en')}
                className={`px-3 py-1.5 font-medium cursor-pointer ${
                  locale === 'en' ? 'bg-primary text-white' : 'bg-surface text-ink-muted'
                }`}
              >
                English
              </button>
              <button
                type="button"
                onClick={() => setLocale('az')}
                className={`px-3 py-1.5 font-medium cursor-pointer ${
                  locale === 'az' ? 'bg-primary text-white' : 'bg-surface text-ink-muted'
                }`}
              >
                Azərbaycan
              </button>
            </div>
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader
          title={t('Permissions')}
          subtitle={`${me.permissions.length} granted`}
        />
        <div className="p-5 flex flex-wrap gap-1.5">
          {me.permissions.map((perm) => (
            <Badge key={perm} tone="primary">
              {perm}
            </Badge>
          ))}
        </div>
      </Card>
    </div>
  );
}
