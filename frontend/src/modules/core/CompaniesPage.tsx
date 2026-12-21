import { IconPencil, IconPlus } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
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
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

type CompanyOut = components['schemas']['CompanyOut'];
type TaxRegime = components['schemas']['CompanyCreate']['tax_regime'];

export function CompaniesPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('core.company.write');

  const [companyModal, setCompanyModal] = useState(false);
  const [editingCompany, setEditingCompany] = useState<CompanyOut | null>(null);
  const [branchCompanyId, setBranchCompanyId] = useState<string | null>(null);
  const [error, setError] = useState('');

  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [currency, setCurrency] = useState('AZN');
  const [countryCode, setCountryCode] = useState('AZ');
  const [taxId, setTaxId] = useState('');
  const [taxRegime, setTaxRegime] = useState<TaxRegime>('simplified');
  const [legalAddress, setLegalAddress] = useState('');
  const [bankName, setBankName] = useState('');
  const [iban, setIban] = useState('');
  const [swift, setSwift] = useState('');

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

  const saveCompany = useMutation({
    mutationFn: async () => {
      if (editingCompany) {
        const { data, error: err } = await api.PATCH('/api/v1/companies/{company_id}', {
          params: { path: { company_id: editingCompany.id } },
          body: {
            version: editingCompany.version,
            name: name.trim(),
            tax_id: taxId.trim() || null,
            tax_regime: taxRegime,
            legal_address: legalAddress.trim() || null,
            bank_name: bankName.trim() || null,
            iban: iban.trim() || null,
            swift: swift.trim() || null,
          },
        });
        if (err) throw err;
        return data;
      }
      const { data, error: err } = await api.POST('/api/v1/companies', {
        body: {
          code: code.trim().toUpperCase(),
          name: name.trim(),
          currency: currency.trim().toUpperCase(),
          country_code: countryCode.trim().toUpperCase(),
          tax_id: taxId.trim() || null,
          tax_regime: taxRegime,
          is_vat_payer: taxRegime === 'vat',
          accounting_method: 'accrual',
          legal_address: legalAddress.trim() || null,
          bank_name: bankName.trim() || null,
          iban: iban.trim() || null,
          swift: swift.trim() || null,
          require_four_eyes: true,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['companies'] });
      setCompanyModal(false);
      setEditingCompany(null);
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

  function openCreateCompany() {
    setEditingCompany(null);
    setError('');
    setCode('');
    setName('');
    setCurrency('AZN');
    setCountryCode('AZ');
    setTaxId('');
    setTaxRegime('simplified');
    setLegalAddress('');
    setBankName('');
    setIban('');
    setSwift('');
    setCompanyModal(true);
  }

  function openEditCompany(company: CompanyOut) {
    setEditingCompany(company);
    setError('');
    setCode(company.code);
    setName(company.name);
    setCurrency(company.currency);
    setCountryCode(company.country_code);
    setTaxId(company.tax_id ?? '');
    setTaxRegime(
      company.tax_regime === 'vat' || company.tax_regime === 'profit'
        ? company.tax_regime
        : 'simplified',
    );
    setLegalAddress(company.legal_address ?? '');
    setBankName(company.bank_name ?? '');
    setIban(company.iban ?? '');
    setSwift(company.swift ?? '');
    setCompanyModal(true);
  }

  function submitCompany(e: FormEvent) {
    e.preventDefault();
    setError('');
    saveCompany.mutate();
  }

  function submitBranch(e: FormEvent) {
    e.preventDefault();
    setError('');
    createBranch.mutate();
  }

  const companies = companiesQ.data ?? [];
  const branches = branchesQ.data ?? [];

  function regimeLabel(regime: string): string {
    if (regime === 'vat') return 'ƏDV (18%)';
    if (regime === 'profit') return 'Mənfəət (Profit)';
    return 'Sadələşdirilmiş (2%)';
  }

  return (
    <div>
      <PageHeader
        pretitle={t('Workspace')}
        title={t('Companies & Branches')}
        actions={
          canWrite && (
            <Button variant="primary" onClick={openCreateCompany}>
              <IconPlus size={16} />
              {t('New Company')}
            </Button>
          )
        }
      />

      {companiesQ.isError && (
        <Card className="mb-4">
          <QueryError
            error={companiesQ.error}
            onRetry={() => void companiesQ.refetch()}
            retryLabel={t('Retry')}
          />
        </Card>
      )}

      {branchesQ.isError && (
        <Card className="mb-4">
          <QueryError
            error={branchesQ.error}
            onRetry={() => void branchesQ.refetch()}
            retryLabel={t('Retry')}
          />
        </Card>
      )}

      {companies.length === 0 && !companiesQ.isLoading && !companiesQ.isError ? (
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
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="primary">{regimeLabel(company.tax_regime)}</Badge>
                      <Badge tone={company.is_active ? 'success' : 'neutral'}>
                        {company.is_active ? t('Active') : t('Inactive')}
                      </Badge>
                      {canWrite && (
                        <>
                          <Button size="sm" variant="ghost" onClick={() => openEditCompany(company)}>
                            <IconPencil size={14} />
                            {t('Edit')}
                          </Button>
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
                        </>
                      )}
                    </div>
                  }
                />

                {(company.legal_address || company.bank_name || company.iban) && (
                  <div className="px-5 py-2.5 bg-surface-subtle/50 border-b border-border text-xs text-ink-muted flex flex-wrap gap-x-5 gap-y-1">
                    {company.legal_address && (
                      <span>
                        <strong className="text-ink">{t('Legal Address')}:</strong>{' '}
                        {company.legal_address}
                      </span>
                    )}
                    {company.bank_name && (
                      <span>
                        <strong className="text-ink">{t('Bank')}:</strong> {company.bank_name}
                      </span>
                    )}
                    {company.iban && (
                      <span className="font-mono">
                        <strong className="text-ink font-sans">IBAN:</strong> {company.iban}
                      </span>
                    )}
                    {company.swift && (
                      <span className="font-mono">
                        <strong className="text-ink font-sans">SWIFT:</strong> {company.swift}
                      </span>
                    )}
                  </div>
                )}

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

      <Modal
        open={companyModal}
        onClose={() => setCompanyModal(false)}
        title={editingCompany ? t('Edit Company') : t('New Company')}
      >
        <form onSubmit={submitCompany} className="space-y-3.5">
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-2 gap-3">
            {!editingCompany && (
              <Field label={t('Code')} required>
                <Input
                  required
                  placeholder="AZ01"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                />
              </Field>
            )}
            <Field label={t('Tax ID')}>
              <Input
                placeholder="1401234561"
                value={taxId}
                onChange={(e) => setTaxId(e.target.value)}
              />
            </Field>
            <Field label={t('Tax Regime')}>
              <Select
                value={taxRegime}
                onChange={(e) => setTaxRegime(e.target.value as TaxRegime)}
              >
                <option value="simplified">Sadələşdirilmiş (2%)</option>
                <option value="vat">ƏDV (18% VAT)</option>
                <option value="profit">Mənfəət (Profit Tax)</option>
              </Select>
            </Field>
          </div>
          <Field label={t('Name')} required>
            <Input required value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          {!editingCompany && (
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
          )}
          <Field label={t('Legal Address')}>
            <Input
              placeholder="Bakı şəhəri, Nizami küç. 45"
              value={legalAddress}
              onChange={(e) => setLegalAddress(e.target.value)}
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Bank')}>
              <Input
                placeholder="Kapital Bank ASC"
                value={bankName}
                onChange={(e) => setBankName(e.target.value)}
              />
            </Field>
            <Field label="SWIFT / BIC">
              <Input
                placeholder="AIIBAZ2X"
                value={swift}
                onChange={(e) => setSwift(e.target.value)}
              />
            </Field>
          </div>
          <Field label="IBAN">
            <Input
              className="font-mono"
              placeholder="AZ21AIIB3801001944..."
              value={iban}
              onChange={(e) => setIban(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setCompanyModal(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={saveCompany.isPending}>
              {editingCompany ? t('Save') : t('Create')}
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
