export type Project = {
  id: string;
  name: string;
  description: string;
  status: 'active' | 'on_hold' | 'completed';
  owner_user_id: string | null;
  customer_party_id: string | null;
  version: number;
};
export type Task = {
  id: string;
  project_id: string;
  title: string;
  description: string;
  status: 'todo' | 'in_progress' | 'done';
  priority: 'low' | 'medium' | 'high' | 'urgent';
  assignee_user_id: string | null;
  due_date: string | null;
  version: number;
};
export type Comment = { id: string; author_name: string; body: string; created_at: string };
export type LinkedRecord = {
  id: string;
  kind: 'deal' | 'ticket';
  reference_id: string;
  title: string;
  url: string;
};
export function todayLocal() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}
export function mayManageTasks(permissions: readonly string[]) {
  return [
    'corebase.projects.task.read',
    'corebase.projects.task.manage',
    'corebase.projects.project.read',
  ].every((p) => permissions.includes(p));
}
export function mayManageProjects(permissions: readonly string[]) {
  return ['corebase.projects.project.read', 'corebase.projects.project.manage'].every((p) =>
    permissions.includes(p),
  );
}
export function taskColumns(tasks: Task[]) {
  return ['todo', 'in_progress', 'done'].map((status) => ({
    status,
    tasks: tasks.filter((task) => task.status === status),
  }));
}
export const taskStatus = (status: string) =>
  (({ todo: 'To do', in_progress: 'In progress', done: 'Done' }) as Record<string, string>)[
    status
  ] ?? status;
