import { Localized, useLanguage } from './language';
import { useEffect, useState } from 'react';
import { api } from './api';
import { Panel, WorkspaceHeader } from './components';
import type { User, Workspace } from './api';
import { ProjectForm, NewTask, ProjectPicker } from './project-forms';
import { TaskDetails } from './task-details';
import {
  mayManageProjects,
  mayManageTasks,
  taskColumns,
  taskStatus,
  todayLocal,
} from './projects-types';
import type { Project, Task } from './projects-types';

export function ProjectsWorkspace({ workspace, user }: { workspace: Workspace; user: User }) {
  const { t } = useLanguage();
  const [tab, setTab] = useState('Projects'),
    [query, setQuery] = useState('');
  const [project, setProject] = useState(''),
    [overdue, setOverdue] = useState(false);
  const [projects, setProjects] = useState<Project[]>([]),
    [tasks, setTasks] = useState<Task[]>([]);
  const [refresh, setRefresh] = useState(0),
    [offset, setOffset] = useState(0);
  const [more, setMore] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const [edit, setEdit] = useState<Project | 'new' | null>(null),
    [newTask, setNewTask] = useState(false),
    [selected, setSelected] = useState<Task | null>(null);
  const permissions = workspace.permissions;
  const projectRead = permissions.includes('corebase.projects.project.read');
  const taskRead = permissions.includes('corebase.projects.task.read');
  const canRead = tab === 'Projects' ? projectRead : taskRead;
  const manageProject = mayManageProjects(permissions),
    manageTask = mayManageTasks(permissions);
  useEffect(() => {
    setOffset(0);
  }, [tab, query, project, overdue, refresh]);
  useEffect(() => {
    let active = true;
    if (!canRead) return;
    setBusy(true);
    setError('');
    const params = new URLSearchParams({ q: query, limit: '51', offset: String(offset) });
    if (tab !== 'Projects') {
      if (project) params.set('project_id', project);
      if (tab === 'My tasks') params.set('mine', 'true');
      if (overdue) params.set('overdue', 'true');
      params.set('today', todayLocal());
    }
    const timer = setTimeout(() => {
      const path = `/projects/${tab === 'Projects' ? 'projects' : 'tasks'}?${params}`;
      api<(Project | Task)[]>(path)
        .then((rows) => {
          if (!active) return;
          setMore(rows.length > 50);
          if (tab === 'Projects') setProjects(rows.slice(0, 50) as Project[]);
          else setTasks(rows.slice(0, 50) as Task[]);
        })
        .catch((e: unknown) => {
          if (active) setError(e instanceof Error ? e.message : 'Could not load your work');
        })
        .finally(() => {
          if (active) setBusy(false);
        });
    }, 200);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [tab, query, project, overdue, refresh, offset, canRead]);
  const saved = () => {
    setEdit(null);
    setNewTask(false);
    setRefresh((v) => v + 1);
  };
  return (
    <section className="projects-workspace">
      <WorkspaceHeader
        module="projects"
        title="Projects & Tasks"
        actions={
          <div className="project-actions">
            {manageProject && (
              <button className="secondary" onClick={() => setEdit('new')}>
                <Localized text={'New project'} />
              </button>
            )}
            {manageTask && (
              <button className="primary" onClick={() => setNewTask(true)}>
                <Localized text={'New task'} />
              </button>
            )}
          </div>
        }
      >
        <nav className="tabs" aria-label={t('Projects sections')}>
          {['Projects', 'Board', 'My tasks'].map((name) => (
            <button
              key={name}
              className={tab === name ? 'active' : ''}
              aria-pressed={tab === name}
              onClick={() => setTab(name)}
            >
              <Localized text={name} />
            </button>
          ))}
        </nav>
      </WorkspaceHeader>
      {!canRead ? (
        <p>
          {t('Your role does not include access to') + ' '}
          {tab === 'Projects' ? t('projects') : t('tasks')}.
        </p>
      ) : (
        <>
          <div className="project-filters">
            <label>
              <Localized text={'Search'} />
              <input
                value={query}
                maxLength={200}
                placeholder={tab === 'Projects' ? t('Find a project…') : t('Find a task…')}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            {tab !== 'Projects' && (
              <>
                {projectRead && (
                  <ProjectPicker
                    label="Filter by project"
                    allowCompleted
                    path="/projects/projects"
                    value={project}
                    onChange={setProject}
                    placeholder={t('All projects')}
                  />
                )}
                <label className="checkbox">
                  <input
                    type="checkbox"
                    checked={overdue}
                    onChange={(e) => setOverdue(e.target.checked)}
                  />
                  {t('Overdue only')}
                </label>
              </>
            )}
          </div>
          {error && (
            <p role="alert" className="form-error">
              {t(error)} <button onClick={() => setRefresh((v) => v + 1)}>{t('Retry')}</button>
            </p>
          )}
          {busy ? (
            <p role="status">{t('Loading your work…')}</p>
          ) : (
            !error && (
              <>
                {tab === 'Projects' ? (
                  <div className="project-grid">
                    {projects.map((row) => (
                      <article className="card project-card" key={row.id}>
                        <span className="badge">{t(row.status.replace('_', ' '))}</span>
                        <h2>{row.name}</h2>
                        <p>
                          {row.description ||
                            t('Add a description to share the plan with your team.')}
                        </p>
                        <div className="project-actions">
                          {taskRead && (
                            <button
                              onClick={() => {
                                setProject(row.id);
                                setTab('Board');
                              }}
                            >
                              <Localized text="View tasks" />
                            </button>
                          )}
                          {manageProject && (
                            <button onClick={() => setEdit(row)}>
                              <Localized text="Edit project" />
                            </button>
                          )}
                        </div>
                      </article>
                    ))}
                    {!projects.length && (
                      <Panel title="Your next project starts here" className="project-empty">
                        <p>
                          {t(
                            'Create a project, then break it into small tasks with clear owners and due dates.',
                          )}
                        </p>
                      </Panel>
                    )}
                  </div>
                ) : (
                  <div className="task-board">
                    {taskColumns(tasks).map((column) => (
                      <section className="task-column" key={column.status}>
                        <h2>
                          <Localized text={taskStatus(column.status)} />{' '}
                          <span>{column.tasks.length}</span>
                        </h2>
                        {column.tasks.map((task) => (
                          <button
                            className="task-card"
                            key={task.id}
                            onClick={() => setSelected(task)}
                          >
                            <span className={`badge priority-${task.priority}`}>
                              {task.priority}
                            </span>
                            <strong>{task.title}</strong>
                            <small>
                              <Localized
                                text={
                                  task.assignee_user_id === user.user_id
                                    ? 'Assigned to you'
                                    : task.assignee_user_id
                                      ? 'Assigned'
                                      : 'Unassigned'
                                }
                              />
                            </small>
                            {task.due_date && (
                              <small
                                className={
                                  task.due_date < todayLocal() && task.status !== 'done'
                                    ? 'form-error'
                                    : ''
                                }
                              >
                                {t('Due') + ' '}
                                {task.due_date}
                              </small>
                            )}
                          </button>
                        ))}
                        {!column.tasks.length && <p className="muted">{t('No tasks here.')}</p>}
                      </section>
                    ))}
                  </div>
                )}
                <nav
                  className="pagination project-pagination"
                  aria-label={t('Project and task pages')}
                >
                  <small>
                    {t('Showing') + ' '}
                    {tab === 'Projects' ? projects.length : tasks.length}
                    {' ' + t('records on this page')}
                    {tab !== 'Projects' ? t('; board counts refer to this page') : ''}.
                  </small>
                  <button
                    className="secondary"
                    disabled={!offset}
                    onClick={() => setOffset((v) => Math.max(0, v - 50))}
                  >
                    {t('Previous')}
                  </button>
                  <button
                    className="secondary"
                    disabled={!more}
                    onClick={() => setOffset((v) => v + 50)}
                  >
                    {t('Next')}
                  </button>
                </nav>
              </>
            )
          )}
        </>
      )}
      {edit && (
        <ProjectForm
          key={edit === 'new' ? 'new' : `${edit.id}-${edit.version}`}
          project={edit === 'new' ? undefined : edit}
          userId={user.user_id}
          canCustomers={permissions.includes('corebase.foundation.parties.read')}
          onClose={() => setEdit(null)}
          onSaved={saved}
        />
      )}
      {newTask && (
        <NewTask
          projectId={project}
          assigneeId={tab === 'My tasks' ? user.user_id : ''}
          onClose={() => setNewTask(false)}
          onSaved={saved}
        />
      )}
      {selected && (
        <TaskDetails
          taskId={selected.id}
          workspace={workspace}
          onClose={() => {
            setSelected(null);
            setRefresh((v) => v + 1);
          }}
        />
      )}
    </section>
  );
}
