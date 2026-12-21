import { IconCalendarCheck, IconLock, IconPlus, IconSparkles, IconWand } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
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

const DEFAULT_ACCOUNT_SLOTS = [
  { key: 'ar_account_id', label: 'AR' },
  { key: 'ap_account_id', label: 'AP' },
  { key: 'output_vat_account_id', label: 'Output VAT' },
  { key: 'input_vat_account_id', label: 'Input VAT' },
  { key: 'cash_account_id', label: 'Cash' },
  { key: 'bank_account_id', label: 'Bank' },
  { key: 'inventory_account_id', label: 'Inventory' },
  { key: 'cogs_account_id', label: 'COGS' },
  { key: 'revenue_account_id', label: 'Revenue' },
  { key: 'expense_account_id', label: 'Expense' },
  { key: 'fx_gain_account_id', label: 'FX Gain' },
  { key: 'fx_loss_account_id', label: 'FX Loss' },
  { key: 'retained_earnings_account_id', label: 'Retained Earnings' },
] as const;

export function AccountingSetupPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('accounting.setup.write');
  const canCloseYear = permissions.includes('accounting.entry.post');

  const [periodModal, setPeriodModal] = useState(false);
  const [journalModal, setJournalModal] = useState(false);
  const [closeYearModal, setCloseYearModal] = useState(false);
  const [confirmCloseYearOpen, setConfirmCloseYearOpen] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const confirmClosePeriod = useConfirm<{
    id: string;
    code: string;
    start_date: string;
    end_date: string;
  }>();

  const [pCode, setPCode] = useState('2026-11');
  const [pStart, setPStart] = useState('2026-11-01');
  const [pEnd, setPEnd] = useState('2026-11-30');

  const [jCode, setJCode] = useState('GEN');
  const [jName, setJName] = useState('General Journal');
  const [jType, setJType] = useState<'general' | 'sales' | 'purchase' | 'bank' | 'cash'>('general');

  const [ccCode, setCcCode] = useState('');
  const [ccName, setCcName] = useState('');

  const currentYear = new Date().getFullYear();
  const [closeJournalId, setCloseJournalId] = useState('');
  const [closeDateFrom, setCloseDateFrom] = useState(`${currentYear}-01-01`);
  const [closeDateTo, setCloseDateTo] = useState(`${currentYear}-12-31`);
  const [closeMemo, setCloseMemo] = useState('');

  const accountsQ = useQuery({
    queryKey: ['accounting', 'accounts', activeCompanyId],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/accounting/accounts', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const journalsQ = useQuery({
    queryKey: ['accounting', 'journals', activeCompanyId],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/accounting/journals', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const periodsQ = useQuery({
    queryKey: ['accounting', 'periods', activeCompanyId],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/accounting/periods', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const defaultsQ = useQuery({
    queryKey: ['accounting', 'defaults', activeCompanyId],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/accounting/defaults', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const costCentersQ = useQuery({
    queryKey: ['accounting', 'cost-centers', activeCompanyId],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/accounting/cost-centers', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const seedCoa = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company.');
      const { data, error: err } = await api.POST(
        '/api/v1/accounting/companies/{company_id}/seed-coa',
        { params: { path: { company_id: activeCompanyId } } },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      void qc.invalidateQueries({ queryKey: ['accounting', 'accounts'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const autoConfigureDefaults = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company.');
      const existing = defaultsQ.data;
      const { data, error: err } = await api.POST('/api/v1/accounting/defaults/auto-configure', {
        params: {
          query: {
            company_id: activeCompanyId,
            auto_post_enabled: existing ? existing.auto_post_enabled : true,
            auto_post_mode: existing?.auto_post_mode === 'posted' ? 'posted' : 'draft',
          },
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      setNotice(t('Auto-GL defaults configured from AZ CoA.'));
      void qc.invalidateQueries({ queryKey: ['accounting', 'defaults'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const updateDefaults = useMutation({
    mutationFn: async (patch: {
      auto_post_enabled: boolean;
      auto_post_mode: 'draft' | 'posted';
    }) => {
      if (!activeCompanyId) throw new Error('Select a company.');
      const cur = defaultsQ.data;
      const { data, error: err } = await api.PUT('/api/v1/accounting/defaults', {
        body: {
          company_id: activeCompanyId,
          auto_post_enabled: patch.auto_post_enabled,
          auto_post_mode: patch.auto_post_mode,
          default_journal_id: cur?.default_journal_id ?? null,
          ar_account_id: cur?.ar_account_id ?? null,
          ap_account_id: cur?.ap_account_id ?? null,
          output_vat_account_id: cur?.output_vat_account_id ?? null,
          input_vat_account_id: cur?.input_vat_account_id ?? null,
          vat_deposit_account_id: cur?.vat_deposit_account_id ?? null,
          cash_account_id: cur?.cash_account_id ?? null,
          bank_account_id: cur?.bank_account_id ?? null,
          inventory_account_id: cur?.inventory_account_id ?? null,
          cogs_account_id: cur?.cogs_account_id ?? null,
          revenue_account_id: cur?.revenue_account_id ?? null,
          expense_account_id: cur?.expense_account_id ?? null,
          fx_gain_account_id: cur?.fx_gain_account_id ?? null,
          fx_loss_account_id: cur?.fx_loss_account_id ?? null,
          income_summary_account_id: cur?.income_summary_account_id ?? null,
          retained_earnings_account_id: cur?.retained_earnings_account_id ?? null,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      void qc.invalidateQueries({ queryKey: ['accounting', 'defaults'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const createCostCenter = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company.');
      const { data, error: err } = await api.POST('/api/v1/accounting/cost-centers', {
        body: {
          company_id: activeCompanyId,
          code: ccCode.trim(),
          name: ccName.trim(),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      setCcCode('');
      setCcName('');
      void qc.invalidateQueries({ queryKey: ['accounting', 'cost-centers'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const closeFiscalYear = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company.');
      const { data, error: err } = await api.POST('/api/v1/accounting/close-fiscal-year', {
        body: {
          company_id: activeCompanyId,
          journal_id: closeJournalId,
          date_from: closeDateFrom,
          date_to: closeDateTo,
          memo: closeMemo.trim() || null,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: (entry) => {
      setError('');
      setConfirmCloseYearOpen(false);
      setCloseYearModal(false);
      setNotice(
        `${t('Fiscal year closed successfully.')} ${entry.entry_number ? `(${entry.entry_number})` : ''}`.trim(),
      );
      void qc.invalidateQueries({ queryKey: ['accounting'] });
    },
    onError: (err) => {
      setConfirmCloseYearOpen(false);
      setError(extractErrorMessage(err));
    },
  });

  const createPeriod = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company.');
      const { data, error: err } = await api.POST('/api/v1/accounting/periods', {
        body: { company_id: activeCompanyId, code: pCode, start_date: pStart, end_date: pEnd },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['accounting', 'periods'] });
      setPeriodModal(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const closePeriod = useMutation({
    mutationFn: async (periodId: string) => {
      const { error: err } = await api.POST('/api/v1/accounting/periods/{period_id}/close', {
        params: { path: { period_id: periodId } },
      });
      if (err) throw err;
    },
    onSuccess: () => {
      setError('');
      void qc.invalidateQueries({ queryKey: ['accounting', 'periods'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmClosePeriod.close(),
  });

  const createJournal = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company.');
      const { data, error: err } = await api.POST('/api/v1/accounting/journals', {
        body: { company_id: activeCompanyId, code: jCode, name: jName, journal_type: jType },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['accounting', 'journals'] });
      setJournalModal(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const accounts = accountsQ.data ?? [];
  const journals = journalsQ.data ?? [];
  const periods = periodsQ.data ?? [];
  const costCenters = costCentersQ.data ?? [];
  const defaults = defaultsQ.data ?? null;

  const accountById = new Map(accounts.map((a) => [a.id, a]));
  const journalById = new Map(journals.map((j) => [j.id, j]));
  const autoPostEnabled = defaults?.auto_post_enabled ?? false;
  const autoPostMode: 'draft' | 'posted' =
    defaults?.auto_post_mode === 'posted' ? 'posted' : 'draft';

  function openCloseYearModal() {
    setError('');
    setNotice('');
    setCloseJournalId(defaults?.default_journal_id ?? journals[0]?.id ?? '');
    setCloseMemo('');
    setCloseYearModal(true);
  }

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('Accounting')}
        title={t('Accounting Setup')}
        actions={
          <>
            {canWrite && (
              <>
                <Button onClick={() => setPeriodModal(true)}>
                  <IconPlus size={15} />
                  {t('New Period')}
                </Button>
                <Button onClick={() => setJournalModal(true)}>
                  <IconPlus size={15} />
                  {t('New Journal')}
                </Button>
              </>
            )}
            {canCloseYear && (
              <Button
                disabled={!activeCompanyId || journals.length === 0}
                onClick={openCloseYearModal}
              >
                <IconCalendarCheck size={15} />
                {t('Close Fiscal Year')}
              </Button>
            )}
            {canWrite && (
              <Button
                variant="primary"
                disabled={!activeCompanyId || seedCoa.isPending}
                onClick={() => seedCoa.mutate()}
              >
                <IconSparkles size={15} />
                {t('Seed Country CoA')}
              </Button>
            )}
          </>
        }
      />

      {notice && !periodModal && !journalModal && !closeYearModal && (
        <Alert tone="success">{notice}</Alert>
      )}
      {error && !periodModal && !journalModal && !closeYearModal && <Alert>{error}</Alert>}

      <Card>
        <CardHeader
          title={t('Auto-GL & Defaults')}
          subtitle={t('Automatic journal entry posting for invoices, bills, payments, and stock moves.')}
          action={
            <div className="flex items-center gap-2">
              <Badge tone={defaults ? (autoPostEnabled ? 'success' : 'neutral') : 'warning'}>
                {defaults ? (autoPostEnabled ? t('Enabled') : t('Disabled')) : t('Not configured')}
              </Badge>
              {canWrite && (
                <Button
                  size="sm"
                  variant="primary"
                  disabled={!activeCompanyId || autoConfigureDefaults.isPending}
                  onClick={() => {
                    setNotice('');
                    autoConfigureDefaults.mutate();
                  }}
                >
                  <IconWand size={14} />
                  {t('Auto-Configure from AZ CoA')}
                </Button>
              )}
            </div>
          }
        />
        {defaultsQ.isError ? (
          <QueryError
            error={defaultsQ.error}
            onRetry={() => void defaultsQ.refetch()}
            retryLabel={t('Retry')}
          />
        ) : (
          <div className="px-5 py-4 space-y-4">
            <div className="flex flex-wrap items-center gap-6">
              <label className="inline-flex items-center gap-2.5 text-sm text-ink cursor-pointer">
                <input
                  type="checkbox"
                  className="h-4 w-4 rounded border-border-strong accent-primary"
                  checked={autoPostEnabled}
                  disabled={!canWrite || !activeCompanyId || updateDefaults.isPending}
                  onChange={(e) =>
                    updateDefaults.mutate({
                      auto_post_enabled: e.target.checked,
                      auto_post_mode: autoPostMode,
                    })
                  }
                />
                <span className="font-medium">{t('Auto-Post Enabled')}</span>
              </label>

              <div className="flex items-center gap-2">
                <span className="text-xs font-medium text-ink-muted">{t('Auto-Post Mode')}</span>
                <Select
                  className="h-8 w-36 text-xs"
                  value={autoPostMode}
                  disabled={!canWrite || !activeCompanyId || updateDefaults.isPending}
                  onChange={(e) =>
                    updateDefaults.mutate({
                      auto_post_enabled: autoPostEnabled,
                      auto_post_mode: e.target.value as 'draft' | 'posted',
                    })
                  }
                >
                  <option value="draft">{t('Draft')}</option>
                  <option value="posted">{t('Posted')}</option>
                </Select>
              </div>

              {defaults?.default_journal_id && (
                <div className="text-xs text-ink-muted">
                  {t('Default Journal')}:{' '}
                  <span className="font-mono font-medium text-ink">
                    {journalById.get(defaults.default_journal_id)?.code ??
                      defaults.default_journal_id.slice(0, 8)}
                  </span>
                </div>
              )}
            </div>

            {defaults && (
              <div className="flex flex-wrap gap-2 pt-2 border-t border-border">
                {DEFAULT_ACCOUNT_SLOTS.map((slot) => {
                  const acctId = defaults[slot.key];
                  const acct = acctId ? accountById.get(acctId) : undefined;
                  return (
                    <span
                      key={slot.key}
                      className="inline-flex items-center gap-1.5 rounded border border-border bg-surface-subtle px-2.5 py-1 text-xs"
                    >
                      <span className="text-ink-muted">{t(slot.label)}:</span>
                      <span className="font-mono font-medium text-ink">
                        {acct ? acct.code : '—'}
                      </span>
                    </span>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card>
          <CardHeader title={t('Fiscal Periods')} subtitle={`${periods.length} ${t('configured')}`} />
          {periodsQ.isError && (
            <QueryError
              error={periodsQ.error}
              onRetry={() => void periodsQ.refetch()}
              retryLabel={t('Retry')}
            />
          )}
          {periods.length === 0 && !periodsQ.isLoading && !periodsQ.isError ? (
            <EmptyState title={t('No records found')} />
          ) : (
            <div className="divide-y divide-border">
              {periods.map((p) => (
                <div key={p.id} className="px-5 py-3 flex items-center justify-between text-sm">
                  <div>
                    <span className="font-mono text-xs font-semibold text-ink">{p.code}</span>
                    <span className="ml-2 text-xs text-ink-muted tabular-nums">
                      {p.start_date} → {p.end_date}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={p.status === 'open' ? 'success' : 'neutral'}>{p.status}</Badge>
                    {canWrite && p.status === 'open' && (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={closePeriod.isPending}
                        onClick={() =>
                          confirmClosePeriod.ask({
                            id: p.id,
                            code: p.code,
                            start_date: p.start_date,
                            end_date: p.end_date,
                          })
                        }
                      >
                        <IconLock size={14} />
                        {t('Close Period')}
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card>
          <CardHeader title={t('Journals')} subtitle={`${journals.length} ${t('configured')}`} />
          {journalsQ.isError && (
            <QueryError
              error={journalsQ.error}
              onRetry={() => void journalsQ.refetch()}
              retryLabel={t('Retry')}
            />
          )}
          {journals.length === 0 && !journalsQ.isLoading && !journalsQ.isError ? (
            <EmptyState title={t('No records found')} />
          ) : (
            <div className="divide-y divide-border">
              {journals.map((j) => (
                <div key={j.id} className="px-5 py-3 flex items-center justify-between text-sm">
                  <div>
                    <span className="font-mono text-xs font-semibold text-ink">{j.code}</span>
                    <span className="ml-2 text-ink">{j.name}</span>
                  </div>
                  <Badge>{j.journal_type}</Badge>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card>
        <CardHeader
          title={t('Cost Centers')}
          subtitle={`${costCenters.length} ${t('configured')}`}
        />
        {costCentersQ.isError && (
          <QueryError
            error={costCentersQ.error}
            onRetry={() => void costCentersQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {canWrite && (
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              setError('');
              createCostCenter.mutate();
            }}
            className="grid grid-cols-1 sm:grid-cols-12 gap-2.5 px-5 py-3 border-b border-border bg-surface-subtle/40 items-end"
          >
            <div className="sm:col-span-3">
              <Field label={t('Code')} required>
                <Input
                  required
                  className="h-8 text-xs font-mono"
                  placeholder="CC-OPS"
                  value={ccCode}
                  onChange={(e) => setCcCode(e.target.value)}
                />
              </Field>
            </div>
            <div className="sm:col-span-6">
              <Field label={t('Name')} required>
                <Input
                  required
                  className="h-8 text-xs"
                  placeholder={t('Cost center name')}
                  value={ccName}
                  onChange={(e) => setCcName(e.target.value)}
                />
              </Field>
            </div>
            <div className="sm:col-span-3">
              <Button
                type="submit"
                size="sm"
                variant="primary"
                className="w-full"
                disabled={!activeCompanyId || createCostCenter.isPending}
              >
                <IconPlus size={14} />
                {t('Add Cost Center')}
              </Button>
            </div>
          </form>
        )}
        {costCenters.length === 0 && !costCentersQ.isLoading && !costCentersQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="divide-y divide-border">
            {costCenters.map((cc) => (
              <div key={cc.id} className="px-5 py-3 flex items-center justify-between text-sm">
                <div>
                  <span className="font-mono text-xs font-semibold text-ink">{cc.code}</span>
                  <span className="ml-2 text-ink">{cc.name}</span>
                </div>
                <Badge tone={cc.is_active ? 'success' : 'neutral'}>
                  {cc.is_active ? t('Active') : t('Inactive')}
                </Badge>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card>
        <CardHeader title={t('Chart of Accounts')} subtitle={`${accounts.length} ${t('accounts')}`} />
        {accountsQ.isError && (
          <QueryError
            error={accountsQ.error}
            onRetry={() => void accountsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {accounts.length === 0 && !accountsQ.isLoading && !accountsQ.isError ? (
          <EmptyState
            title={t('No records found')}
            description="Click 'Seed Country CoA' to populate standard Azerbaijan National CoA accounts."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Code')}</th>
                  <th className="px-4 py-2.5">{t('Name')}</th>
                  <th className="px-4 py-2.5">{t('Type')}</th>
                  <th className="px-4 py-2.5">{t('Currency')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {accounts.map((a) => (
                  <tr key={a.id}>
                    <td className="px-5 py-2.5 font-mono text-xs text-ink">{a.code}</td>
                    <td className="px-4 py-2.5 text-ink">{a.name}</td>
                    <td className="px-4 py-2.5 capitalize text-xs text-ink-muted">
                      {a.account_type}
                    </td>
                    <td className="px-4 py-2.5 text-xs text-ink-muted">{a.currency}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal open={periodModal} onClose={() => setPeriodModal(false)} title={t('New Fiscal Period')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createPeriod.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Code')} required>
            <Input required value={pCode} onChange={(e) => setPCode(e.target.value)} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Start Date')} required>
              <Input type="date" required value={pStart} onChange={(e) => setPStart(e.target.value)} />
            </Field>
            <Field label={t('End Date')} required>
              <Input type="date" required value={pEnd} onChange={(e) => setPEnd(e.target.value)} />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setPeriodModal(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createPeriod.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal open={journalModal} onClose={() => setJournalModal(false)} title={t('New Journal')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createJournal.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Code')} required>
              <Input required value={jCode} onChange={(e) => setJCode(e.target.value)} />
            </Field>
            <Field label={t('Type')}>
              <Select
                value={jType}
                onChange={(e) =>
                  setJType(e.target.value as 'general' | 'sales' | 'purchase' | 'bank' | 'cash')
                }
              >
                <option value="general">General</option>
                <option value="sales">Sales</option>
                <option value="purchase">Purchase</option>
                <option value="bank">Bank</option>
                <option value="cash">Cash</option>
              </Select>
            </Field>
          </div>
          <Field label={t('Name')} required>
            <Input required value={jName} onChange={(e) => setJName(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setJournalModal(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createJournal.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={closeYearModal}
        onClose={() => {
          setConfirmCloseYearOpen(false);
          setCloseYearModal(false);
        }}
        title={t('Close Fiscal Year')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            setConfirmCloseYearOpen(true);
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <p className="text-xs text-ink-muted">
            {t(
              'Closes revenue and expense balances into Retained Earnings for the selected fiscal year range.',
            )}
          </p>
          <Field label={t('Journal')} required>
            <Select
              required
              value={closeJournalId}
              onChange={(e) => setCloseJournalId(e.target.value)}
            >
              {journals.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.code} · {j.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Date From')} required>
              <Input
                type="date"
                required
                value={closeDateFrom}
                onChange={(e) => setCloseDateFrom(e.target.value)}
              />
            </Field>
            <Field label={t('Date To')} required>
              <Input
                type="date"
                required
                value={closeDateTo}
                onChange={(e) => setCloseDateTo(e.target.value)}
              />
            </Field>
          </div>
          <Field label={t('Memo')}>
            <Input
              placeholder={`${t('Close Fiscal Year')} ${closeDateTo.slice(0, 4)}`}
              value={closeMemo}
              onChange={(e) => setCloseMemo(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setCloseYearModal(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="danger" disabled={closeFiscalYear.isPending}>
              {t('Close Fiscal Year')}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={confirmClosePeriod.target !== null}
        title={t('Close Fiscal Period')}
        message={
          <>
            {t(
              'Are you sure you want to close this fiscal period? No further journal entries can be posted to a closed period.',
            )}
            {confirmClosePeriod.target && (
              <span className="block mt-1 font-mono font-medium text-ink">
                {confirmClosePeriod.target.code} ({confirmClosePeriod.target.start_date} →{' '}
                {confirmClosePeriod.target.end_date})
              </span>
            )}
          </>
        }
        confirmLabel={t('Close Period')}
        variant="danger"
        loading={closePeriod.isPending}
        onCancel={confirmClosePeriod.close}
        onConfirm={() => {
          if (confirmClosePeriod.target) closePeriod.mutate(confirmClosePeriod.target.id);
        }}
      />

      <ConfirmDialog
        open={confirmCloseYearOpen && closeYearModal}
        title={t('Close Fiscal Year')}
        message={
          <>
            {t(
              'Are you sure you want to post the year-end closing entry? Revenue and expense balances will be transferred to Retained Earnings.',
            )}
            <span className="block mt-1 font-mono font-medium text-ink">
              {closeDateFrom} → {closeDateTo}
            </span>
          </>
        }
        confirmLabel={t('Close Fiscal Year')}
        variant="danger"
        loading={closeFiscalYear.isPending}
        onCancel={() => setConfirmCloseYearOpen(false)}
        onConfirm={() => closeFiscalYear.mutate()}
      />
    </div>
  );
}
