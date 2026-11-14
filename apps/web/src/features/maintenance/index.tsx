import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError } from '../../api';
import { Panel, WorkspaceHeader } from '../../components';
import { useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';

type Equipment = { id: string; name: string; location: string; archived_at: string | null };
type EquipmentState = 'active' | 'archived' | 'all';
type ScheduleFilters = {
  query: string;
  from: string;
  to: string;
  priority: string;
  workType: string;
  offset: number;
};
const emptyScheduleFilters: ScheduleFilters = {
  query: '',
  from: '',
  to: '',
  priority: '',
  workType: '',
  offset: 0,
};
type Status = 'reported' | 'in_progress' | 'repaired' | 'cancelled';
type WorkType = 'corrective' | 'preventive';
type Repair = {
  id: string;
  title: string;
  notes: string;
  equipment_id: string;
  equipment_name: string;
  status: Status;
  status_version: number;
  priority: 'normal' | 'urgent';
  created_at: string;
  scheduled_on: string | null;
  maintenance_type: WorkType;
};
const calendarDate = (date: string, language: string) =>
  new Date(`${date}T00:00:00Z`).toLocaleDateString(language, { timeZone: 'UTC' });
const statuses: Record<Status, string> = {
  reported: 'Reported',
  in_progress: 'In progress',
  repaired: 'Repaired',
  cancelled: 'Cancelled',
};
const workTypes: Record<WorkType, string> = {
  corrective: 'Repair',
  preventive: 'Preventive maintenance',
};
const plannedStatuses: Record<Status, string> = {
  reported: 'Scheduled',
  in_progress: 'In progress',
  repaired: 'Completed',
  cancelled: 'Cancelled',
};
const queueStatuses: Record<Status, string> = {
  reported: 'Not started',
  in_progress: 'In progress',
  repaired: 'Finished',
  cancelled: 'Cancelled',
};
const statusLabel = (row: Repair) =>
  (row.maintenance_type === 'preventive' ? plannedStatuses : statuses)[row.status];
const nextStatus = {
  reported: 'in_progress',
  in_progress: 'repaired',
  repaired: 'in_progress',
} as const;
const statusActions = {
  reported: 'Start repair',
  in_progress: 'Mark repaired',
  repaired: 'Reopen repair',
} as const;
const plannedActions: Record<Exclude<Status, 'cancelled'>, string> = {
  reported: 'Start work',
  in_progress: 'Mark complete',
  repaired: 'Reopen work',
};
const failure = (error: unknown) =>
  error instanceof Error ? error.message : 'Could not load maintenance records.';

function useRead<T>(path: string) {
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState<{ key: string; data?: T; error?: string }>();
  const key = `${path}:${version}`;
  useEffect(() => {
    let active = true;
    api<T>(path)
      .then((data) => {
        if (active) setResult({ key, data });
      })
      .catch((error) => {
        if (active) setResult({ key, error: failure(error) });
      });
    return () => {
      active = false;
    };
  }, [key, path]);
  return {
    current: result?.key === key ? result : undefined,
    refresh: () => setVersion((n) => n + 1),
  };
}

function PageButtons({
  offset,
  more,
  change,
}: {
  offset: number;
  more: boolean;
  change: (offset: number) => void;
}) {
  const { t } = useLanguage();
  if (!offset && !more) return null;
  return (
    <nav className="pagination" aria-label={t('Pages')}>
      <button type="button" disabled={!offset} onClick={() => change(offset - 25)}>
        {t('Previous page')}
      </button>
      <button type="button" disabled={!more} onClick={() => change(offset + 25)}>
        {t('Next page')}
      </button>
    </nav>
  );
}

export default function MaintenanceWorkspace({
  permissions,
  section,
  recordId,
  navigate,
}: {
  permissions: string[];
  section: string;
  recordId?: string;
  navigate: (section: string, id?: string) => void;
}) {
  const { t } = useLanguage();
  const canRead = permissions.includes('corebase.maintenance.read');
  const canManage = permissions.includes('corebase.maintenance.manage');
  const equipment = section === 'Equipment';
  const [equipmentState, setEquipmentState] = useState<EquipmentState>('active');
  const schedule = section === 'Schedule';
  const [scheduleFilters, setScheduleFilters] = useState(emptyScheduleFilters);
  const tab = equipment ? 'Equipment' : schedule ? 'Schedule' : 'Repair requests';
  return (
    <div className="maintenance-workspace">
      <WorkspaceHeader module="maintenance" title="Maintenance">
        <nav className="tabs" aria-label={t('Maintenance sections')}>
          {['Repair requests', 'Schedule', 'Equipment'].map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={tab === name}
              className={tab === name ? 'active' : ''}
              onClick={() => navigate(name)}
            >
              {t(name === 'Repair requests' ? 'Maintenance requests' : name)}
            </button>
          ))}
        </nav>
      </WorkspaceHeader>
      {!canRead ? (
        <p>{t('Your role does not include access to this section.')}</p>
      ) : recordId === 'new' || (recordId === 'plan' && !equipment) ? (
        canManage ? (
          <CreateForm
            key={recordId}
            equipment={equipment}
            workType={recordId === 'plan' ? 'preventive' : 'corrective'}
            onCancel={() => navigate(tab)}
            onSaved={(id) => navigate(tab, equipment ? undefined : id)}
          />
        ) : (
          <p>{t('Your role does not include access to this action.')}</p>
        )
      ) : recordId && equipment ? (
        <EquipmentHistory
          key={recordId}
          id={recordId}
          canManage={canManage}
          back={() => navigate(tab)}
          openRepair={(id) => navigate('Repair requests', id)}
        />
      ) : recordId ? (
        <RepairDetail
          key={recordId}
          id={recordId}
          canManage={canManage}
          back={() => navigate(tab)}
          openEquipment={(id) => navigate('Equipment', id)}
          fromSchedule={schedule}
        />
      ) : (
        <MaintenanceList
          key={tab}
          equipment={equipment}
          equipmentState={equipmentState}
          changeEquipmentState={setEquipmentState}
          scheduledOnly={schedule}
          scheduleFilters={schedule ? scheduleFilters : undefined}
          setScheduleFilters={schedule ? setScheduleFilters : undefined}
          canManage={canManage}
          create={(type) => navigate(tab, type === 'preventive' ? 'plan' : 'new')}
          open={(id) => navigate(tab, id)}
        />
      )}
    </div>
  );
}

