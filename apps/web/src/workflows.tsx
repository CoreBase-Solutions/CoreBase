import { Localized, useLanguage } from './language';
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import type { DataRow } from './api';

const label = (value: unknown) => String(value ?? '—').replaceAll('_', ' ');
const date = (value: unknown, language: string) =>
  value ? new Date(String(value)).toLocaleString(language) : '—';

export function WorkSummary({
  module,
  records,
  onOpen,
  completeGroups,
}: {
  module: string;
  records: Record<string, DataRow[]>;
  onOpen: (section: string, row: DataRow) => void;
  completeGroups?: { label: string; count: number }[];
}) {
  const { t } = useLanguage();
  const deals = records['Deals / Pipeline'];
  const tickets = records.Tickets;
  const section = module === 'crm' ? 'Deals / Pipeline' : 'Tickets';
  const source = module === 'crm' ? deals : tickets;
  if (!source)
    return (
      <p className="muted">{t('Open an available module to start working with your records.')}</p>
    );
  const active = source.filter(
    (r) => !['won', 'lost', 'resolved', 'closed', 'cancelled'].includes(String(r.status)),
  );
  const groups = completeGroups
    ? completeGroups.map((row) => [row.label, row.count] as const)
    : Object.entries(
        active.reduce<Record<string, number>>((all, row) => {
          const key = String(module === 'crm' ? row.stage : row.status);
          all[key] = (all[key] ?? 0) + 1;
          return all;
        }, {}),
      );
  return (
    <div className="work-summary">
      <p className="muted">
        {completeGroups ? completeGroups.reduce((sum, row) => sum + row.count, 0) : active.length}{' '}
        {t('active ')}
        {module === 'crm' ? t('deals') : t('tickets')}{' '}
        {completeGroups ? t('across all records') : t('in the loaded records')}
      </p>
      {groups.map(([name, count]) => (
        <div className="work-count" key={name}>
          <span>{t(label(name))}</span>
          <meter min={0} max={Math.max(1, ...groups.map(([, value]) => value))} value={count} />
          <strong>{count}</strong>
        </div>
      ))}
      <div className="work-list">
        {active.slice(0, 4).map((row) => (
          <button className="work-item" key={String(row.id)} onClick={() => onOpen(section, row)}>
            <span>{String(row.title)}</span>
            <span className="muted">{t(label(row.priority ?? row.stage))}</span>
          </button>
        ))}
      </div>
      {!active.length && !groups.length && (
        <p>{t('No active work here yet. Create a record from Quick Actions to get started.')}</p>
      )}
    </div>
  );
}

