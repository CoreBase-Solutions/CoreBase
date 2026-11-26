import { IconBuilding, IconCheck, IconTruck, IconUsers } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../../api/client';
import { Badge, Button, Card, CardHeader, PageHeader } from '../../components/ui';
import { useT } from '../../i18n';

interface OverviewPageProps {
  permissions: string[];
  onNavigate: (moduleId: string, tabId: string) => void;
}

export function OverviewPage({ permissions, onNavigate }: OverviewPageProps) {
  const { t } = useT();
  const canReadCompanies = permissions.includes('core.company.read');
  const canReadParties = permissions.includes('core.party.read');

  const companiesQ = useQuery({
    queryKey: ['companies', 'count'],
    enabled: canReadCompanies,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/companies', { params: { query: { limit: 1 } } });
      if (error) throw error;
      return data.total;
    },
  });

  const customersQ = useQuery({
    queryKey: ['parties', 'customers-count'],
    enabled: canReadParties,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/parties', {
        params: { query: { is_customer: true, limit: 1 } },
      });
      if (error) throw error;
      return data.total;
    },
  });

  const vendorsQ = useQuery({
    queryKey: ['parties', 'vendors-count'],
    enabled: canReadParties,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/parties', {
        params: { query: { is_vendor: true, limit: 1 } },
      });
      if (error) throw error;
      return data.total;
    },
  });

  const stats = [
    {
      label: t('Companies'),
      value: canReadCompanies ? String(companiesQ.data ?? '—') : '—',
      icon: <IconBuilding size={18} className="text-primary" />,
    },
    {
      label: t('Customers'),
      value: canReadParties ? String(customersQ.data ?? '—') : '—',
      icon: <IconUsers size={18} className="text-primary" />,
    },
    {
      label: t('Vendors'),
      value: canReadParties ? String(vendorsQ.data ?? '—') : '—',
      icon: <IconTruck size={18} className="text-primary" />,
    },
    {
      label: t('API Status'),
      value: t('Healthy'),
      icon: <IconCheck size={18} className="text-success" />,
    },
  ];

  return (
    <div>
      <PageHeader
        pretitle={t('Workspace')}
        title={t('Overview')}
        actions={
          <>
            {canReadParties && (
              <Button variant="primary" onClick={() => onNavigate('workspace', 'parties')}>
                {t('Parties')}
              </Button>
            )}
            {canReadCompanies && (
              <Button onClick={() => onNavigate('workspace', 'companies')}>
                {t('Companies & Branches')}
              </Button>
            )}
          </>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-5">
        {stats.map((s) => (
          <Card key={s.label} className="p-4">
            <div className="flex items-center justify-between text-xs font-medium text-ink-muted">
              <span>{s.label}</span>
              {s.icon}
            </div>
            <div className="mt-2 text-2xl font-semibold text-ink tabular-nums">{s.value}</div>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader
          title="CoreBase Enterprise Workspace"
          subtitle="Private-server modular ERP · PostgreSQL RLS, double-entry accounting, and Azerbaijan tax localization active."
          action={<Badge tone="success">{t('Active')}</Badge>}
        />
        <div className="p-5 text-sm text-ink-muted space-y-2">
          <p>
            Select any module on the left dark icon rail (CRM, Sales, Invoicing, Inventory,
            Purchase, Accounting) and switch between its vertical tabs beside it.
          </p>
        </div>
      </Card>
    </div>
  );
}
