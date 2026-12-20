import { IconLock, IconPlus, IconSparkles } from '@tabler/icons-react';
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

  const [periodModal, setPeriodModal] = useState(false);
  const [journalModal, setJournalModal] = useState(false);
  const [error, setError] = useState('');
  const confirmClosePeriod = useConfirm<{ id: string; code: string; start_date: string; end_date: string }>();

  const [pCode, setPCode] = useState('2026-11');
  const [pStart, setPStart] = useState('2026-11-01');
  const [pEnd, setPEnd] = useState('2026-11-30');

  const [jCode, setJCode] = useState('GEN');
  const [jName, setJName] = useState('General Journal');
  const [jType, setJType] = useState<'general' | 'sales' | 'purchase' | 'bank' | 'cash'>('general');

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
    onSuccess: () => qc.invalidateQueries({ queryKey: ['accounting', 'accounts'] }),
    onError: (err) => setError(extractErrorMessage(err)),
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

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('Accounting')}
        title={t('Accounting Setup')}
        actions={
          canWrite && (
            <>
              <Button onClick={() => setPeriodModal(true)}>
                <IconPlus size={15} />
                New Period
              </Button>
              <Button onClick={() => setJournalModal(true)}>
                <IconPlus size={15} />
                New Journal
              </Button>
              <Button
                variant="primary"
                disabled={!activeCompanyId || seedCoa.isPending}
                onClick={() => seedCoa.mutate()}
              >
                <IconSparkles size={15} />
                Seed Country CoA
              </Button>
            </>
          )
        }
      />

      {error && !periodModal && !journalModal && <Alert>{error}</Alert>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card>
          <CardHeader title="Fiscal Periods" subtitle={`${periods.length} configured`} />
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
          <CardHeader title="Journals" subtitle={`${journals.length} configured`} />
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
        <CardHeader title="Chart of Accounts" subtitle={`${accounts.length} accounts`} />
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

      <Modal open={periodModal} onClose={() => setPeriodModal(false)} title="New Fiscal Period">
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
            <Field label="Start date" required>
              <Input type="date" required value={pStart} onChange={(e) => setPStart(e.target.value)} />
            </Field>
            <Field label="End date" required>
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

      <Modal open={journalModal} onClose={() => setJournalModal(false)} title="New Journal">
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
    </div>
  );
}