function EquipmentHistory({
  id,
  canManage,
  back,
  openRepair,
}: {
  id: string;
  canManage: boolean;
  back: () => void;
  openRepair: (id: string) => void;
}) {
  const { t } = useLanguage();
  const path = `/maintenance/equipment/${encodeURIComponent(id)}`;
  const { current, refresh } = useRead<Equipment>(path);
  const [reporting, setReporting] = useState<WorkType | null>(null);
  const [editing, setEditing] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [archiveError, setArchiveError] = useState('');
  const equipment = current?.data;
  async function setArchived(archived: boolean) {
    if (archiving) return;
    setArchiving(true);
    setArchiveError('');
    try {
      await api(`${path}/archive`, { archived }, undefined, 'PATCH');
      setConfirmArchive(false);
    } catch (error) {
      setArchiveError(failure(error));
    } finally {
      setArchiving(false);
      refresh();
    }
  }
  function closeEdit() {
    setEditing(false);
    refresh();
  }
  if (editing && equipment && !equipment.archived_at && canManage) {
    return (
      <CreateForm equipment editingEquipment={equipment} onCancel={closeEdit} onSaved={closeEdit} />
    );
  }
  return (
    <>
      <Panel title="Equipment">
        <button type="button" onClick={back}>
          {t('Back to equipment')}
        </button>
        {!current ? (
          <p role="status">{t('Loading…')}</p>
        ) : current.error ? (
          <p role="alert">
            {t(current.error)}{' '}
            <button type="button" onClick={refresh}>
              {t('Try again')}
            </button>
          </p>
        ) : (
          equipment && (
            <>
              <h3>{equipment.name}</h3>
              {equipment.location && (
                <p>
                  {t('Location')} · {equipment.location}
                </p>
              )}
              {equipment.archived_at && (
                <p>{t('Archived equipment. Restore it to add maintenance work.')}</p>
              )}
              {archiveError && <p role="alert">{t(archiveError)}</p>}
              {canManage &&
                !reporting &&
                (equipment.archived_at ? (
                  <button
                    type="button"
                    disabled={archiving}
                    onClick={() => void setArchived(false)}
                  >
                    {t('Restore equipment')}
                  </button>
                ) : confirmArchive ? (
                  <div className="quick-actions">
                    <p>{t('Archive this equipment and keep its history?')}</p>
                    <button
                      type="button"
                      disabled={archiving}
                      onClick={() => void setArchived(true)}
                    >
                      {t('Confirm archive')}
                    </button>
                    <button
                      type="button"
                      disabled={archiving}
                      onClick={() => setConfirmArchive(false)}
                    >
                      {t('Cancel')}
                    </button>
                  </div>
                ) : (
                  <div className="quick-actions">
                    <button type="button" onClick={() => setEditing(true)}>
                      {t('Edit equipment')}
                    </button>
                    <button type="button" onClick={() => setConfirmArchive(true)}>
                      {t('Archive equipment')}
                    </button>
                  </div>
                ))}
            </>
          )
        )}
      </Panel>
      {equipment &&
        (reporting ? (
          <CreateForm
            equipment={false}
            workType={reporting}
            selectedEquipment={equipment}
            onCancel={() => setReporting(null)}
            onSaved={openRepair}
          />
        ) : (
          <MaintenanceList
            equipment={false}
            equipmentId={equipment.id}
            canManage={canManage && !equipment.archived_at}
            create={setReporting}
            open={openRepair}
          />
        ))}
    </>
  );
}

