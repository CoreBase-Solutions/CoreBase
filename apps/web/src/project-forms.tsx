import { useLanguage } from './language';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import { Modal } from './components';
import type { Project } from './projects-types';

type Option = { id: string; name?: string; title?: string; display_name?: string; status?: string };
export function ProjectPicker({
  label,
  name,
  path,
  value,
  onChange,
  required = false,
  placeholder = 'None',
  allowCompleted = false,
}: {
  label: string;
  name?: string;
  path: string;
  value: string;
  onChange: (id: string) => void;
  required?: boolean;
  placeholder?: string;
  allowCompleted?: boolean;
}) {
  const { t } = useLanguage();
  const [query, setQuery] = useState('');
  const [rows, setRows] = useState<Option[]>([]);
  const [more, setMore] = useState(false);
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setBusy(true);
    setError('');
    setRows([]);
    setOffset(0);
    setMore(false);
    const timer = setTimeout(() => {
      api<Option[]>(
        `${path}${path.includes('?') ? '&' : '?'}q=${encodeURIComponent(query)}&limit=51`,
      )
        .then((data) => {
          if (active) {
            setRows(data.slice(0, 50));
            setOffset(50);
            setMore(data.length > 50);
          }
        })
        .catch((e: unknown) => {
          if (active) setError(e instanceof Error ? e.message : 'Could not load options');
        })
        .finally(() => {
          if (active) setBusy(false);
        });
    }, 200);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [path, query, retry]);
  async function load() {
    setBusy(true);
    setError('');
    try {
      const data = await api<Option[]>(
        `${path}${path.includes('?') ? '&' : '?'}q=${encodeURIComponent(query)}&limit=51&offset=${offset}`,
      );
      setRows((old) => [
        ...new Map([...old, ...data.slice(0, 50)].map((row) => [row.id, row])).values(),
      ]);
      setOffset((old) => old + 50);
      setMore(data.length > 50);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load options');
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="project-picker">
      <label>
        {t(label)}
        <select
          name={name}
          value={value}
          required={required}
          onChange={(e) => onChange(e.target.value)}
        >
          <option value="">{t(placeholder)}</option>
          {value && !rows.some((row) => row.id === value) && (
            <option value={value}>{t('Current selection')}</option>
          )}
          {rows.map((row) => (
            <option
              key={row.id}
              value={row.id}
              disabled={!allowCompleted && row.status === 'completed'}
            >
              {row.name ?? row.title ?? row.display_name}
              {row.status === 'completed' ? t(' (completed)') : ''}
            </option>
          ))}
        </select>
      </label>
      <input
        aria-label={t('Find {0}', t(label))}
        placeholder={t('Find {0}…', t(label).toLocaleLowerCase())}
        value={query}
        maxLength={200}
        onChange={(e) => setQuery(e.target.value)}
      />
      {busy && <small role="status">{t('Loading options…')}</small>}
      {error && (
        <p className="form-error" role="alert">
          {t(error)}
          <button type="button" className="text-button" onClick={() => setRetry((old) => old + 1)}>
            {t('Retry')}
          </button>
        </p>
      )}
      {more && (
        <button type="button" className="text-button" disabled={busy} onClick={() => void load()}>
          {t('Load more options')}
        </button>
      )}
    </div>
  );
}

export function ProjectForm({
  project,
  userId,
  canCustomers,
  onClose,
  onSaved,
}: {
  project?: Project;
  userId: string;
  canCustomers: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLanguage();
  const [owner, setOwner] = useState(project?.owner_user_id ?? (project ? '' : userId));
  const [customer, setCustomer] = useState(project?.customer_party_id ?? '');
  const [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const key = useRef(crypto.randomUUID());
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    const body = {
      ...values,
      owner_user_id: owner || null,
      ...(canCustomers ? { customer_party_id: customer || null } : {}),
      ...(project ? { version: project.version } : {}),
    };
    setBusy(true);
    setError('');
    try {
      await api(
        project ? `/projects/projects/${project.id}` : '/projects/projects',
        body,
        project ? undefined : key.current,
        project ? 'PATCH' : undefined,
      );
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save project');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title={project ? 'Edit project' : 'New project'}
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <form onSubmit={(e) => void submit(e)}>
        {error && (
          <p className="form-error" role="alert">
            {t(error)}
            {project && (
              <button type="button" onClick={onSaved}>
                {t('Close and reload projects')}
              </button>
            )}
          </p>
        )}
        <fieldset className="workflow-controls" disabled={busy}>
          <label>
            {t('Project name')}
            <input name="name" required maxLength={200} defaultValue={project?.name} />
          </label>
          <label>
            {t('Description')}
            <textarea
              name="description"
              maxLength={5000}
              rows={3}
              defaultValue={project?.description}
            />
          </label>
          {project && (
            <label>
              {t('Project status')}
              <select name="status" defaultValue={project.status}>
                <option value="active">{t('Active')}</option>
                <option value="on_hold">{t('On hold')}</option>
                <option value="completed">{t('Completed')}</option>
              </select>
            </label>
          )}
          <ProjectPicker
            label="Project owner"
            path="/projects/assignees"
            value={owner}
            onChange={setOwner}
            placeholder={t('Unassigned')}
          />
          {canCustomers && (
            <ProjectPicker
              label="Customer"
              path="/foundation/parties?active=true"
              value={customer}
              onChange={setCustomer}
              placeholder={t('No customer')}
            />
          )}
          <button className="primary">
            {busy ? t('Saving…') : project ? t('Save project') : t('Create project')}
          </button>
        </fieldset>
      </form>
    </Modal>
  );
}

export function NewTask({
  projectId,
  assigneeId,
  onClose,
  onSaved,
}: {
  projectId: string;
  assigneeId: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLanguage();
  const [project, setProject] = useState(projectId),
    [assignee, setAssignee] = useState(assigneeId);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const key = useRef(crypto.randomUUID());
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    setBusy(true);
    setError('');
    try {
      await api(
        '/projects/tasks',
        {
          ...values,
          project_id: project,
          assignee_user_id: assignee || null,
          due_date: values.due_date || null,
        },
        key.current,
      );
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not create task');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title="New task"
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <form onSubmit={(e) => void submit(e)}>
        {error && (
          <p className="form-error" role="alert">
            {t(error)}
          </p>
        )}
        <fieldset className="workflow-controls" disabled={busy}>
          <ProjectPicker
            label="Project"
            path="/projects/projects"
            value={project}
            onChange={setProject}
            required
            placeholder={t('Choose a project')}
          />
          <label>
            {t('Task title')}
            <input name="title" required maxLength={300} />
          </label>
          <label>
            {t('Description')}
            <textarea name="description" maxLength={5000} rows={3} />
          </label>
          <ProjectPicker
            label="Assignee"
            path="/projects/assignees"
            value={assignee}
            onChange={setAssignee}
            placeholder={t('Unassigned')}
          />
          <small>
            {t(
              'Assignment does not grant access. A workspace administrator manages roles separately.',
            )}
          </small>
          <label>
            {t('Due date')}
            <input name="due_date" type="date" />
          </label>
          <label>
            {t('Priority')}
            <select name="priority" defaultValue="medium">
              {['low', 'medium', 'high', 'urgent'].map((p) => (
                <option key={p} value={p}>
                  {t(p)}
                </option>
              ))}
            </select>
          </label>
          <button className="primary" disabled={!project || busy}>
            {busy ? t('Saving…') : t('Create task')}
          </button>
        </fieldset>
      </form>
    </Modal>
  );
}
