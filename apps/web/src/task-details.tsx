import { useLanguage } from './language';
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import type { Workspace } from './api';
import { Modal } from './components';
import { ProjectPicker } from './project-forms';
import { mayManageTasks, taskStatus } from './projects-types';
import type { Task, Comment, LinkedRecord, Project } from './projects-types';

export function TaskDetails({
  taskId,
  workspace,
  onClose,
}: {
  taskId: string;
  workspace: Workspace;
  onClose: () => void;
}) {
  const { t, language } = useLanguage();
  const [task, setTask] = useState<Task | null>(null),
    [parent, setParent] = useState<Project | null>(null);
  const [comments, setComments] = useState<Comment[]>([]),
    [links, setLinks] = useState<LinkedRecord[]>([]);
  const [taskRefresh, setTaskRefresh] = useState(0);
  const [refresh, setRefresh] = useState(0),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [loading, setLoading] = useState(true);
  const [assignee, setAssignee] = useState(''),
    [reference, setReference] = useState(''),
    [kind, setKind] = useState<'deal' | 'ticket'>('deal');
  const [commentOffset, setCommentOffset] = useState(0),
    [moreComments, setMoreComments] = useState(false);
  const permissions = workspace.permissions;
  const manage = mayManageTasks(permissions),
    projectRead = permissions.includes('corebase.projects.project.read');
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    api<Task>(`/projects/tasks/${taskId}`)
      .then(async (row) => {
        const project = projectRead
          ? await api<Project>(`/projects/projects/${row.project_id}`)
          : null;
        if (active) {
          setTask(row);
          setAssignee(row.assignee_user_id ?? '');
          setParent(project);
        }
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not load task');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [taskId, taskRefresh, projectRead]);
  useEffect(() => {
    let active = true;
    Promise.all([
      api<Comment[]>(`/projects/tasks/${taskId}/comments?limit=51&offset=${commentOffset}`),
      api<LinkedRecord[]>(`/projects/tasks/${taskId}/links?limit=100`),
    ])
      .then(([notes, related]) => {
        if (active) {
          setComments(notes.slice(0, 50));
          setMoreComments(notes.length > 50);
          setLinks(related);
        }
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not load discussion');
      });
    return () => {
      active = false;
    };
  }, [taskId, refresh, commentOffset]);
  async function run(action: () => Promise<unknown>, reloadTask = false) {
    setBusy(true);
    setError('');
    try {
      await action();
      setRefresh((v) => v + 1);
      if (reloadTask) setTaskRefresh((v) => v + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save');
    } finally {
      setBusy(false);
    }
  }
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!task) return;
    const data = Object.fromEntries(new FormData(e.currentTarget));
    void run(
      () =>
        api(
          `/projects/tasks/${taskId}`,
          {
            ...data,
            version: task.version,
            assignee_user_id: assignee || null,
            due_date: data.due_date || null,
          },
          undefined,
          'PATCH',
        ),
      true,
    );
  }
  const editable = manage && parent?.status !== 'completed';
  const sources = (
    [
      ['deal', 'crm', 'corebase.crm.deal.read'],
      ['ticket', 'helpdesk', 'corebase.helpdesk.ticket.read'],
    ] as const
  ).filter(
    ([, module, permission]) =>
      workspace.modules.includes(module) && permissions.includes(permission),
  );
  const linkKind = sources.some(([source]) => source === kind) ? kind : sources[0]?.[0];
  return (
    <Modal
      title={task?.title ?? 'Task details'}
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      {error && (
        <p className="form-error" role="alert">
          {t(error)}{' '}
          <button
            disabled={busy}
            onClick={() => {
              setRefresh((v) => v + 1);
              setTaskRefresh((v) => v + 1);
            }}
          >
            {t('Reload latest')}
          </button>
        </p>
      )}
      {loading ? (
        <p role="status">{t('Loading task…')}</p>
      ) : (
        task && (
          <>
            {parent && (
              <p>
                {t('Project:') + ' '}
                <strong>{parent.name}</strong>
                {parent.status === 'completed' &&
                  ' ' + t('· Completed. Reopen the project to edit its tasks.')}
              </p>
            )}
            {editable ? (
              <form key={task.version} onSubmit={save}>
                <fieldset disabled={busy} className="workflow-controls">
                  <label>
                    {t('Task title')}
                    <input name="title" defaultValue={task.title} required maxLength={300} />
                  </label>
                  <label>
                    {t('Description')}
                    <textarea
                      name="description"
                      defaultValue={task.description}
                      maxLength={5000}
                      rows={3}
                    />
                  </label>
                  <div className="form-grid">
                    <label>
                      {t('Status')}
                      <select name="status" defaultValue={task.status}>
                        {['todo', 'in_progress', 'done'].map((s) => (
                          <option key={s} value={s}>
                            {t(taskStatus(s))}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      {t('Priority')}
                      <select name="priority" defaultValue={task.priority}>
                        {['low', 'medium', 'high', 'urgent'].map((s) => (
                          <option key={s} value={s}>
                            {t(s)}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <ProjectPicker
                    label="Assignee"
                    path="/projects/assignees"
                    value={assignee}
                    onChange={setAssignee}
                    placeholder={t('Unassigned')}
                  />
                  <label>
                    {t('Due date')}
                    <input name="due_date" type="date" defaultValue={task.due_date ?? ''} />
                  </label>
                  <button className="primary">{busy ? t('Saving…') : t('Save task')}</button>
                </fieldset>
              </form>
            ) : (
              <div className="task-description">
                <p>{task.description || t('No description yet.')}</p>
                <p>
                  {t(taskStatus(task.status))} · {t(task.priority)}
                  {task.due_date ? t(' · Due {0}', task.due_date) : ''}
                </p>
              </div>
            )}
            <section className="task-discussion">
              <h2>{t('Discussion')}</h2>
              {comments.map((comment) => (
                <article key={comment.id}>
                  <strong>{comment.author_name}</strong>
                  <small> · {new Date(comment.created_at).toLocaleString(language)}</small>
                  <p>{comment.body}</p>
                </article>
              ))}
              {!comments.length && <p>{t('No comments on this page.')}</p>}
              <div className="project-actions">
                <button
                  disabled={busy || !commentOffset}
                  onClick={() => setCommentOffset((v) => Math.max(0, v - 50))}
                >
                  {t('Previous comments')}
                </button>
                <button
                  disabled={busy || !moreComments}
                  onClick={() => setCommentOffset((v) => v + 50)}
                >
                  {t('Next comments')}
                </button>
              </div>
              {permissions.includes('corebase.projects.task.comment') && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const form = e.currentTarget;
                    const body = new FormData(form).get('body');
                    void run(async () => {
                      await api(`/projects/tasks/${taskId}/comments`, { body });
                      form.reset();
                    });
                  }}
                >
                  <label>
                    {t('Add a comment')}
                    <textarea name="body" required maxLength={5000} rows={3} disabled={busy} />
                  </label>
                  <button disabled={busy} className="secondary">
                    {t('Post comment')}
                  </button>
                </form>
              )}
            </section>
            <section className="task-discussion">
              <h2>{t('Related work')}</h2>
              {links.map((link) => (
                <p key={link.id}>
                  <a href={link.url}>{link.title}</a> <small>({t(link.kind)})</small>
                  {editable && (
                    <button
                      disabled={busy}
                      className="text-button"
                      onClick={() =>
                        void run(() => api(`/projects/tasks/${taskId}/links/${link.id}/remove`, {}))
                      }
                    >
                      {t('Remove link')}
                    </button>
                  )}
                </p>
              ))}
              {!links.length && <p>{t('No available linked records.')}</p>}
              <small>
                {t(
                  'Links appear when the connected module and your access are available. Up to 100 saved links are checked here.',
                )}
              </small>
              {editable && linkKind && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void run(async () => {
                      await api(`/projects/tasks/${taskId}/links`, {
                        kind: linkKind,
                        reference_id: reference,
                      });
                      setReference('');
                    });
                  }}
                >
                  <fieldset disabled={busy} className="workflow-controls">
                    <label>
                      {t('Record type')}
                      <select
                        value={linkKind}
                        onChange={(e) => {
                          setKind(e.target.value as 'deal' | 'ticket');
                          setReference('');
                        }}
                      >
                        {sources.map(([source]) => (
                          <option key={source} value={source}>
                            {source === 'deal' ? t('CRM deal') : t('Helpdesk ticket')}
                          </option>
                        ))}
                      </select>
                    </label>
                    <ProjectPicker
                      key={linkKind}
                      label="Related record"
                      path={linkKind === 'deal' ? '/crm/deals' : '/helpdesk/tickets'}
                      value={reference}
                      onChange={setReference}
                      required
                      placeholder={t('Choose a record')}
                    />
                    <button disabled={!reference || busy}>{t('Add link')}</button>
                  </fieldset>
                </form>
              )}
            </section>
          </>
        )
      )}
    </Modal>
  );
}
