import {
  IconArrowRight,
  IconCalculator,
  IconFileInvoice,
  IconGripVertical,
  IconLayoutKanban,
  IconList,
  IconPlus,
  IconSearch,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { DragEvent, FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { usePartiesLookup } from '../../api/queries';
import type { components } from '../../api/schema';
import { DocumentChatter } from '../../components/DocumentChatter';
import { StatusBar } from '../../components/StatusBar';
import { addDecimals, formatMoney, isPositiveDecimal, toFixedDecimal } from '../../components/money';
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
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

type ApplicationOut = components['schemas']['ApplicationOut'];
type AppState = NonNullable<components['schemas']['ApplicationUpdate']['state']>;

const KANBAN_STATES: readonly AppState[] = [
  'shortlisted',
  'preparing',
  'submitted',
  'conditional_offer',
  'offer',
  'visa',
  'enrolled',
];

const ALL_STATES: readonly AppState[] = [...KANBAN_STATES, 'rejected', 'withdrawn'];

export function ApplicationsPage({
  permissions,
  activeCompanyId,
  onInvoiceCreated,
}: {
  permissions: string[];
  activeCompanyId: string | null;
  onInvoiceCreated: () => void;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('education.abroad.write');
  const canInvoice = permissions.includes('invoicing.invoice.write');

  const [viewMode, setViewMode] = useState<'kanban' | 'list'>('kanban');
  const [search, setSearch] = useState('');
  const [fitFilter, setFitFilter] = useState<'all' | 'fit' | 'below' | 'incomplete' | 'not_run'>(
    'all',
  );
  const [error, setError] = useState('');
  const [createOpen, setCreateOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  // Drag-and-drop state
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [dragOverCol, setDragOverCol] = useState<AppState | null>(null);

  // Create form
  const [studentId, setStudentId] = useState('');
  const [programId, setProgramId] = useState('');
  const [intake, setIntake] = useState('Fall 2027');
  const [deadline, setDeadline] = useState('');
  const [serviceFee, setServiceFee] = useState('1000.00');
  const [commissionAmt, setCommissionAmt] = useState('0.00');
  const [currency, setCurrency] = useState('EUR');

  const appsQ = useQuery({
    queryKey: ['education', 'applications'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/applications', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const detailQ = useQuery({
    queryKey: ['education', 'application', selectedId],
    enabled: Boolean(selectedId),
    queryFn: async () => {
      const { data, error: err } = await api.GET(
        '/api/v1/education/applications/{application_id}',
        { params: { path: { application_id: selectedId! } } },
      );
      if (err) throw err;
      return data;
    },
  });

  const studentsQ = useQuery({
    queryKey: ['education', 'students', 'lookup'],
    enabled: permissions.includes('education.student.read'),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/students', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));

  const unisQ = useQuery({
    queryKey: ['education', 'universities', 'lookup'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/universities');
      if (err) throw err;
      return data;
    },
  });

  const progsQ = useQuery({
    queryKey: ['education', 'programs', 'lookup'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/programs');
      if (err) throw err;
      return data;
    },
  });

  const createApp = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company first.');
      const { data, error: err } = await api.POST('/api/v1/education/applications', {
        body: {
          company_id: activeCompanyId,
          student_id: studentId,
          program_id: programId,
          intake: intake.trim() || null,
          deadline: deadline || null,
          service_fee: serviceFee.trim() || '0',
          commission_amount: commissionAmt.trim() || '0',
          currency: currency.trim().toUpperCase(),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: (created) => {
      qc.invalidateQueries({ queryKey: ['education', 'applications'] });
      setCreateOpen(false);
      setSelectedId(created.id);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const patchApp = useMutation({
    mutationFn: async ({
      app,
      body,
    }: {
      app: ApplicationOut;
      body: Omit<components['schemas']['ApplicationUpdate'], 'version'>;
    }) => {
      const { data, error: err } = await api.PATCH(
        '/api/v1/education/applications/{application_id}',
        {
          params: { path: { application_id: app.id } },
          body: { version: app.version, ...body },
        },
      );
      if (err) throw err;
      return data;
    },
    onMutate: async ({ app, body }) => {
      await qc.cancelQueries({ queryKey: ['education', 'applications'] });
      const prevApps = qc.getQueryData<ApplicationOut[]>(['education', 'applications']);
      if (prevApps && body.state) {
        qc.setQueryData<ApplicationOut[]>(
          ['education', 'applications'],
          prevApps.map((item) => (item.id === app.id ? { ...item, state: body.state! } : item)),
        );
      }
      return { prevApps };
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.prevApps) {
        qc.setQueryData(['education', 'applications'], ctx.prevApps);
      }
      setError(extractErrorMessage(err));
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['education', 'applications'] });
      void qc.invalidateQueries({ queryKey: ['education', 'application', selectedId] });
    },
  });

  const calculateFit = useMutation({
    mutationFn: async (appId: string) => {
      const { data, error: err } = await api.POST(
        '/api/v1/education/applications/{application_id}/calculate-fit',
        { params: { path: { application_id: appId } } },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'applications'] });
      qc.invalidateQueries({ queryKey: ['education', 'application', selectedId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const billApplication = useMutation({
    mutationFn: async ({
      appId,
      billType,
    }: {
      appId: string;
      billType: 'service_fee' | 'commission';
    }) => {
      const { data, error: err } = await api.POST(
        '/api/v1/education/applications/{application_id}/create-invoice',
        {
          params: { path: { application_id: appId } },
          body: { bill_type: billType, tax_rate: '0' },
        },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'applications'] });
      qc.invalidateQueries({ queryKey: ['education', 'application', selectedId] });
      qc.invalidateQueries({ queryKey: ['invoicing'] });
      setSelectedId(null);
      onInvoiceCreated();
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const allApps = appsQ.data ?? [];
  const studentById = new Map((studentsQ.data ?? []).map((s) => [s.id, s]));
  const partyById = new Map((partiesQ.data ?? []).map((p) => [p.id, p]));
  const uniById = new Map((unisQ.data ?? []).map((u) => [u.id, u]));
  const progById = new Map((progsQ.data ?? []).map((p) => [p.id, p]));
  const activeApp = detailQ.data ?? allApps.find((a) => a.id === selectedId) ?? null;

  function studentName(sid: string): string {
    const st = studentById.get(sid);
    if (!st) return sid.slice(0, 8);
    const p = partyById.get(st.party_id);
    return `${st.reference} · ${p?.name ?? st.party_id.slice(0, 8)}`;
  }

  function programTitle(pid: string): { uni: string; prog: string } {
    const p = progById.get(pid);
    if (!p) return { uni: '—', prog: pid.slice(0, 8) };
    const u = uniById.get(p.university_id);
    return { uni: u?.name ?? '—', prog: p.name };
  }

  function fitTone(status: string): 'success' | 'warning' | 'danger' | 'neutral' {
    if (status === 'fit') return 'success';
    if (status === 'below') return 'danger';
    if (status === 'incomplete') return 'warning';
    return 'neutral';
  }

  const apps = allApps.filter((a) => {
    if (fitFilter !== 'all' && a.fit_status !== fitFilter) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      const sLabel = studentName(a.student_id).toLowerCase();
      const { uni, prog } = programTitle(a.program_id);
      if (
        !sLabel.includes(q) &&
        !uni.toLowerCase().includes(q) &&
        !prog.toLowerCase().includes(q)
      ) {
        return false;
      }
    }
    return true;
  });

  function onDragStart(e: DragEvent<HTMLDivElement>, app: ApplicationOut) {
    if (!canWrite) return;
    e.dataTransfer.setData('text/plain', app.id);
    e.dataTransfer.effectAllowed = 'move';
    setDraggingId(app.id);
  }

  function onDragEnd() {
    setDraggingId(null);
    setDragOverCol(null);
  }

  function onDropColumn(e: DragEvent<HTMLDivElement>, targetState: AppState) {
    e.preventDefault();
    const appId = e.dataTransfer.getData('text/plain') || draggingId;
    setDraggingId(null);
    setDragOverCol(null);
    if (!canWrite || !appId) return;
    const app = allApps.find((a) => a.id === appId);
    if (!app || app.state === targetState) return;
    setError('');
    patchApp.mutate({ app, body: { state: targetState } });
  }

  return (
    <div>
      <PageHeader
        pretitle={t('Education')}
        title={t('Applications')}
        actions={
          <div className="flex items-center gap-2">
            <div className="inline-flex rounded-md border border-border bg-surface p-0.5">
              <button
                type="button"
                onClick={() => setViewMode('kanban')}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium cursor-pointer ${
                  viewMode === 'kanban' ? 'bg-primary text-white' : 'text-ink-muted hover:text-ink'
                }`}
              >
                <IconLayoutKanban size={14} />
                {t('Kanban')}
              </button>
              <button
                type="button"
                onClick={() => setViewMode('list')}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium cursor-pointer ${
                  viewMode === 'list' ? 'bg-primary text-white' : 'text-ink-muted hover:text-ink'
                }`}
              >
                <IconList size={14} />
                {t('List')}
              </button>
            </div>
            {canWrite && (
              <Button
                variant="primary"
                onClick={() => {
                  setError('');
                  setStudentId(studentsQ.data?.[0]?.id ?? '');
                  setProgramId(progsQ.data?.[0]?.id ?? '');
                  setCreateOpen(true);
                }}
              >
                <IconPlus size={15} />
                {t('New Application')}
              </Button>
            )}
          </div>
        }
      />

      {error && !createOpen && !selectedId && (
        <div className="mb-3">
          <Alert>{error}</Alert>
        </div>
      )}

      {appsQ.isError && (
        <Card className="mb-4">
          <QueryError
            error={appsQ.error}
            onRetry={() => void appsQ.refetch()}
            retryLabel={t('Retry')}
          />
        </Card>
      )}

      {/* Filter & Drag-and-Drop Hint Toolbar */}
      <Card className="mb-4">
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative w-60">
              <IconSearch
                size={14}
                className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-muted"
              />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={t('Filter student, university…')}
                className="pl-8 h-8 text-xs"
              />
            </div>
            <div className="flex flex-wrap gap-1">
              {(['all', 'fit', 'below', 'incomplete', 'not_run'] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  onClick={() => setFitFilter(f)}
                  className={`px-2.5 py-1 rounded-md text-xs font-medium capitalize cursor-pointer ${
                    fitFilter === f
                      ? 'bg-primary text-white'
                      : 'bg-surface-subtle text-ink-muted hover:text-ink'
                  }`}
                >
                  {f === 'all' ? t('All') : f.replace('_', ' ')}
                </button>
              ))}
            </div>
          </div>
          {viewMode === 'kanban' && canWrite && (
            <span className="text-[11px] text-ink-muted">
              {t('Drag cards across columns to advance stages')}
            </span>
          )}
        </div>
      </Card>

      {apps.length === 0 && !appsQ.isLoading && !appsQ.isError ? (
        <Card>
          <EmptyState
            title={t('No university applications yet')}
            description={t(
              'Shortlist a university program for a student to track deadlines, profile fit, and commissions.',
            )}
          />
        </Card>
      ) : viewMode === 'kanban' ? (
        <div className="flex gap-3 overflow-x-auto pb-3">
          {KANBAN_STATES.map((st, colIdx) => {
            const colApps = apps.filter((a) => a.state === st);
            const nextState = KANBAN_STATES[colIdx + 1];
            const isOver = dragOverCol === st;
            const commTotals = new Map<string, string>();
            for (const a of colApps) {
              const sum = addDecimals(a.service_fee, a.commission_amount);
              if (isPositiveDecimal(sum)) {
                commTotals.set(a.currency, addDecimals(commTotals.get(a.currency) ?? '0', sum));
              }
            }

            return (
              <div
                key={st}
                onDragOver={(e) => {
                  if (!canWrite) return;
                  e.preventDefault();
                  e.dataTransfer.dropEffect = 'move';
                  setDragOverCol(st);
                }}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                    if (dragOverCol === st) setDragOverCol(null);
                  }
                }}
                onDrop={(e) => onDropColumn(e, st)}
                className={`w-[235px] shrink-0 rounded-lg border flex flex-col min-h-[340px] transition-all ${
                  isOver
                    ? 'border-primary bg-primary-soft/50 ring-2 ring-primary/30'
                    : 'border-border bg-surface-subtle/60'
                }`}
              >
                <div className="px-3 py-2.5 border-b border-border bg-surface rounded-t-lg">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-ink">
                      {st.replace('_', ' ')}
                    </span>
                    <Badge tone={colApps.length > 0 ? 'primary' : 'neutral'}>
                      {colApps.length}
                    </Badge>
                  </div>
                  {commTotals.size > 0 && (
                    <div className="mt-1 text-[11px] font-medium tabular-nums text-ink-muted">
                      {Array.from(commTotals.entries())
                        .map(([cur, v]) => formatMoney(toFixedDecimal(v, 2), cur))
                        .join(' · ')}
                    </div>
                  )}
                </div>

                <div className="p-2 space-y-2 flex-1">
                  {colApps.length === 0 ? (
                    <div
                      className={`py-8 text-center text-[11px] rounded border border-dashed ${
                        isOver
                          ? 'border-primary text-primary font-medium'
                          : 'border-transparent text-ink-subtle'
                      }`}
                    >
                      {isOver ? t('Drop here') : '—'}
                    </div>
                  ) : (
                    colApps.map((app) => {
                      const { uni, prog } = programTitle(app.program_id);
                      const isDragging = draggingId === app.id;
                      return (
                        <div
                          key={app.id}
                          draggable={canWrite}
                          onDragStart={(e) => onDragStart(e, app)}
                          onDragEnd={onDragEnd}
                          onClick={() => {
                            setError('');
                            setSelectedId(app.id);
                          }}
                          className={`rounded-md border border-border bg-surface p-2.5 shadow-2xs hover:border-primary/60 cursor-pointer space-y-1.5 transition-all ${
                            isDragging ? 'opacity-40 scale-95 ring-2 ring-primary' : ''
                          }`}
                        >
                          <div className="flex items-start justify-between gap-1">
                            <div className="text-xs font-semibold text-ink truncate">
                              {studentName(app.student_id)}
                            </div>
                            {canWrite && (
                              <IconGripVertical
                                size={14}
                                className="text-ink-subtle shrink-0 cursor-grab active:cursor-grabbing"
                              />
                            )}
                          </div>
                          <div className="text-[11px] font-medium text-primary truncate">{uni}</div>
                          <div className="text-[11px] text-ink-muted truncate">{prog}</div>
                          {(isPositiveDecimal(app.service_fee) ||
                            isPositiveDecimal(app.commission_amount)) && (
                            <div className="text-[11px] font-mono text-ink-muted tabular-nums">
                              {formatMoney(
                                toFixedDecimal(
                                  addDecimals(app.service_fee, app.commission_amount),
                                  2,
                                ),
                                app.currency,
                              )}
                            </div>
                          )}
                          <div className="flex items-center justify-between pt-1.5 border-t border-border">
                            <Badge tone={fitTone(app.fit_status)}>
                              {app.fit_status === 'not_run'
                                ? t('Fit: N/A')
                                : `${app.fit_status} ${Number(app.fit_percent).toFixed(0)}%`}
                            </Badge>
                            {canWrite && nextState && (
                              <button
                                type="button"
                                title={`Move to ${nextState}`}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  patchApp.mutate({ app, body: { state: nextState } });
                                }}
                                className="p-1 rounded hover:bg-surface-subtle text-ink-muted hover:text-primary cursor-pointer"
                              >
                                <IconArrowRight size={13} />
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-surface-subtle/60 text-left text-[11px] uppercase tracking-wider text-ink-muted">
                  <th className="py-2.5 px-4">{t('Student')}</th>
                  <th className="py-2.5 px-4">{t('University & Program')}</th>
                  <th className="py-2.5 px-4">{t('Stage')}</th>
                  <th className="py-2.5 px-4">{t('Profile Fit')}</th>
                  <th className="py-2.5 px-4 text-right">{t('Service Fee')}</th>
                  <th className="py-2.5 px-4 text-right">{t('Commission')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {apps.map((app) => {
                  const { uni, prog } = programTitle(app.program_id);
                  return (
                    <tr
                      key={app.id}
                      onClick={() => {
                        setError('');
                        setSelectedId(app.id);
                      }}
                      className="hover:bg-surface-subtle/50 cursor-pointer"
                    >
                      <td className="py-2.5 px-4 font-medium text-ink">
                        {studentName(app.student_id)}
                      </td>
                      <td className="py-2.5 px-4">
                        <div className="font-medium text-ink">{uni}</div>
                        <div className="text-xs text-ink-muted">{prog}</div>
                      </td>
                      <td className="py-2.5 px-4">
                        <Badge tone="primary">{app.state.replace('_', ' ')}</Badge>
                      </td>
                      <td className="py-2.5 px-4">
                        <Badge tone={fitTone(app.fit_status)}>
                          {app.fit_status === 'not_run'
                            ? '—'
                            : `${app.fit_status.toUpperCase()} (${Number(app.fit_percent).toFixed(0)}%)`}
                        </Badge>
                      </td>
                      <td className="py-2.5 px-4 text-right font-mono text-xs tabular-nums">
                        {formatMoney(app.service_fee, app.currency)}
                      </td>
                      <td className="py-2.5 px-4 text-right font-mono text-xs tabular-nums">
                        {formatMoney(app.commission_amount, app.currency)}{' '}
                        <Badge tone={app.commission_status === 'invoiced' ? 'success' : 'neutral'}>
                          {app.commission_status}
                        </Badge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Create Application Modal */}
      <Modal
        open={createOpen}
        onClose={() => {
          setError('');
          setCreateOpen(false);
        }}
        title={t('New Application')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createApp.mutate();
          }}
          className="space-y-3"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Student')} required>
            <Select value={studentId} onChange={(e) => setStudentId(e.target.value)} required>
              <option value="">—</option>
              {(studentsQ.data ?? []).map((s) => (
                <option key={s.id} value={s.id}>
                  {studentName(s.id)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t('University Program')} required>
            <Select
              className="truncate"
              value={programId}
              onChange={(e) => setProgramId(e.target.value)}
              required
            >
              <option value="">—</option>
              {(progsQ.data ?? []).map((p) => {
                const u = uniById.get(p.university_id);
                return (
                  <option key={p.id} value={p.id}>
                    {u?.name ? `${u.name} — ` : ''}
                    {p.name}
                  </option>
                );
              })}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Target Intake')}>
              <Input value={intake} onChange={(e) => setIntake(e.target.value)} />
            </Field>
            <Field label={t('Deadline')}>
              <Input type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
            </Field>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Field label={t('Service Fee')}>
              <Input value={serviceFee} onChange={(e) => setServiceFee(e.target.value)} />
            </Field>
            <Field label={t('Commission')}>
              <Input value={commissionAmt} onChange={(e) => setCommissionAmt(e.target.value)} />
            </Field>
            <Field label={t('Currency')}>
              <Input value={currency} onChange={(e) => setCurrency(e.target.value)} maxLength={3} />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setError('');
                setCreateOpen(false);
              }}
            >
              {t('Cancel')}
            </Button>
            <Button type="submit" variant="primary" disabled={createApp.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Application Detail Sheet Modal */}
      <Modal
        open={Boolean(selectedId && activeApp)}
        onClose={() => {
          setError('');
          setSelectedId(null);
        }}
        title={
          activeApp
            ? `${studentName(activeApp.student_id)} — ${programTitle(activeApp.program_id).uni}`
            : ''
        }
        size="xl"
      >
        {activeApp && (
          <div className="space-y-4">
            {error && <Alert>{error}</Alert>}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <StatusBar
                steps={KANBAN_STATES.map((s) => ({ id: s, label: s.replace('_', ' ') }))}
                current={activeApp.state}
                dangerStates={['rejected', 'withdrawn']}
              />
              {canWrite && (
                <Select
                  className="w-44"
                  value={activeApp.state}
                  onChange={(e) =>
                    patchApp.mutate({
                      app: activeApp,
                      body: { state: e.target.value as AppState },
                    })
                  }
                >
                  {ALL_STATES.map((s) => (
                    <option key={s} value={s}>
                      {s.replace('_', ' ')}
                    </option>
                  ))}
                </Select>
              )}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {/* Transparent Profile Fit Card */}
              <div className="rounded-lg border border-border bg-surface-subtle/50 p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="text-sm font-semibold text-ink">{t('Profile Fit Screening')}</div>
                  <Badge tone={fitTone(activeApp.fit_status)}>
                    {activeApp.fit_status === 'not_run'
                      ? t('Not Run')
                      : `${activeApp.fit_status.toUpperCase()} · ${Number(activeApp.fit_percent).toFixed(0)}%`}
                  </Badge>
                </div>

                <label className="flex items-start gap-2 text-xs text-ink cursor-pointer">
                  <input
                    type="checkbox"
                    checked={activeApp.manual_requirements_confirmed}
                    disabled={!canWrite}
                    onChange={(e) =>
                      patchApp.mutate({
                        app: activeApp,
                        body: { manual_requirements_confirmed: e.target.checked },
                      })
                    }
                    className="mt-0.5 accent-primary"
                  />
                  <span>
                    {t(
                      'I have manually verified official university admission requirements for this intake.',
                    )}
                  </span>
                </label>

                {canWrite && (
                  <Button
                    variant="primary"
                    size="sm"
                    disabled={!activeApp.manual_requirements_confirmed || calculateFit.isPending}
                    onClick={() => {
                      setError('');
                      calculateFit.mutate(activeApp.id);
                    }}
                  >
                    <IconCalculator size={15} />
                    {t('Calculate Fit %')}
                  </Button>
                )}

                {activeApp.fit_detail && (
                  <pre className="whitespace-pre-wrap rounded border border-border bg-surface p-2.5 text-[11px] font-mono text-ink">
                    {activeApp.fit_detail}
                  </pre>
                )}
              </div>

              {/* Agency Fees & University Commission Card */}
              <div className="rounded-lg border border-border bg-surface-subtle/50 p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="text-sm font-semibold text-ink">
                    {t('Fees & University Commission')}
                  </div>
                  <Badge
                    tone={
                      activeApp.commission_status === 'paid' ||
                      activeApp.commission_status === 'invoiced'
                        ? 'success'
                        : 'neutral'
                    }
                  >
                    {activeApp.commission_status}
                  </Badge>
                </div>
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div>
                    <div className="text-ink-muted">{t('Agency Service Fee')}</div>
                    <div className="text-base font-mono font-semibold text-ink tabular-nums">
                      {formatMoney(activeApp.service_fee, activeApp.currency)}
                    </div>
                  </div>
                  <div>
                    <div className="text-ink-muted">{t('University Commission')}</div>
                    <div className="text-base font-mono font-semibold text-ink tabular-nums">
                      {formatMoney(activeApp.commission_amount, activeApp.currency)}
                    </div>
                  </div>
                </div>
                {canInvoice && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {isPositiveDecimal(activeApp.service_fee) && (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={billApplication.isPending}
                        onClick={() => {
                          setError('');
                          billApplication.mutate({
                            appId: activeApp.id,
                            billType: 'service_fee',
                          });
                        }}
                      >
                        <IconFileInvoice size={14} />
                        {t('Invoice Service Fee')}
                      </Button>
                    )}
                    {isPositiveDecimal(activeApp.commission_amount) && (
                      <Button
                        size="sm"
                        variant="primary"
                        disabled={billApplication.isPending}
                        onClick={() => {
                          setError('');
                          billApplication.mutate({
                            appId: activeApp.id,
                            billType: 'commission',
                          });
                        }}
                      >
                        <IconFileInvoice size={14} />
                        {t('Invoice Commission')}
                      </Button>
                    )}
                  </div>
                )}
              </div>
            </div>

            <DocumentChatter
              resourceType="application"
              resourceId={activeApp.id}
              permissions={permissions}
              canWrite={canWrite}
            />
          </div>
        )}
      </Modal>
    </div>
  );
}