function MaintenanceList({
  equipment,
  equipmentId,
  equipmentState = 'active',
  changeEquipmentState,
  scheduledOnly = false,
  scheduleFilters,
  setScheduleFilters,
  canManage,
  create,
  open,
}: {
  equipment: boolean;
  equipmentId?: string;
  equipmentState?: EquipmentState;
  changeEquipmentState?: (value: EquipmentState) => void;
  scheduledOnly?: boolean;
  scheduleFilters?: ScheduleFilters;
  setScheduleFilters?: (filters: ScheduleFilters) => void;
  canManage: boolean;
  create: (type: WorkType) => void;
  open: (id: string) => void;
}) {
  const { t, language } = useLanguage();
  const [localFilters, setLocalFilters] = useState(emptyScheduleFilters);
  const filters = scheduleFilters ?? localFilters;
  const { query, from: scheduledFrom, to: scheduledBy, priority, workType, offset } = filters;
  const setFilters = setScheduleFilters ?? setLocalFilters;
  const [status, setStatus] = useState('');
  const [draft, setDraft] = useState({ query, from: scheduledFrom, to: scheduledBy });
  const [dateError, setDateError] = useState(false);
  const setOffset = (next: number) => setFilters({ ...filters, offset: next });
  const params = new URLSearchParams({ q: query, limit: '26', offset: String(offset) });
  if (equipment) params.set('state', equipmentState);
  if (status) params.set('status', status);
  if (priority) params.set('priority', priority);
  if (workType) params.set('maintenance_type', workType);
  if (scheduledBy) params.set('scheduled_by', scheduledBy);
  if (scheduledFrom) params.set('scheduled_from', scheduledFrom);
  if (scheduledOnly) params.set('scheduled_only', 'true');
  if (equipmentId) params.set('equipment_id', equipmentId);
  const { current, refresh } = useRead<(Equipment | Repair)[]>(
    `/maintenance/${equipment ? 'equipment' : 'requests'}?${params}`,
  );
  const rows = current?.data ?? [];
  const heading = equipmentId
    ? 'Maintenance history'
    : equipment
      ? 'Equipment'
      : scheduledOnly
        ? 'Maintenance schedule'
        : 'Maintenance requests';
  return (
    <Panel title={heading}>
      {!equipmentId && (
        <p>
          {t(
            equipment
              ? 'Add machines and tools you want to track.'
              : scheduledOnly
                ? 'See dated repairs and preventive work in the order they are scheduled.'
                : 'Report a problem or plan work to keep equipment running.',
          )}
        </p>
      )}
      {canManage && (
        <div className="quick-actions">
          {!scheduledOnly && (
            <button type="button" className="primary" onClick={() => create('corrective')}>
              {t(equipment ? 'Add equipment' : 'Report a problem')}
            </button>
          )}
          {!equipment && (
            <button
              type="button"
              className={scheduledOnly ? 'primary' : undefined}
              onClick={() => create('preventive')}
            >
              {t('Plan maintenance')}
            </button>
          )}
        </div>
      )}
      <form
        className="inline-form"
        onSubmit={(event) => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          const from = String(fields.get('scheduled_from') ?? '');
          const to = String(fields.get('scheduled_by') ?? '');
          if (from && to && from > to) {
            setDateError(true);
            return;
          }
          setDateError(false);
          setFilters({
            ...filters,
            query: String(fields.get('q') ?? '').trim(),
            from,
            to,
            offset: 0,
          });
          refresh();
        }}
        onReset={() => {
          setDraft({ query: '', from: '', to: '' });
          setFilters(emptyScheduleFilters);
          setDateError(false);
        }}
      >
        <label>
          {t(equipment ? 'Find equipment by name or location' : 'Search maintenance requests')}
          <input
            name="q"
            maxLength={equipment ? 120 : 160}
            value={draft.query}
            onChange={(event) => setDraft({ ...draft, query: event.target.value })}
          />
        </label>
        {equipment && changeEquipmentState && (
          <label>
            {t('Equipment status')}
            <select
              aria-label={t('Equipment status')}
              value={equipmentState}
              onChange={(event) => {
                changeEquipmentState(event.target.value as EquipmentState);
                setOffset(0);
              }}
            >
              <option value="active">{t('Active')}</option>
              <option value="archived">{t('Archived')}</option>
              <option value="all">{t('All equipment')}</option>
            </select>
          </label>
        )}
        {!equipment && !scheduledOnly && (
          <label>
            {t('Status')}
            <select
              aria-label={t('Status')}
              value={status}
              onChange={(event) => {
                setStatus(event.target.value);
                setOffset(0);
              }}
            >
              <option value="">{t('All statuses')}</option>
              {Object.entries(queueStatuses).map(([key, value]) => (
                <option key={key} value={key}>
                  {t(value)}
                </option>
              ))}
            </select>
          </label>
        )}
        {!equipment && (
          <label>
            {t('Work type')}
            <select
              aria-label={t('Work type')}
              value={workType}
              onChange={(event) => {
                setFilters({ ...filters, workType: event.target.value, offset: 0 });
              }}
            >
              <option value="">{t('All work types')}</option>
              {Object.entries(workTypes).map(([key, value]) => (
                <option key={key} value={key}>
                  {t(value)}
                </option>
              ))}
            </select>
          </label>
        )}
        {!equipment && (
          <label>
            {t('Priority')}
            <select
              aria-label={t('Priority')}
              value={priority}
              onChange={(event) => {
                setFilters({ ...filters, priority: event.target.value, offset: 0 });
              }}
            >
              <option value="">{t('All priorities')}</option>
              <option value="normal">{t('Normal')}</option>
              <option value="urgent">{t('Urgent')}</option>
            </select>
          </label>
        )}
        {scheduledOnly && (
          <label>
            {t('From date')}
            <input
              name="scheduled_from"
              type="date"
              max="9999-12-31"
              value={draft.from}
              onChange={(event) => setDraft({ ...draft, from: event.target.value })}
            />
          </label>
        )}
        {!equipment && !equipmentId && (
          <label>
            {t(scheduledOnly ? 'To date' : 'Open work scheduled by')}
            <input
              name="scheduled_by"
              type="date"
              max="9999-12-31"
              value={draft.to}
              onChange={(event) => setDraft({ ...draft, to: event.target.value })}
            />
          </label>
        )}
        <button className="secondary">{t('Search')}</button>
        {scheduledOnly &&
          (query || scheduledFrom || scheduledBy || workType || priority || dateError) && (
            <button type="reset" className="text-button">
              {t('Clear filters')}
            </button>
          )}
      </form>
      {dateError && <p role="alert">{t('The start date must be on or before the end date.')}</p>}
      {!current ? (
        <p role="status">{t('Loading…')}</p>
      ) : current.error ? (
        <p role="alert">
          {t(current.error)} <button onClick={refresh}>{t('Try again')}</button>
        </p>
      ) : rows.length ? (
        <TableScroll label={t(heading)}>
          <table>
            <thead>
              <tr>
                <th>{t(equipment ? 'Name' : 'Work')}</th>
                {!equipmentId && <th>{t(equipment ? 'Location' : 'Equipment')}</th>}
                {equipmentId && <th>{t('Date')}</th>}
                {!equipment && <th>{t('Status')}</th>}
                {!equipment && !equipmentId && <th>{t('Scheduled date')}</th>}
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, 25).map((row) =>
                'equipment_id' in row ? (
                  <tr key={row.id}>
                    <td>
                      <button onClick={() => open(row.id)}>{row.title}</button>
                      {row.maintenance_type === 'preventive' && (
                        <small className="muted"> · {t(workTypes.preventive)}</small>
                      )}
                      {row.priority === 'urgent' && <span className="badge"> {t('Urgent')}</span>}
                    </td>
                    {!equipmentId && <td>{row.equipment_name}</td>}
                    {equipmentId && (
                      <td>{new Date(row.created_at).toLocaleDateString(language)}</td>
                    )}
                    <td>{t(statusLabel(row))}</td>
                    {!equipmentId && (
                      <td>{row.scheduled_on ? calendarDate(row.scheduled_on, language) : '—'}</td>
                    )}
                  </tr>
                ) : (
                  <tr key={row.id}>
                    <td>
                      <button type="button" onClick={() => open(row.id)}>
                        {row.name}
                      </button>
                      {row.archived_at && <small className="muted"> · {t('Archived')}</small>}
                    </td>
                    <td>{row.location || '—'}</td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </TableScroll>
      ) : (
        <p>
          {t(
            scheduledOnly && !query && !scheduledFrom && !scheduledBy && !workType && !priority
              ? 'No open work is scheduled.'
              : 'No matching records.',
          )}
        </p>
      )}
      {current?.data && <PageButtons offset={offset} more={rows.length > 25} change={setOffset} />}
    </Panel>
  );
}

