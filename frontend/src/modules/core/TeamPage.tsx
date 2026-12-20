import { IconKey, IconPlus, IconShieldCheck, IconX } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { useCompanies } from '../../api/queries';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

export function TeamPage({
  permissions,
  currentUserId,
}: {
  permissions: string[];
  currentUserId: string;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('core.user.write');

  const [userModal, setUserModal] = useState(false);
  const [roleModal, setRoleModal] = useState(false);
  const [assignModal, setAssignModal] = useState(false);
  const [resetTarget, setResetTarget] = useState<{ id: string; email: string } | null>(null);
  const [resetPassword, setResetPassword] = useState('');
  const [error, setError] = useState('');
  const confirmDeactivate = useConfirm<{ id: string; display_name: string; email: string }>();
  const confirmRevoke = useConfirm<{
    id: string;
    roleName: string;
    scopeType: string;
    userName: string;
  }>();

  const [email, setEmail] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');

  const [roleName, setRoleName] = useState('');
  const [roleDesc, setRoleDesc] = useState('');
  const [selectedPerms, setSelectedPerms] = useState<string[]>([]);

  const [assignUserId, setAssignUserId] = useState('');
  const [assignRoleId, setAssignRoleId] = useState('');
  const [scopeType, setScopeType] = useState<'tenant' | 'company'>('tenant');
  const [scopeId, setScopeId] = useState('');

  const usersQ = useQuery({
    queryKey: ['users'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/users', { params: { query: { limit: 100 } } });
      if (err) throw err;
      return data.items;
    },
  });

  const rolesQ = useQuery({
    queryKey: ['roles'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/roles');
      if (err) throw err;
      return data;
    },
  });

  const permsQ = useQuery({
    queryKey: ['permissions'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/permissions');
      if (err) throw err;
      return data;
    },
  });

  const assignmentsQ = useQuery({
    queryKey: ['role-assignments'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/role-assignments');
      if (err) throw err;
      return data;
    },
  });

  const companiesQ = useCompanies(permissions.includes('core.company.read'));

  const createUser = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/users', {
        body: { email: email.trim(), display_name: displayName.trim(), password },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['users'] });
      setUserModal(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const toggleUser = useMutation({
    mutationFn: async ({ id, isActive }: { id: string; isActive: boolean }) => {
      const { data, error: err } = await api.PATCH('/api/v1/users/{user_id}/status', {
        params: { path: { user_id: id } },
        body: { is_active: isActive },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      void qc.invalidateQueries({ queryKey: ['users'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmDeactivate.close(),
  });

  const adminResetPw = useMutation({
    mutationFn: async () => {
      if (!resetTarget) throw new Error('Select a user.');
      const { error: err } = await api.POST('/api/v1/users/{user_id}/reset-password', {
        params: { path: { user_id: resetTarget.id } },
        body: { new_password: resetPassword },
      });
      if (err) throw err;
    },
    onSuccess: () => {
      setResetTarget(null);
      setResetPassword('');
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const createRole = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/roles', {
        body: { name: roleName.trim(), description: roleDesc.trim(), permissions: selectedPerms },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['roles'] });
      setRoleModal(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const assignRole = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/role-assignments', {
        body: {
          user_id: assignUserId,
          role_id: assignRoleId,
          scope_type: scopeType,
          scope_id: scopeType === 'tenant' ? null : scopeId || null,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['role-assignments'] });
      setAssignModal(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const revokeRole = useMutation({
    mutationFn: async (assignmentId: string) => {
      const { error: err } = await api.DELETE('/api/v1/role-assignments/{assignment_id}', {
        params: { path: { assignment_id: assignmentId } },
      });
      if (err) throw err;
    },
    onSuccess: () => {
      setError('');
      void qc.invalidateQueries({ queryKey: ['role-assignments'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmRevoke.close(),
  });

  const users = usersQ.data ?? [];
  const roles = rolesQ.data ?? [];
  const allPerms = permsQ.data ?? [];
  const assignments = assignmentsQ.data ?? [];
  const companies = companiesQ.data ?? [];

  const roleMap = new Map(roles.map((r) => [r.id, r.name]));

  function togglePerm(key: string) {
    setSelectedPerms((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('Settings')}
        title={t('Team & Roles')}
        actions={
          canWrite && (
            <>
              <Button
                onClick={() => {
                  setError('');
                  setAssignUserId(users[0]?.id ?? '');
                  setAssignRoleId(roles[0]?.id ?? '');
                  setScopeType('tenant');
                  setScopeId(companies[0]?.id ?? '');
                  setAssignModal(true);
                }}
              >
                <IconShieldCheck size={16} />
                {t('Assign Role')}
              </Button>
              <Button
                onClick={() => {
                  setError('');
                  setRoleName('');
                  setRoleDesc('');
                  setSelectedPerms([]);
                  setRoleModal(true);
                }}
              >
                <IconPlus size={16} />
                {t('New Role')}
              </Button>
              <Button
                variant="primary"
                onClick={() => {
                  setError('');
                  setEmail('');
                  setDisplayName('');
                  setPassword('');
                  setUserModal(true);
                }}
              >
                <IconPlus size={16} />
                {t('New User')}
              </Button>
            </>
          )
        }
      />

      {error && !userModal && !roleModal && !assignModal && !resetTarget && <Alert>{error}</Alert>}

      <Card>
        <CardHeader title={t('Users')} subtitle={`${users.length} total`} />
        {usersQ.isError && (
          <QueryError
            error={usersQ.error}
            onRetry={() => void usersQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {users.length === 0 && !usersQ.isLoading && !usersQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Name')}</th>
                  <th className="px-4 py-2.5">{t('Email')}</th>
                  <th className="px-4 py-2.5">{t('Roles')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  {canWrite && <th className="px-4 py-2.5 text-right">{t('Actions')}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {users.map((u) => {
                  const userRoles = assignments.filter((a) => a.user_id === u.id);
                  return (
                    <tr key={u.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3 font-medium text-ink">{u.display_name}</td>
                      <td className="px-4 py-3 text-ink-muted">{u.email}</td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1">
                          {userRoles.length === 0 ? (
                            <Badge>—</Badge>
                          ) : (
                            userRoles.map((a) => {
                              const rName = roleMap.get(a.role_id) ?? 'Role';
                              return (
                                <Badge key={a.id} tone="primary">
                                  <span>
                                    {rName} ({a.scope_type})
                                  </span>
                                  {canWrite && (
                                    <button
                                      type="button"
                                      disabled={revokeRole.isPending}
                                      onClick={() =>
                                        confirmRevoke.ask({
                                          id: a.id,
                                          roleName: rName,
                                          scopeType: a.scope_type,
                                          userName: u.display_name,
                                        })
                                      }
                                      aria-label={`${t('Revoke')} ${rName}`}
                                      title={t('Revoke Role Assignment')}
                                      className="ml-1 inline-flex items-center hover:text-danger disabled:opacity-40 cursor-pointer"
                                    >
                                      <IconX size={12} />
                                    </button>
                                  )}
                                </Badge>
                              );
                            })
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={u.is_active ? 'success' : 'neutral'}>
                          {u.is_active ? t('Active') : t('Inactive')}
                        </Badge>
                      </td>
                      {canWrite && (
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex gap-1.5">
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => {
                                setError('');
                                setResetPassword('');
                                setResetTarget({ id: u.id, email: u.email });
                              }}
                              title={t('Reset Password')}
                            >
                              <IconKey size={14} />
                              {t('Reset Password')}
                            </Button>
                            {u.id !== currentUserId && (
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={toggleUser.isPending}
                                onClick={() => {
                                  if (u.is_active) {
                                    confirmDeactivate.ask({
                                      id: u.id,
                                      display_name: u.display_name,
                                      email: u.email,
                                    });
                                  } else {
                                    toggleUser.mutate({ id: u.id, isActive: true });
                                  }
                                }}
                              >
                                {u.is_active ? t('Deactivate') : t('Activate')}
                              </Button>
                            )}
                          </div>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader title={t('Roles')} subtitle={`${roles.length} defined`} />
        {rolesQ.isError && (
          <QueryError
            error={rolesQ.error}
            onRetry={() => void rolesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        <div className="divide-y divide-border">
          {roles.map((r) => (
            <div key={r.id} className="px-5 py-3.5 space-y-2">
              <div className="flex items-center justify-between">
                <div>
                  <span className="text-sm font-semibold text-ink">{r.name}</span>
                  {r.description && (
                    <span className="text-xs text-ink-muted ml-2">{r.description}</span>
                  )}
                </div>
                {r.is_system && <Badge>System</Badge>}
              </div>
              <div className="flex flex-wrap gap-1">
                {r.permissions.map((p) => (
                  <Badge key={p} tone="neutral">
                    {p}
                  </Badge>
                ))}
              </div>
            </div>
          ))}
        </div>
      </Card>

      <Modal open={userModal} onClose={() => setUserModal(false)} title={t('New User')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createUser.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Name')} required>
            <Input required value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
          </Field>
          <Field label={t('Email')} required>
            <Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field label={t('Password')} required>
            <Input
              type="password"
              minLength={8}
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setUserModal(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createUser.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal open={roleModal} onClose={() => setRoleModal(false)} title={t('New Role')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createRole.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Name')} required>
            <Input required value={roleName} onChange={(e) => setRoleName(e.target.value)} />
          </Field>
          <Field label="Description">
            <Input value={roleDesc} onChange={(e) => setRoleDesc(e.target.value)} />
          </Field>
          <div className="space-y-1.5">
            <div className="text-xs font-medium text-ink">{t('Permissions')}</div>
            <div className="max-h-48 overflow-y-auto rounded-md border border-border p-2.5 space-y-1.5">
              {allPerms.map((p) => (
                <label key={p.key} className="flex items-start gap-2 text-xs cursor-pointer">
                  <input
                    type="checkbox"
                    checked={selectedPerms.includes(p.key)}
                    onChange={() => togglePerm(p.key)}
                    className="mt-0.5"
                  />
                  <span>
                    <span className="font-mono text-ink">{p.key}</span>
                    <span className="text-ink-muted block">{p.description}</span>
                  </span>
                </label>
              ))}
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setRoleModal(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createRole.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal open={assignModal} onClose={() => setAssignModal(false)} title={t('Assign Role')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            assignRole.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Users')} required>
            <Select required value={assignUserId} onChange={(e) => setAssignUserId(e.target.value)}>
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.display_name} ({u.email})
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t('Roles')} required>
            <Select required value={assignRoleId} onChange={(e) => setAssignRoleId(e.target.value)}>
              {roles.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Scope">
            <Select
              value={scopeType}
              onChange={(e) => setScopeType(e.target.value as 'tenant' | 'company')}
            >
              <option value="tenant">Tenant (all companies)</option>
              <option value="company">Specific company</option>
            </Select>
          </Field>
          {scopeType === 'company' && (
            <Field label={t('Companies')} required>
              <Select required value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.code} · {c.name}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setAssignModal(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={assignRole.isPending}>
              {t('Save')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={resetTarget !== null}
        onClose={() => setResetTarget(null)}
        title={`${t('Reset Password')} · ${resetTarget?.email ?? ''}`}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            adminResetPw.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('New Password')} required>
            <Input
              type="password"
              minLength={8}
              required
              value={resetPassword}
              onChange={(e) => setResetPassword(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setResetTarget(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={adminResetPw.isPending}>
              {t('Save')}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={confirmDeactivate.target !== null}
        title={t('Deactivate User')}
        message={
          <>
            {t(
              'Are you sure you want to deactivate this user? They will immediately lose access to the workspace.',
            )}
            {confirmDeactivate.target && (
              <span className="block mt-1 font-medium text-ink">
                {confirmDeactivate.target.display_name} ({confirmDeactivate.target.email})
              </span>
            )}
          </>
        }
        confirmLabel={t('Deactivate')}
        variant="danger"
        loading={toggleUser.isPending}
        onCancel={confirmDeactivate.close}
        onConfirm={() => {
          if (confirmDeactivate.target) {
            toggleUser.mutate({ id: confirmDeactivate.target.id, isActive: false });
          }
        }}
      />

      <ConfirmDialog
        open={confirmRevoke.target !== null}
        title={t('Revoke Role Assignment')}
        message={
          <>
            {t(
              'Are you sure you want to revoke this role assignment? The user will immediately lose the permissions granted by this role.',
            )}
            {confirmRevoke.target && (
              <span className="block mt-1 font-medium text-ink">
                {confirmRevoke.target.userName} · {confirmRevoke.target.roleName} (
                {confirmRevoke.target.scopeType})
              </span>
            )}
          </>
        }
        confirmLabel={t('Revoke')}
        variant="danger"
        loading={revokeRole.isPending}
        onCancel={confirmRevoke.close}
        onConfirm={() => {
          if (confirmRevoke.target) revokeRole.mutate(confirmRevoke.target.id);
        }}
      />
    </div>
  );
}
