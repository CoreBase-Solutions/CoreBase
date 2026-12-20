import {
  IconArrowRight,
  IconGripVertical,
  IconLayoutKanban,
  IconList,
  IconMessagePlus,
  IconPaperclip,
  IconPlus,
  IconSearch,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { DragEvent, FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { useCompanies, usePartiesLookup } from '../../api/queries';
import type { components } from '../../api/schema';
import { DocumentChatter } from '../../components/DocumentChatter';
import { StatusBar } from '../../components/StatusBar';
import { addDecimals, formatMoney, toFixedDecimal } from '../../components/money';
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

type DealOut = components['schemas']['DealOut'];
type DealStage = NonNullable<components['schemas']['DealUpdate']['stage']>;
type DealListResponse = { items: DealOut[]; total: number; limit: number; offset: number };

const STAGES: readonly DealStage[] = ['new', 'qualified', 'proposal', 'won', 'lost'];
const PAGE_SIZE = 20;

export function DealsPage({
  permissions,
  activeCompanyId = null,
}: {
  permissions: string[];
  activeCompanyId?: string | null;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('crm.deal.write');

  const [viewMode, setViewMode] = useState<'list' | 'kanban'>('kanban');
  const [stageFilter, setStageFilter] = useState<'all' | DealStage>('all');
  const [search, setSearch] = useState('');
  const debouncedSearch = useDebouncedValue(search, 300);
  const [offset, setOffset] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [activityDeal, setActivityDeal] = useState<DealOut | null>(null);
  const [attachDeal, setAttachDeal] = useState<DealOut | null>(null);
  const [draggingDealId, setDraggingDealId] = useState<string | null>(null);
  const [dragOverStage, setDragOverStage] = useState<DealStage | null>(null);
  const [error, setError] = useState('');

  const [partyId, setPartyId] = useState('');
  const [title, setTitle] = useState('');
  const [amount, setAmount] = useState('0.00');
  const [currency, setCurrency] = useState('AZN');
  const [stage, setStage] = useState<DealStage>('new');

  const [actKind, setActKind] = useState<'note' | 'call' | 'meeting' | 'email'>('note');
  const [actSummary, setActSummary] = useState('');

  const dealsQueryKey = ['crm', 'deals', viewMode, stageFilter, debouncedSearch, offset] as const;

  const dealsQ = useQuery({
    queryKey: dealsQueryKey,
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/crm/deals', {
        params: {
          query: {
            stage: viewMode === 'kanban' || stageFilter === 'all' ? undefined : stageFilter,
            search: debouncedSearch.trim() || undefined,
            limit: viewMode === 'kanban' ? 100 : PAGE_SIZE,
            offset: viewMode === 'kanban' ? 0 : offset,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));
  const companiesQ = useCompanies(permissions.includes('core.company.read'));

  const createDeal = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/crm/deals', {
        body: {
          party_id: partyId,
          title: title.trim(),
          stage,
          amount: amount.trim(),
          currency: currency.trim().toUpperCase(),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['crm', 'deals'] });
      setCreateOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const moveStage = useMutation({
    mutationFn: async ({ deal, nextStage }: { deal: DealOut; nextStage: DealStage }) => {
      const { data, error: err } = await api.PATCH('/api/v1/crm/deals/{deal_id}', {
        params: { path: { deal_id: deal.id } },
        body: { version: deal.version, stage: nextStage },
      });
      if (err) throw err;
      return data;
    },
    onMutate: async ({ deal, nextStage }) => {
      setError('');
      await qc.cancelQueries({ queryKey: dealsQueryKey });
      const prev = qc.getQueryData<DealListResponse>(dealsQueryKey);
      if (prev) {
        qc.setQueryData<DealListResponse>(dealsQueryKey, {
          ...prev,
          items: prev.items.map((item) =>
            item.id === deal.id ? { ...item, stage: nextStage } : item,
          ),
        });
      }
      return { prev };
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.prev) {
        qc.setQueryData(dealsQueryKey, ctx.prev);
      }
      setError(extractErrorMessage(err));
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['crm', 'deals'] });
    },
  });

  const addActivity = useMutation({
    mutationFn: async () => {
      if (!activityDeal) throw new Error('No deal selected');
      const { data, error: err } = await api.POST('/api/v1/crm/activities', {
        body: {
          party_id: activityDeal.party_id,
          deal_id: activityDeal.id,
          kind: actKind,
          summary: actSummary.trim(),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setActivityDeal(null);
      setActSummary('');
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const parties = partiesQ.data ?? [];
  const partyNames = new Map(parties.map((p) => [p.id, p.name]));
  const companies = companiesQ.data ?? [];
  const activeCompany = companies.find((c) => c.id === activeCompanyId) ?? companies[0];
  const defaultCurrency = activeCompany?.currency ?? 'AZN';
  const items = dealsQ.data?.items ?? [];
  const total = dealsQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        pretitle="CRM"
        title={t('Deals')}
        actions={
          canWrite && (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setPartyId(parties[0]?.id ?? '');
                setTitle('');
                setAmount('0.00');
                setCurrency(defaultCurrency);
                setStage('new');
                setCreateOpen(true);
              }}
            >
              <IconPlus size={16} />
              {t('New Deal')}
            </Button>
          )
        }
      />

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-border">
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
              <button
                type="button"
                onClick={() => setViewMode('kanban')}
                className={`inline-flex items-center gap-1.5 px-2.5 h-8 font-medium cursor-pointer ${
                  viewMode === 'kanban'
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                <IconLayoutKanban size={14} />
                {t('Kanban')}
              </button>
              <button
                type="button"
                onClick={() => setViewMode('list')}
                className={`inline-flex items-center gap-1.5 px-2.5 h-8 font-medium cursor-pointer ${
                  viewMode === 'list'
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                <IconList size={14} />
                {t('List')}
              </button>
            </div>

            {viewMode === 'list' && (
              <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
                {(['all', ...STAGES] as const).map((st) => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => {
                      setStageFilter(st);
                      setOffset(0);
                    }}
                    className={`px-3 h-8 font-medium capitalize cursor-pointer ${
                      stageFilter === st
                        ? 'bg-primary-soft text-primary'
                        : 'bg-surface text-ink-muted hover:text-ink'
                    }`}
                  >
                    {st}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="relative w-full sm:w-64">
            <IconSearch
              size={15}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-subtle"
            />
            <Input
              className="pl-8 h-8 text-xs"
              placeholder={`${t('Search')}…`}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setOffset(0);
              }}
            />
          </div>
        </div>

        {error && !createOpen && !activityDeal && (
          <div className="p-4">
            <Alert>{error}</Alert>
          </div>
        )}

        {dealsQ.isError && (
          <QueryError
            error={dealsQ.error}
            onRetry={() => void dealsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {viewMode === 'kanban' ? (
          <div className="p-4 grid grid-cols-1 md:grid-cols-3 xl:grid-cols-5 gap-3 bg-canvas/50">
            {STAGES.map((st, stageIdx) => {
              const colDeals = items.filter((d) => d.stage === st);
              const totalsByCur = new Map<string, string>();
              for (const d of colDeals) {
                totalsByCur.set(
                  d.currency,
                  addDecimals(totalsByCur.get(d.currency) ?? '0', d.amount),
                );
              }
              const nextStage = stageIdx < 3 ? STAGES[stageIdx + 1] : null;
              const isOver = dragOverStage === st;
              return (
                <div
                  key={st}
                  onDragOver={(e: DragEvent<HTMLDivElement>) => {
                    if (!canWrite) return;
                    e.preventDefault();
                    e.dataTransfer.dropEffect = 'move';
                    setDragOverStage(st);
                  }}
                  onDragLeave={(e: DragEvent<HTMLDivElement>) => {
                    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                      if (dragOverStage === st) setDragOverStage(null);
                    }
                  }}
                  onDrop={(e: DragEvent<HTMLDivElement>) => {
                    e.preventDefault();
                    const dealId = e.dataTransfer.getData('text/plain') || draggingDealId;
                    setDraggingDealId(null);
                    setDragOverStage(null);
                    if (!canWrite || !dealId) return;
                    const found = items.find((item) => item.id === dealId);
                    if (found && found.stage !== st) {
                      moveStage.mutate({ deal: found, nextStage: st });
                    }
                  }}
                  className={`rounded-lg border flex flex-col min-h-[240px] transition-all ${
                    isOver
                      ? 'border-primary bg-primary-soft/50 ring-2 ring-primary/30'
                      : 'border-border bg-surface-subtle/60'
                  }`}
                >
                  <div className="px-3 py-2.5 border-b border-border bg-surface rounded-t-lg">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold uppercase tracking-wider text-ink capitalize">
                        {st}
                      </span>
                      <Badge tone={st === 'won' ? 'success' : st === 'lost' ? 'danger' : 'primary'}>
                        {colDeals.length}
                      </Badge>
                    </div>
                    {totalsByCur.size > 0 && (
                      <div className="mt-1 text-[11px] font-medium tabular-nums text-ink-muted">
                        {Array.from(totalsByCur.entries())
                          .map(([cur, val]) => formatMoney(toFixedDecimal(val, 2), cur))
                          .join(' · ')}
                      </div>
                    )}
                  </div>
                  <div className="p-2 space-y-2 flex-1">
                    {colDeals.length === 0 ? (
                      <div className="py-6 text-center text-[11px] text-ink-subtle">
                        {isOver ? t('Drop here') : '—'}
                      </div>
                    ) : (
                      colDeals.map((d) => (
                        <div
                          key={d.id}
                          draggable={canWrite}
                          onDragStart={(e: DragEvent<HTMLDivElement>) => {
                            if (!canWrite) return;
                            e.dataTransfer.setData('text/plain', d.id);
                            e.dataTransfer.effectAllowed = 'move';
                            setDraggingDealId(d.id);
                          }}
                          onDragEnd={() => {
                            setDraggingDealId(null);
                            setDragOverStage(null);
                          }}
                          className={`rounded-md border border-border bg-surface p-2.5 shadow-2xs space-y-2 transition-all ${
                            draggingDealId === d.id ? 'opacity-40 scale-95 ring-2 ring-primary' : ''
                          }`}
                        >
                          <div className="flex items-start justify-between gap-1">
                            <div className="min-w-0">
                              <div className="text-xs font-semibold text-ink leading-snug">
                                {d.title}
                              </div>
                              <div className="text-[11px] text-ink-muted mt-0.5 truncate">
                                {partyNames.get(d.party_id) ?? d.party_id.slice(0, 8)}
                              </div>
                            </div>
                            {canWrite && (
                              <IconGripVertical
                                size={14}
                                className="text-ink-subtle shrink-0 cursor-grab active:cursor-grabbing"
                              />
                            )}
                          </div>
                          <div className="text-xs font-semibold tabular-nums text-primary">
                            {formatMoney(d.amount, d.currency)}
                          </div>
                          <div className="flex items-center justify-between gap-1 pt-1.5 border-t border-border">
                            <div className="inline-flex gap-0.5">
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => setAttachDeal(d)}
                                title={t('History')}
                              >
                                <IconPaperclip size={13} />
                              </Button>
                              {canWrite && (
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => {
                                    setError('');
                                    setActKind('note');
                                    setActSummary('');
                                    setActivityDeal(d);
                                  }}
                                  title={t('Log activity')}
                                >
                                  <IconMessagePlus size={13} />
                                </Button>
                              )}
                            </div>
                            {canWrite && nextStage && (
                              <button
                                type="button"
                                onClick={() => moveStage.mutate({ deal: d, nextStage })}
                                className="inline-flex items-center gap-0.5 px-2 h-6 rounded text-[11px] font-medium bg-primary-soft text-primary hover:bg-primary hover:text-white transition-colors capitalize cursor-pointer"
                              >
                                {nextStage}
                                <IconArrowRight size={11} />
                              </button>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        ) : items.length === 0 && !dealsQ.isLoading && !dealsQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Deal')}</th>
                  <th className="px-4 py-2.5">{t('Customer')}</th>
                  <th className="px-4 py-2.5">{t('Stage')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Amount')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((d) => {
                  const tone =
                    d.stage === 'won'
                      ? 'success'
                      : d.stage === 'lost'
                        ? 'danger'
                        : d.stage === 'proposal'
                          ? 'primary'
                          : 'neutral';
                  return (
                    <tr key={d.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3 font-medium text-ink">{d.title}</td>
                      <td className="px-4 py-3 text-ink-muted">
                        {partyNames.get(d.party_id) ?? d.party_id.slice(0, 8)}
                      </td>
                      <td className="px-4 py-3">
                        {canWrite ? (
                          <select
                            aria-label="Deal stage"
                            value={d.stage}
                            onChange={(e) =>
                              moveStage.mutate({
                                deal: d,
                                nextStage: e.target.value as DealStage,
                              })
                            }
                            className="h-7 rounded border border-border bg-surface px-2 text-xs capitalize text-ink"
                          >
                            {STAGES.map((st) => (
                              <option key={st} value={st}>
                                {st}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <Badge tone={tone}>{d.stage}</Badge>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right font-medium tabular-nums text-ink">
                        {formatMoney(d.amount, d.currency)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex gap-1">
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setAttachDeal(d)}
                            title={t('Attachments')}
                          >
                            <IconPaperclip size={14} />
                          </Button>
                          {canWrite && (
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => {
                                setError('');
                                setActKind('note');
                                setActSummary('');
                                setActivityDeal(d);
                              }}
                            >
                              <IconMessagePlus size={14} />
                              {t('Log activity')}
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {viewMode === 'list' && (
          <Pagination
            total={total}
            limit={PAGE_SIZE}
            offset={offset}
            onChange={setOffset}
            prevLabel={t('Previous')}
            nextLabel={t('Next')}
          />
        )}
      </Card>

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title={t('New Deal')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createDeal.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label="Customer" required>
            <Select required value={partyId} onChange={(e) => setPartyId(e.target.value)}>
              {parties.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Deal title" required>
            <Input required value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <div className="grid grid-cols-3 gap-3">
            <Field label="Amount" required>
              <Input
                required
                className="tabular-nums"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </Field>
            <Field label={t('Currency')} required>
              <Input
                required
                maxLength={3}
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
              />
            </Field>
            <Field label="Stage">
              <Select value={stage} onChange={(e) => setStage(e.target.value as DealStage)}>
                {STAGES.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setCreateOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createDeal.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={activityDeal !== null}
        onClose={() => setActivityDeal(null)}
        title={`Log activity · ${activityDeal?.title ?? ''}`}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            addActivity.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Type')}>
            <Select
              value={actKind}
              onChange={(e) => setActKind(e.target.value as 'note' | 'call' | 'meeting' | 'email')}
            >
              <option value="note">Note</option>
              <option value="call">Call</option>
              <option value="meeting">Meeting</option>
              <option value="email">Email</option>
            </Select>
          </Field>
          <Field label="Summary" required>
            <Input required value={actSummary} onChange={(e) => setActSummary(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setActivityDeal(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={addActivity.isPending}>
              {t('Save')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={attachDeal !== null}
        onClose={() => setAttachDeal(null)}
        title={`${attachDeal?.title ?? ''}`}
        size="lg"
      >
        {attachDeal && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <StatusBar
                steps={STAGES.slice(0, 4).map((s) => ({ id: s, label: s }))}
                current={attachDeal.stage}
                dangerStates={['lost']}
              />
              <span className="text-sm font-semibold tabular-nums text-primary">
                {formatMoney(attachDeal.amount, attachDeal.currency)}
              </span>
            </div>
            <DocumentChatter
              resourceType="deal"
              resourceId={attachDeal.id}
              permissions={permissions}
              canWrite={canWrite}
            />
          </div>
        )}
      </Modal>
    </div>
  );
}