function EquipmentChoice() {
  const { t } = useLanguage();
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Equipment>();
  const params = new URLSearchParams({ q, limit: '26', offset: String(offset) });
  const { current, refresh } = useRead<Equipment[]>(`/maintenance/equipment?${params}`);
  if (selected)
    return (
      <p>
        <input type="hidden" name="equipment_id" value={selected.id} />
        {t('Equipment')} · <strong>{selected.name}</strong>{' '}
        <button type="button" onClick={() => setSelected(undefined)}>
          {t('Change equipment')}
        </button>
      </p>
    );
  const rows = current?.data ?? [];
  return (
    <>
      <label>
        {t('Find equipment')}
        <input
          value={q}
          maxLength={120}
          onChange={(event) => {
            setQ(event.target.value);
            setOffset(0);
          }}
        />
      </label>
      {!current ? (
        <p role="status">{t('Loading…')}</p>
      ) : current.error ? (
        <p role="alert">
          {t(current.error)}{' '}
          <button type="button" onClick={refresh}>
            {t('Try again')}
          </button>
        </p>
      ) : rows.length ? (
        <label>
          {t('Equipment')}
          <select
            aria-label={t('Equipment')}
            value=""
            onChange={(event) => setSelected(rows.find((row) => row.id === event.target.value))}
          >
            <option value="">{t('Choose equipment')}</option>
            {rows.slice(0, 25).map((row) => (
              <option key={row.id} value={row.id}>
                {row.name}
                {row.location ? ` · ${row.location}` : ''}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <p>{t('No equipment found. Add equipment first.')}</p>
      )}
      {current?.data && <PageButtons offset={offset} more={rows.length > 25} change={setOffset} />}
    </>
  );
}

function CreateForm({
  equipment,
  workType = 'corrective',
  editingEquipment,
  selectedEquipment,
  onCancel,
  onSaved,
}: {
  equipment: boolean;
  workType?: WorkType;
  editingEquipment?: Equipment;
  selectedEquipment?: Equipment;
  onCancel: () => void;
  onSaved: (id: string) => void;
}) {
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef<
    { key: string; body: Record<string, FormDataEntryValue | null> } | undefined
  >(undefined);
  const submitting = useRef(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    const body =
      pending.current?.body ??
      (equipment
        ? fields
        : {
            ...fields,
            maintenance_type: workType,
            scheduled_on: fields.scheduled_on || null,
          });
    if (!equipment && !body.equipment_id) {
      setError(t('Choose equipment'));
      return;
    }
    if (!editingEquipment) pending.current ??= { key: crypto.randomUUID(), body };
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      const row = editingEquipment
        ? await api<Equipment>(
            `/maintenance/equipment/${encodeURIComponent(editingEquipment.id)}`,
            {
              ...body,
              expected_name: editingEquipment.name,
              expected_location: editingEquipment.location,
            },
            undefined,
            'PATCH',
          )
        : await api<Equipment | Repair>(
            `/maintenance/${equipment ? 'equipment' : 'requests'}`,
            body,
            pending.current?.key,
          );
      onSaved(row.id);
    } catch (error) {
      if (error instanceof ApiError && error.status < 500) {
        pending.current = undefined;
        setError(t(failure(error)));
      } else {
        setError(
          t(
            editingEquipment
              ? 'Could not confirm the update.'
              : 'Save could not be confirmed. Retry to recover the same record.',
          ),
        );
      }
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  return (
    <Panel
      title={
        editingEquipment
          ? 'Edit equipment'
          : equipment
            ? 'Add equipment'
            : workType === 'preventive'
              ? 'Plan maintenance'
              : 'Report a problem'
      }
    >
      <form onSubmit={(event) => void submit(event)}>
        <fieldset disabled={busy || Boolean(pending.current)}>
          {equipment ? (
            <>
              <label>
                {t('Name')}
                <input name="name" required maxLength={120} defaultValue={editingEquipment?.name} />
              </label>
              <label>
                {t('Location')}
                <input name="location" maxLength={120} defaultValue={editingEquipment?.location} />
              </label>
            </>
          ) : (
            <>
              {selectedEquipment ? (
                <p>
                  <input type="hidden" name="equipment_id" value={selectedEquipment.id} />
                  {t('Equipment')} · <strong>{selectedEquipment.name}</strong>
                </p>
              ) : (
                <EquipmentChoice />
              )}
              <label>
                {t(workType === 'preventive' ? 'Work title' : 'Problem')}
                <input name="title" required maxLength={160} />
              </label>
              <label>
                {t('Scheduled date')}
                <input
                  name="scheduled_on"
                  type="date"
                  max="9999-12-31"
                  required={workType === 'preventive'}
                />
              </label>
              <label>
                {t('Priority')}
                <select name="priority" aria-label={t('Priority')}>
                  <option value="normal">{t('Normal')}</option>
                  <option value="urgent">{t('Urgent')}</option>
                </select>
              </label>
              <label>
                {t('Notes')}
                <textarea name="notes" maxLength={1000} />
              </label>
            </>
          )}
        </fieldset>
        {error && <p role="alert">{t(error)}</p>}
        <button className="primary" disabled={busy}>
          {t(pending.current && !busy ? 'Retry save' : 'Save')}
        </button>
        <button type="button" disabled={busy} onClick={onCancel}>
          {t(editingEquipment ? 'Cancel' : 'Back')}
        </button>
      </form>
    </Panel>
  );
}

function RepairDetail({
  id,
  canManage,
  back,
  openEquipment,
  fromSchedule,
}: {
  id: string;
  canManage: boolean;
  back: () => void;
  openEquipment: (id: string) => void;
  fromSchedule: boolean;
}) {
  const { t, language } = useLanguage();
  const path = `/maintenance/requests/${encodeURIComponent(id)}`;
  const { current, refresh } = useRead<Repair>(path);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [scheduling, setScheduling] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const repair = current?.data;
  const preventive = repair?.maintenance_type === 'preventive';
  async function update(
    kind: 'status' | 'priority' | 'schedule' | 'cancel',
    scheduledOn: string | null = null,
  ) {
    if (!repair || repair.status === 'cancelled' || busy) return;
    setBusy(true);
    setError('');
    try {
      const changes = {
        status: {
          expected_status: repair.status,
          expected_version: repair.status_version,
          status: kind === 'cancel' ? 'cancelled' : nextStatus[repair.status],
        },
        priority: {
          expected_priority: repair.priority,
          priority: repair.priority === 'urgent' ? 'normal' : 'urgent',
        },
        schedule: { expected_scheduled_on: repair.scheduled_on, scheduled_on: scheduledOn },
      };
      const endpoint = kind === 'cancel' ? 'status' : kind;
      await api(path + '/' + endpoint, changes[endpoint], undefined, 'PATCH');
      if (kind === 'schedule') setScheduling(false);
    } catch (error) {
      setError(t(failure(error)));
    } finally {
      if (kind === 'cancel') setConfirmCancel(false);
      setBusy(false);
      refresh();
    }
  }
  return (
    <Panel title={preventive ? 'Preventive maintenance' : 'Repair request'}>
      <button type="button" onClick={back}>
        {t(fromSchedule ? 'Back to schedule' : 'Back to maintenance requests')}
      </button>
      {!current ? (
        <p role="status">{t('Loading…')}</p>
      ) : current.error ? (
        <p role="alert">
          {t(current.error)} <button onClick={refresh}>{t('Try again')}</button>
        </p>
      ) : (
        repair && (
          <>
            <h3>{repair.title}</h3>
            {repair.priority === 'urgent' && <span className="badge">{t('Urgent')}</span>}
            <p>
              {repair.equipment_name} · {t(statusLabel(repair))}
            </p>
            <button type="button" onClick={() => openEquipment(repair.equipment_id)}>
              {t('View equipment history')}
            </button>
            <p>{new Date(repair.created_at).toLocaleString(language)}</p>
            {repair.scheduled_on && (
              <p>
                {t('Scheduled date')} · {calendarDate(repair.scheduled_on, language)}
              </p>
            )}
            {repair.notes && <p>{repair.notes}</p>}
            {error && <p role="alert">{t(error)}</p>}
            {canManage && repair.status !== 'cancelled' && (
              <div className="quick-actions">
                <button
                  className={repair.status === 'repaired' ? 'secondary' : 'primary'}
                  disabled={busy || scheduling || confirmCancel}
                  onClick={() => void update('status')}
                >
                  {t((preventive ? plannedActions : statusActions)[repair.status])}
                </button>
                <button
                  type="button"
                  disabled={busy || scheduling || confirmCancel}
                  onClick={() => void update('priority')}
                >
                  {t(repair.priority === 'urgent' ? 'Set normal priority' : 'Mark urgent')}
                </button>
                {!scheduling && !confirmCancel && (
                  <button type="button" disabled={busy} onClick={() => setScheduling(true)}>
                    {t(repair.scheduled_on ? 'Change schedule' : 'Schedule repair')}
                  </button>
                )}
                {!scheduling && !confirmCancel && repair.status !== 'repaired' && (
                  <button type="button" disabled={busy} onClick={() => setConfirmCancel(true)}>
                    {t('Cancel request')}
                  </button>
                )}
              </div>
            )}
            {canManage &&
              confirmCancel &&
              repair.status !== 'cancelled' &&
              repair.status !== 'repaired' && (
                <div className="quick-actions">
                  <p>{t('Cancel this request? It will remain in history.')}</p>
                  <button type="button" disabled={busy} onClick={() => void update('cancel')}>
                    {t('Confirm cancellation')}
                  </button>
                  <button type="button" disabled={busy} onClick={() => setConfirmCancel(false)}>
                    {t('Back')}
                  </button>
                </div>
              )}
            {canManage && scheduling && repair.status !== 'cancelled' && (
              <form
                className="inline-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  const value = new FormData(event.currentTarget).get('scheduled_on');
                  void update('schedule', value ? String(value) : null);
                }}
              >
                <label>
                  {t('Scheduled date')}
                  <input
                    name="scheduled_on"
                    type="date"
                    max="9999-12-31"
                    required={preventive}
                    defaultValue={repair.scheduled_on ?? ''}
                    disabled={busy}
                  />
                </label>
                <button className="primary" disabled={busy}>
                  {t('Save date')}
                </button>
                <button type="button" disabled={busy} onClick={() => setScheduling(false)}>
                  {t('Cancel')}
                </button>
              </form>
            )}
          </>
        )
      )}
    </Panel>
  );
}
