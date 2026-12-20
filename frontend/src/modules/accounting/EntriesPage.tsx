import { IconArrowBackUp, IconCheck, IconPlus, IconSearch, IconTrash } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { useCompanies } from '../../api/queries';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
import { nextLineUid } from '../../components/LineItemsEditor';
import { formatMoney } from '../../components/money';
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  Pagination,
  QueryError,
  Select,
} from '../../components/ui';
import { useDebouncedValue } from '../../components/useDebouncedValue';
import { useT } from '../../i18n';

interface DraftJeLine {
  _uid: string;
  account_id: string;
  description: string;
  debit: string;
  credit: string;
}

const PAGE_SIZE = 20;

export function EntriesPage({
  permissions,
  activeCompanyId,
  currentUserId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
  currentUserId: string;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canDraft = permissions.includes('accounting.entry.draft');
  const canPost = permissions.includes('accounting.entry.post');

  const [statusFilter, setStatusFilter] = useState<'all' | 'draft' | 'posted'>('all');
  const [search, setSearch] = useState('');
  const debouncedSearch = useDebouncedValue(search, 300);
  const [offset, setOffset] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [reverseId, setReverseId] = useState<string | null>(null);
  const [reverseDate, setReverseDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [confirmReverseOpen, setConfirmReverseOpen] = useState(false);
  const [error, setError] = useState('');
  const confirmPost = useConfirm<{ id: string; label: string }>();

  const [journalId, setJournalId] = useState('');
  const [entryDate, setEntryDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [reference, setReference] = useState('');
  const [memo, setMemo] = useState('');
  const [lines, setLines] = useState<DraftJeLine[]>([]);
  const [idemKey, setIdemKey] = useState('');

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

  const companiesQ = useCompanies(permissions.includes('core.company.read'));
  const activeCompany = (companiesQ.data ?? []).find((c) => c.id === activeCompanyId);
  const defaultCurrency = activeCompany?.currency ?? 'AZN';

  const entriesQ = useQuery({
    queryKey: ['accounting', 'entries', activeCompanyId, statusFilter, debouncedSearch, offset],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/accounting/entries', {
        params: {
          query: {
            company_id: activeCompanyId!,
            status: statusFilter === 'all' ? undefined : statusFilter,
            search: debouncedSearch.trim() || undefined,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const createEntry = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company.');
      const { data, error: err } = await api.POST('/api/v1/accounting/entries', {
        body: {
          company_id: activeCompanyId,
          journal_id: journalId,
          entry_date: entryDate,
          reference: reference.trim() || null,
          memo: memo.trim() || null,
          currency: defaultCurrency,
          idempotency_key: idemKey,
          lines: lines.map(({ account_id, description, debit, credit }) => ({
            account_id,
            description,
            debit,
            credit,
          })),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['accounting'] });
      setCreateOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const postEntry = useMutation({
    mutationFn: async (entryId: string) => {
      const { data, error: err } = await api.POST('/api/v1/accounting/entries/{entry_id}/post', {
        params: { path: { entry_id: entryId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      qc.invalidateQueries({ queryKey: ['accounting'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmPost.close(),
  });

  const reverseEntry = useMutation({
    mutationFn: async () => {
      if (!reverseId) throw new Error('Select an entry.');
      const { data, error: err } = await api.POST('/api/v1/accounting/entries/{entry_id}/reverse', {
        params: { path: { entry_id: reverseId } },
        body: { reversal_date: reverseDate },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['accounting'] });
      setConfirmReverseOpen(false);
      setReverseId(null);
    },
    onError: (err) => {
      setConfirmReverseOpen(false);
      setError(extractErrorMessage(err));
    },
  });

  const accounts = accountsQ.data ?? [];
  const journals = journalsQ.data ?? [];
  const items = entriesQ.data?.items ?? [];
  const total = entriesQ.data?.total ?? 0;

  function openCreate() {
    setError('');
    setJournalId(journals[0]?.id ?? '');
    setReference('');
    setMemo('');
    const firstAcct = accounts[0]?.id ?? '';
    const secondAcct = accounts[1]?.id ?? firstAcct;
    setLines([
      { _uid: nextLineUid(), account_id: firstAcct, description: '', debit: '100.00', credit: '0' },
      { _uid: nextLineUid(), account_id: secondAcct, description: '', debit: '0', credit: '100.00' },
    ]);
    setIdemKey(`je-${crypto.randomUUID()}`);
    setCreateOpen(true);
  }

  return (
    <div>
      <PageHeader
        pretitle={t('Accounting')}
        title={t('Journal Entries')}
        actions={
          canDraft && (
            <Button variant="primary" onClick={openCreate} disabled={journals.length === 0 || accounts.length < 2}>
              <IconPlus size={16} />
              New Entry
            </Button>
          )
        }
      />

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-border">
          <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'draft', 'posted'] as const).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => {
                  setStatusFilter(key);
                  setOffset(0);
                }}
                className={`px-3 h-8 font-medium capitalize cursor-pointer ${
                  statusFilter === key
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                {key}
              </button>
            ))}
          </div>

          <div className="relative w-full sm:w-64">
            <IconSearch
              size={15}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-subtle"
            />
            <Input
              className="pl-8 h-8 text-xs"
              placeholder={`${t('Search')} ref / memo…`}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setOffset(0);
              }}
            />
          </div>
        </div>

        {error && !createOpen && !reverseId && (
          <div className="p-4">
            <Alert>{error}</Alert>
          </div>
        )}

        {entriesQ.isError && (
          <QueryError
            error={entriesQ.error}
            onRetry={() => void entriesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !entriesQ.isLoading && !entriesQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Entry #</th>
                  <th className="px-4 py-2.5">Date</th>
                  <th className="px-4 py-2.5">Reference / Memo</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5 text-right">Amount</th>
                  {canPost && <th className="px-4 py-2.5 text-right">{t('Actions')}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((e) => (
                  <tr key={e.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-mono text-xs text-ink">
                      {e.entry_number ?? 'Draft'}
                    </td>
                    <td className="px-4 py-3 text-ink-muted tabular-nums">{e.entry_date}</td>
                    <td className="px-4 py-3 text-ink">
                      {e.reference && <span className="font-medium mr-2">{e.reference}</span>}
                      <span className="text-ink-muted">{e.memo ?? '—'}</span>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={e.status === 'posted' ? 'success' : 'warning'}>{e.status}</Badge>
                    </td>
                    <td className="px-4 py-3 text-right font-medium tabular-nums text-ink">
                      {formatMoney(e.total_debit, e.currency)}
                    </td>
                    {canPost && (
                      <td className="px-4 py-3 text-right">
                        {e.status === 'draft' && e.created_by !== currentUserId && (
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={postEntry.isPending}
                            onClick={() =>
                              confirmPost.ask({
                                id: e.id,
                                label: `${e.entry_number ?? t('Draft')} · ${formatMoney(e.total_debit, e.currency)}`,
                              })
                            }
                          >
                            <IconCheck size={14} />
                            {t('Post')}
                          </Button>
                        )}
                        {e.status === 'draft' && e.created_by === currentUserId && (
                          <span className="text-xs text-ink-subtle">Awaiting reviewer</span>
                        )}
                        {e.status === 'posted' && !e.reversed_entry_id && (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setError('');
                              setReverseDate(e.entry_date);
                              setReverseId(e.id);
                            }}
                          >
                            <IconArrowBackUp size={14} />
                            Reverse
                          </Button>
                        )}
                      </td>
                    )}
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

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="New Draft Journal Entry">
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createEntry.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-2 gap-3">
            <Field label="Journal" required>
              <Select required value={journalId} onChange={(e) => setJournalId(e.target.value)}>
                {journals.map((j) => (
                  <option key={j.id} value={j.id}>
                    {j.code} · {j.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Entry date" required>
              <Input
                type="date"
                required
                value={entryDate}
                onChange={(e) => setEntryDate(e.target.value)}
              />
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Reference">
              <Input value={reference} onChange={(e) => setReference(e.target.value)} />
            </Field>
            <Field label="Memo">
              <Input value={memo} onChange={(e) => setMemo(e.target.value)} />
            </Field>
          </div>

          <div className="space-y-2">
            <div className="flex justify-between items-center">
              <span className="text-xs font-medium text-ink">Balanced lines</span>
              <Button
                size="sm"
                onClick={() =>
                  setLines([
                    ...lines,
                    {
                      _uid: nextLineUid(),
                      account_id: accounts[0]?.id ?? '',
                      description: '',
                      debit: '0',
                      credit: '0',
                    },
                  ])
                }
              >
                <IconPlus size={14} />
                {t('Add line')}
              </Button>
            </div>
            <div className="space-y-2">
              {lines.map((ln) => (
                <div key={ln._uid} className="grid grid-cols-12 gap-1.5 items-center">
                  <div className="col-span-5">
                    <Select
                      className="h-8 text-xs"
                      value={ln.account_id}
                      onChange={(e) =>
                        setLines(
                          lines.map((x) =>
                            x._uid === ln._uid ? { ...x, account_id: e.target.value } : x,
                          ),
                        )
                      }
                    >
                      {accounts.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.code} · {a.name}
                        </option>
                      ))}
                    </Select>
                  </div>
                  <div className="col-span-3">
                    <Input
                      className="h-8 text-xs tabular-nums"
                      placeholder="Debit"
                      value={ln.debit}
                      onChange={(e) =>
                        setLines(
                          lines.map((x) =>
                            x._uid === ln._uid ? { ...x, debit: e.target.value } : x,
                          ),
                        )
                      }
                    />
                  </div>
                  <div className="col-span-3">
                    <Input
                      className="h-8 text-xs tabular-nums"
                      placeholder="Credit"
                      value={ln.credit}
                      onChange={(e) =>
                        setLines(
                          lines.map((x) =>
                            x._uid === ln._uid ? { ...x, credit: e.target.value } : x,
                          ),
                        )
                      }
                    />
                  </div>
                  <div className="col-span-1 text-center">
                    <button
                      type="button"
                      disabled={lines.length <= 2}
                      onClick={() => setLines(lines.filter((x) => x._uid !== ln._uid))}
                      className="p-1 text-ink-muted hover:text-danger disabled:opacity-30 cursor-pointer"
                    >
                      <IconTrash size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setCreateOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createEntry.isPending}>
              Save Draft
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={reverseId !== null}
        onClose={() => {
          setConfirmReverseOpen(false);
          setReverseId(null);
        }}
        title={t('Reverse Journal Entry')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            setConfirmReverseOpen(true);
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label="Reversal date (must be in an open period)" required>
            <Input
              type="date"
              required
              value={reverseDate}
              onChange={(e) => setReverseDate(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setReverseId(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="danger" disabled={reverseEntry.isPending}>
              {t('Reverse')}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={confirmPost.target !== null}
        title={t('Post Journal Entry')}
        message={
          <>
            {t(
              'Are you sure you want to post this journal entry? Posted entries are permanent and cannot be modified.',
            )}
            {confirmPost.target && (
              <span className="block mt-1 font-mono font-medium text-ink">
                {confirmPost.target.label}
              </span>
            )}
          </>
        }
        confirmLabel={t('Post')}
        variant="primary"
        loading={postEntry.isPending}
        onCancel={confirmPost.close}
        onConfirm={() => {
          if (confirmPost.target) postEntry.mutate(confirmPost.target.id);
        }}
      />

      <ConfirmDialog
        open={confirmReverseOpen && reverseId !== null}
        title={t('Reverse Journal Entry')}
        message={
          <>
            {t(
              'Are you sure you want to post a compensating reversal for this journal entry? This action cannot be undone.',
            )}
            <span className="block mt-1 font-mono font-medium text-ink">{reverseDate}</span>
          </>
        }
        confirmLabel={t('Reverse')}
        variant="danger"
        loading={reverseEntry.isPending}
        onCancel={() => setConfirmReverseOpen(false)}
        onConfirm={() => reverseEntry.mutate()}
      />
    </div>
  );
}
