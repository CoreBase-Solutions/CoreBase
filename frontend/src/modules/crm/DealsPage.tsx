import { IconMessagePlus, IconPaperclip, IconPlus, IconSearch } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import { AttachmentsPanel } from '../../components/AttachmentsPanel';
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
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

type DealOut = components['schemas']['DealOut'];
type DealStage = 'new' | 'qualified' | 'proposal' | 'won' | 'lost';

const STAGES: readonly DealStage[] = ['new', 'qualified', 'proposal', 'won', 'lost'];
const PAGE_SIZE = 20;

export function DealsPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('crm.deal.write');

  const [stageFilter, setStageFilter] = useState<'all' | DealStage>('all');
  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [activityDeal, setActivityDeal] = useState<DealOut | null>(null);
  const [attachDeal, setAttachDeal] = useState<DealOut | null>(null);
  const [error, setError] = useState('');

  const [partyId, setPartyId] = useState('');
  const [title, setTitle] = useState('');
  const [amount, setAmount] = useState('0.00');
  const [currency, setCurrency] = useState('AZN');
  const [stage, setStage] = useState<DealStage>('new');

  const [actKind, setActKind] = useState<'note' | 'call' | 'meeting' | 'email'>('note');
  const [actSummary, setActSummary] = useState('');

  const dealsQ = useQuery({
    queryKey: ['crm', 'deals', stageFilter, search, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/crm/deals', {
        params: {
          query: {
            stage: stageFilter === 'all' ? undefined : stageFilter,
            search: search.trim() || undefined,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const partiesQ = useQuery({
    queryKey: ['parties', 'lookup'],
    enabled: permissions.includes('core.party.read'),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/parties', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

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
    onSuccess: () => qc.invalidateQueries({ queryKey: ['crm', 'deals'] }),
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
                setCurrency('AZN');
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

        {items.length === 0 && !dealsQ.isLoading ? (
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

        <Pagination
          total={total}
          limit={PAGE_SIZE}
          offset={offset}
          onChange={setOffset}
          prevLabel={t('Previous')}
          nextLabel={t('Next')}
        />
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
        title={`${t('Attachments')} · ${attachDeal?.title ?? ''}`}
      >
        {attachDeal && (
          <AttachmentsPanel resourceType="deal" resourceId={attachDeal.id} canWrite={canWrite} />
        )}
      </Modal>
    </div>
  );
}
