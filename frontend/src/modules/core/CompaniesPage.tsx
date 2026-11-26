import { IconPlus } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
} from '../../components/ui';
import { useT } from '../../i18n';

export function CompaniesPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('core.company.write');

  const [companyModal, setCompanyModal] = useState(false);
  const [branchCompanyId, setBranchCompanyId] = useState<string | null>(null);
  const [error, setError] = useState('');

  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [currency, setCurrency] = useState('AZN');
  const [countryCode, setCountryCode] = useState('AZ');
  const [taxId, setTaxId] = useState('');

  const [branchCode, setBranchCode] = useState('');
  const [branchName, setBranchName] = useState('');

  const companiesQ = useQuery({
    queryKey: ['companies'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/companies', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const branchesQ = useQuery({
    queryKey: ['branches'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/branches', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const createCompany = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/companies', {
        body: {
          code: code.trim().toUpperCase(),
          name: name.trim(),
          currency: currency.trim().toUpperCase(),
          country_code: countryCode.trim().toUpperCase(),
          tax_id: taxId.trim() || null,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['companies'] });
      setCompanyModal(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const createBranch = useMutation({
    mutationFn: async () => {
      if (!branchCompanyId) throw new Error('Select a company.');
      const { data, error: err } = await api.POST('/api/v1/branches', {
        body: {
          company_id: branchCompanyId,
          code: branchCode.trim().toUpperCase(),
          name: branchName.trim(),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['branches'] });
      setBranchCompanyId(null);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  function submitCompany(e: FormEvent) {
    e.preventDefault();
    setError('');
    createCompany.mutate();
  }

  function submitBranch(e: FormEvent) {
    e.preventDefault();
    setError('');
    createBranch.mutate();
  }

  const companies = companiesQ.data ?? [];
  const branches = branchesQ.data ?? [];

  return (
    <div>
      <PageHeader
        pretitle={t('Workspace')}
        title={t('Companies & Branches')}
        actions={
          canWrite && (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setCode('');
                setName('');
                setCurrency('AZN');
                setCountryCode('AZ');
                setTaxId('');
                setCompanyModal(true);
              }}
            >
              <IconPlus size={16} />
              {t('New Company')}
            </Button>
          )
        }
      />

      {companies.length === 0 && !companiesQ.isLoading ? (
        <Card>
          <EmptyState title={t('No records found')} />
        </Card>
      ) : (
        <div className="space-y-4">
          {companies.map((company) => {
            const companyBranches = branches.filter((b) => b.company_id === company.id);
            return (
              <Card key={company.id}>
                <CardHeader
                  title={`${company.code} · ${company.name}`}
                  subtitle={`${company.country_code} · ${company.currency}${company.tax_id ? ` · ${t('Tax ID')}: ${company.tax_id}` : ''}`}
                  action={
                    <div className="flex items-center gap-2">
                      <Badge tone={company.is_active ? 'success' : 'neutral'}>
                        {company.is_active ? t('Active') : t('Inactive')}
                      </Badge>
                      {canWrite && (
                        <Button
                          size="sm"
                          onClick={() => {
                            setError('');
                            setBranchCode('');
                            setBranchName('');
                            setBranchCompanyId(company.id);
                          }}
                        >
                          <IconPlus size={14} />
                          {t('New Branch')}
                        </Button>
                      )}
                    </div>
                  }
                />

                {companyBranches.length === 0 ? (
                  <div className="px-5 py-4 text-xs text-ink-muted">{t('No records found')}</div>
                ) : (
                  <div className="divide-y divide-border">
                    {companyBranches.map((b) => (
                      <div
                        key={b.id}
                        className="px-5 py-2.5 flex items-center justify-between text-sm"
                      >
                        <div>
                          <span className="font-medium text-ink">{b.name}</span>
                          <span className="text-xs text-ink-muted ml-2 tabular-nums">{b.code}</span>
                        </div>
                        <Badge tone={b.is_active ? 'success' : 'neutral'}>
                          {b.is_active ? t('Active') : t('Inactive')}
                        </Badge>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}

      <Modal open={companyModal} onClose={() => setCompanyModal(false)} title={t('New Company')}>
        <form onSubmit={submitCompany} className="space-y-3.5">
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Code')} required>
              <Input required placeholder="AZ01" value={code} onChange={(e) => setCode(e.target.value)} />
            </Field>
            <Field label={t('Tax ID')}>
              <Input value={taxId} onChange={(e) => setTaxId(e.target.value)} />
            </Field>
          </div>
          <Field label={t('Name')} required>
            <Input required value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Currency')} required>
              <Input
                required
                maxLength={3}
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
              />
            </Field>
            <Field label={t('Country')} required>
              <Input
                required
                maxLength={2}
                value={countryCode}
                onChange={(e) => setCountryCode(e.target.value)}
              />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setCompanyModal(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createCompany.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={branchCompanyId !== null}
        onClose={() => setBranchCompanyId(null)}
        title={t('New Branch')}
      >
        <form onSubmit={submitBranch} className="space-y-3.5">
          {error && <Alert>{error}</Alert>}
          <Field label={t('Code')} required>
            <Input
              required
              placeholder="BAK-1"
              value={branchCode}
              onChange={(e) => setBranchCode(e.target.value)}
            />
          </Field>
          <Field label={t('Name')} required>
            <Input required value={branchName} onChange={(e) => setBranchName(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setBranchCompanyId(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createBranch.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