export function RecordWorkspace({
  section,
  initial,
  permissions,
  userId,
  onChanged,
}: {
  section: string;
  initial: DataRow;
  permissions: string[];
  userId: string;
  onChanged: () => void;
}) {
  const { t, language } = useLanguage();
  const ticket = section === 'Tickets';
  const deal = section === 'Deals / Pipeline';
  const subject = deal ? 'deal' : 'contact';
  const base = ticket
    ? `/helpdesk/tickets/${initial.id}`
    : `/crm/${deal ? 'deals' : 'contacts'}/${initial.id}`;
  const [record, setRecord] = useState(initial);
  const [history, setHistory] = useState<DataRow[]>([]);
  const [cycles, setCycles] = useState<DataRow[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const can = (name: string) => permissions.includes(name);
  const canReadHistory = ticket || can('corebase.crm.activity.read');
  const historyPath = ticket
    ? `${base}/messages`
    : `/crm/activities?subject_type=${subject}&subject_id=${initial.id}&limit=50`;
  async function reload() {
    const [detail, entries, resolved] = await Promise.all([
      api<DataRow>(base),
      canReadHistory ? api<DataRow[]>(historyPath) : Promise.resolve([]),
      ticket ? api<DataRow[]>(`${base}/resolution-cycles`) : Promise.resolve([]),
    ]);
    setRecord(detail);
    setHistory(entries);
    setCycles(resolved);
  }
  useEffect(() => {
    let active = true;
    Promise.all([
      api<DataRow>(base),
      canReadHistory ? api<DataRow[]>(historyPath) : Promise.resolve([]),
      ticket ? api<DataRow[]>(`${base}/resolution-cycles`) : Promise.resolve([]),
    ])
      .then(([detail, entries, resolved]) => {
        if (active) {
          setRecord(detail);
          setHistory(entries);
          setCycles(resolved);
        }
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not load record');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [base, historyPath, canReadHistory, ticket]);

  async function submit(
    e: FormEvent<HTMLFormElement>,
    kind: 'stage' | 'close' | 'transition' | 'message' | 'edit' | 'assign' | 'reopen',
  ) {
    e.preventDefault();
    const form = e.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    setBusy(true);
    setError('');
    setNotice('');
    try {
      if (kind === 'edit') await api(base, values, undefined, 'PATCH');
      else if (kind === 'assign')
        await api(`${base}/assign`, {
          assigned_team_id: record.assigned_team_id,
          assigned_user_id: userId,
        });
      else if (kind === 'message') {
        await api(
          ticket ? `${base}/messages` : '/crm/activities',
          ticket
            ? values
            : {
                ...values,
                subject_type: subject,
                subject_id: initial.id,
                subject_title: String(record.title ?? record.display_name),
              },
        );
        form.reset();
      } else await api(`${base}/${kind}`, values);
      if (kind === 'transition' || kind === 'reopen') setTarget('');
      await reload();
      onChanged();
      setNotice('Saved.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save');
    } finally {
      setBusy(false);
    }
  }
  const transitions: Record<string, string[]> = {
    open: ['in_progress', 'resolved', 'closed', 'cancelled'],
    in_progress: ['pending_requester', 'resolved', 'cancelled'],
    pending_requester: ['in_progress', 'cancelled'],
    resolved: ['closed'],
  };
  const [target, setTarget] = useState('');
  const next = transitions[String(record.status)] ?? [];
  const active = ticket
    ? ['open', 'in_progress', 'pending_requester'].includes(String(record.status))
    : record.status === 'open';
  return (
    <div className="record-workspace">
      {loading && <p role="status">{t('Loading details…')}</p>}
      {error && (
        <p className="form-error" role="alert">
          {t(error)}
        </p>
      )}
      {notice && <p role="status">{t(notice)}</p>}
      <div className="record-badges">
        <span className="badge">
          {t(label(record.status ?? (record.deactivated ? 'Inactive' : 'Active')))}
        </span>
        {record.priority && (
          <span className="badge">
            {t(label(record.priority))}
            {' ' + t('priority')}
          </span>
        )}
        {record.stage && <span className="badge">{t(label(record.stage))}</span>}
      </div>
      <dl className="details">
        {['ticket_number', 'description', 'expected_value', 'currency', 'created_at']
          .filter((k) => record[k] !== null && record[k] !== undefined)
          .map((k) => (
            <div key={k}>
              <dt>{t(label(k))}</dt>
              <dd>{k.endsWith('_at') ? date(record[k], language) : String(record[k])}</dd>
            </div>
          ))}
      </dl>
      <fieldset disabled={busy || loading} className="workflow-controls">
        {ticket && active && can('corebase.helpdesk.ticket.write') && (
          <details>
            <summary>{t('Edit ticket')}</summary>
            <form onSubmit={(e) => void submit(e, 'edit')}>
              <label>
                <Localized text={'Title'} />
                <input name="title" defaultValue={String(record.title)} required maxLength={255} />
              </label>
              <label>
                <Localized text={'Description'} />
                <textarea
                  name="description"
                  defaultValue={String(record.description ?? '')}
                  required
                  rows={4}
                />
              </label>
              <label>
                <Localized text={'Priority'} />
                <select name="priority" defaultValue={String(record.priority)}>
                  {['low', 'medium', 'high', 'urgent'].map((p) => (
                    <option key={p} value={p}>
                      {t(p)}
                    </option>
                  ))}
                </select>
              </label>
              <button className="primary">{t('Save changes')}</button>
            </form>
          </details>
        )}
        {ticket && active && can('corebase.helpdesk.assignment.write') && (
          <form onSubmit={(e) => void submit(e, 'assign')}>
            <button className="secondary" disabled={record.assigned_user_id === userId}>
              {record.assigned_user_id === userId
                ? t('Assigned to you')
                : record.assigned_user_id
                  ? t('Reassign to me')
                  : t('Assign to me')}
            </button>
          </form>
        )}
        {deal && active && can('corebase.crm.deal.manage') && (
          <>
            <form onSubmit={(e) => void submit(e, 'stage')} className="inline-form">
              <label>
                <Localized text="Deal stage" />
                <input
                  name="stage"
                  defaultValue={String(record.stage)}
                  required
                  maxLength={50}
                  list="deal-stages"
                />
              </label>
              <datalist id="deal-stages">
                {['new', 'qualified', 'proposal', 'negotiation'].map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
              <button className="secondary">
                <Localized text="Update stage" />
              </button>
            </form>
            <form onSubmit={(e) => void submit(e, 'close')} className="inline-form">
              <label>
                <Localized text="Close deal" />
                <select name="outcome">
                  <option value="won">
                    <Localized text="Won" />
                  </option>
                  <option value="lost">
                    <Localized text="Lost" />
                  </option>
                </select>
              </label>
              <button className="primary">
                <Localized text="Confirm outcome" />
              </button>
            </form>
          </>
        )}
        {ticket && next.length > 0 && can('corebase.helpdesk.transition.write') && (
          <form onSubmit={(e) => void submit(e, 'transition')}>
            <label>
              {t('Move ticket to')}
              <select
                name="to_status"
                required
                value={next.includes(target) ? target : ''}
                onChange={(e) => setTarget(e.target.value)}
              >
                <option value="">{t('Choose next status')}</option>
                {next.map((s) => (
                  <option key={s} value={s}>
                    {t(label(s))}
                  </option>
                ))}
              </select>
            </label>
            {target === 'resolved' && (
              <label>
                {t('Resolution summary')}
                <textarea name="resolution_summary" required rows={3} />
              </label>
            )}
            {target === 'cancelled' && (
              <label>
                {t('Cancellation reason')}
                <textarea name="cancel_reason" required rows={3} />
              </label>
            )}
            <button className="primary">{t('Update status')}</button>
          </form>
        )}
        {ticket && record.status === 'resolved' && can('corebase.helpdesk.transition.write') && (
          <form onSubmit={(e) => void submit(e, 'reopen')}>
            <label>
              {t('Reason to reopen')}
              <textarea name="reason" required maxLength={255} rows={2} />
            </label>
            <button className="secondary">{t('Reopen ticket')}</button>
          </form>
        )}
        {ticket && cycles.some((cycle) => cycle.resolved_at) && (
          <section>
            <h3>{t('Resolution history')}</h3>
            <div className="record-timeline">
              {cycles
                .filter((cycle) => cycle.resolved_at)
                .map((cycle) => (
                  <article key={String(cycle.id)}>
                    <strong>
                      {t('Resolved') + ' '}
                      {date(cycle.resolved_at, language)}
                    </strong>
                    <p>{String(cycle.resolution_summary ?? '')}</p>
                  </article>
                ))}
            </div>
          </section>
        )}
        <h3>{ticket ? t('Conversation') : t('Activity history')}</h3>
        {canReadHistory ? (
          <div className="record-timeline">
            {history.map((entry) => (
              <article key={String(entry.id)}>
                <div>
                  <strong>{t(label(entry.message_type ?? entry.kind))}</strong>
                  <time>{date(entry.created_at, language)}</time>
                </div>
                <p>{String(entry.body ?? '')}</p>
              </article>
            ))}
            {!loading && !history.length && (
              <p className="muted">
                {ticket
                  ? t('No messages yet. Add a reply to record the conversation.')
                  : t('No activity yet. Log a call, meeting or note below.')}
              </p>
            )}
          </div>
        ) : (
          <p className="muted">{t('Activity history is not available for your role.')}</p>
        )}
        {((ticket &&
          active &&
          (can('corebase.helpdesk.message.write') || can('corebase.helpdesk.note.write'))) ||
          (!ticket && can('corebase.crm.activity.manage'))) && (
          <form onSubmit={(e) => void submit(e, 'message')}>
            <label>
              {ticket ? t('Message type') : t('Activity type')}
              <select name={ticket ? 'message_type' : 'kind'}>
                {ticket ? (
                  <>
                    {can('corebase.helpdesk.message.write') && (
                      <option value="agent-reply">{t('Public reply')}</option>
                    )}
                    {can('corebase.helpdesk.note.write') && (
                      <option value="internal-note">{t('Internal note')}</option>
                    )}
                  </>
                ) : (
                  <>
                    <option value="note">{t('Note')}</option>
                    <option value="call">{t('Call')}</option>
                    <option value="meeting">{t('Meeting')}</option>
                  </>
                )}
              </select>
            </label>
            {ticket && (
              <small>
                {t('Replies are recorded here. Email and notification delivery are not connected.')}
              </small>
            )}
            <label>
              {ticket ? t('Message') : t('Activity notes')}
              <textarea name="body" required maxLength={ticket ? undefined : 5000} rows={4} />
            </label>
            <button className="primary">
              {busy ? t('Saving…') : ticket ? t('Add message') : t('Log activity')}
            </button>
          </form>
        )}
      </fieldset>
      <details className="technical-details">
        <summary>{t('Record references')}</summary>
        <dl className="details">
          {Object.entries(record)
            .filter(([k]) => k === 'id' || k.endsWith('_id'))
            .map(([k, v]) => (
              <div key={k}>
                <dt>{t(label(k))}</dt>
                <dd>{String(v ?? '—')}</dd>
              </div>
            ))}
        </dl>
      </details>
    </div>
  );
}
