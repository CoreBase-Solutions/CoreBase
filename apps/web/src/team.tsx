import { useLanguage } from './language';
import { TableScroll } from './table-scroll';
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import type { DataRow, User } from './api';
import { Modal, Panel, WorkspaceHeader } from './components';
import { mayAdminister, roleTemplates } from './features';

type Role = { id: string; name: string; description: string | null; is_system: boolean };
export function TeamPage({ permissions, user }: { permissions: string[]; user: User }) {
  const { t } = useLanguage();
  const can = (key: string) => permissions.includes(key);
  const roleLabel = (name: string) =>
    name === 'tenant_admin' ? t('Workspace administrator') : name;
  const permissionLabel = (key: string) =>
    key
      .replace(/^corebase\./, '')
      .split('.')
      .map((part) => t(part.replaceAll('_', ' ')))
      .join(' › ');
  const [rows, setRows] = useState<DataRow[]>([]);
  const [roles, setRoles] = useState<Role[]>([]);
  const [moreRoles, setMoreRoles] = useState(false);
  const [query, setQuery] = useState('');
  const [delayed, setDelayed] = useState('');
  const [disabled, setDisabled] = useState('');
  const [page, setPage] = useState(0);
  const [next, setNext] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [version, setVersion] = useState(0);
  const [dialog, setDialog] = useState('');
  const [inviteMode, setInviteMode] = useState(false);
  const [selected, setSelected] = useState<DataRow | null>(null);
  const [assigned, setAssigned] = useState<Role[]>([]);
  const [selectedRole, setSelectedRole] = useState('');
  const [roleBusy, setRoleBusy] = useState(false);
  const [roleError, setRoleError] = useState('');
  const [catalog, setCatalog] = useState<string[]>([]);
  const [checked, setChecked] = useState<string[]>([]);
  const [inspectedRole, setInspectedRole] = useState<Role | null>(null);
  const [rolePermissions, setRolePermissions] = useState<string[]>([]);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewError, setPreviewError] = useState('');
  const previewId = inspectedRole?.id ?? selectedRole;
  const canRead = can('corebase.users.read');
  const canRoles = can('corebase.roles.read');
  const canManage = can('corebase.roles.manage');
  useEffect(() => {
    setRolePermissions([]);
    setPreviewError('');
    if (!previewId || !canRoles) return;
    let active = true;
    setPreviewBusy(true);
    api<Role & { permissions: string[] }>(`/users/roles/${previewId}/permissions`)
      .then((data) => {
        if (active) setRolePermissions(data.permissions);
      })
      .catch((e: unknown) => {
        if (active) setPreviewError(e instanceof Error ? e.message : 'Could not load permissions');
      })
      .finally(() => {
        if (active) setPreviewBusy(false);
      });
    return () => {
      active = false;
    };
  }, [previewId, canRoles]);
  useEffect(() => {
    const timer = setTimeout(() => setDelayed(query), 300);
    return () => clearTimeout(timer);
  }, [query]);
  useEffect(() => {
    if (!canRead || query !== delayed) return;
    let active = true;
    setBusy(true);
    setError('');
    setRows([]);
    const params = new URLSearchParams({ q: delayed, limit: '26', offset: String(page * 25) });
    if (disabled) params.set('disabled', disabled);
    api<DataRow[]>(`/users?${params}`)
      .then((data) => {
        if (active) {
          setRows(data.slice(0, 25));
          setNext(data.length > 25);
        }
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not load team');
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [canRead, query, delayed, disabled, page, version]);
  useEffect(() => {
    if (!canRoles) return;
    let active = true;
    api<Role[]>('/users/roles?limit=50')
      .then((data) => {
        if (active) {
          setRoles(data);
          setMoreRoles(data.length === 50);
        }
      })
      .catch((e: unknown) => {
        if (active) setRoleError(e instanceof Error ? e.message : 'Could not load roles');
      });
    return () => {
      active = false;
    };
  }, [canRoles, version]);
  useEffect(() => {
    if (!selected || !canRoles) return;
    let active = true;
    setRoleBusy(true);
    setRoleError('');
    setAssigned([]);
    setSelectedRole('');
    api<Role[]>(`/users/${selected.id}/roles`)
      .then((data) => {
        if (active) setAssigned(data);
      })
      .catch((e: unknown) => {
        if (active) setRoleError(e instanceof Error ? e.message : 'Could not load assigned roles');
      })
      .finally(() => {
        if (active) setRoleBusy(false);
      });
    return () => {
      active = false;
    };
  }, [selected, canRoles, version]);
  async function openRoleForm() {
    setBusy(true);
    setError('');
    try {
      setCatalog(await api<string[]>('/users/permissions'));
      setChecked([]);
      setDialog('role');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load permissions');
    } finally {
      setBusy(false);
    }
  }
  async function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    setBusy(true);
    setError('');
    try {
      if (dialog === 'user') await api(inviteMode ? '/users/invite' : '/users', values);
      else await api('/users/roles', { ...values, permissions: checked });
      setDialog('');
      setNotice(
        dialog === 'user'
          ? inviteMode
            ? 'Account created and invitation requested. Assign a role to give access.'
            : 'Teammate added. Assign a role to give them access. No invitation email was sent.'
          : 'Role created. It grants access only after you assign it.',
      );
      setVersion((x) => x + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save');
    } finally {
      setBusy(false);
    }
  }
  async function account() {
    if (!selected) return;
    setRoleBusy(true);
    setRoleError('');
    try {
      await api(`/users/${selected.id}/${selected.disabled ? 'enable' : 'disable'}`, {});
      setSelected(null);
      setVersion((x) => x + 1);
      setNotice(
        selected.disabled
          ? 'Account enabled. The teammate must sign in again.'
          : 'Account disabled and existing sessions revoked.',
      );
    } catch (e) {
      setRoleError(e instanceof Error ? e.message : 'Could not update account');
    } finally {
      setRoleBusy(false);
    }
  }
  async function resendInvite() {
    if (!selected) return;
    setRoleBusy(true);
    setRoleError('');
    try {
      await api(`/users/${selected.id}/invite`, {});
      setNotice('Invitation requested. The link expires and is valid once.');
    } catch (e) {
      setRoleError(e instanceof Error ? e.message : 'Could not request invitation');
    } finally {
      setRoleBusy(false);
    }
  }
  async function roleAction(roleId: string, revoke = false) {
    if (!selected) return;
    setRoleBusy(true);
    setRoleError('');
    try {
      await api(`/users/roles/${revoke ? 'revoke' : 'assign'}`, {
        user_id: selected.id,
        role_id: roleId,
      });
      setVersion((x) => x + 1);
      setNotice(revoke ? 'Role removed.' : 'Role assigned.');
    } catch (e) {
      setRoleError(e instanceof Error ? e.message : 'Could not update role');
    } finally {
      setRoleBusy(false);
    }
  }
  async function loadRoles() {
    setRoleBusy(true);
    setRoleError('');
    try {
      const data = await api<Role[]>(`/users/roles?limit=50&offset=${roles.length}`);
      setRoles((old) => [...old, ...data]);
      setMoreRoles(data.length === 50);
    } catch (e) {
      setRoleError(e instanceof Error ? e.message : 'Could not load roles');
    } finally {
      setRoleBusy(false);
    }
  }
  if (!mayAdminister(permissions))
    return (
      <>
        <WorkspaceHeader title="Team & access" />
        <Panel title="Access restricted">
          <p>{t('Your role does not have access to team administration.')}</p>
        </Panel>
      </>
    );
  return (
    <>
      <WorkspaceHeader
        title="Team & access"
        description="Add teammates and give each person the access they need."
      />
      {notice && (
        <p className="form-note" role="status">
          {t(notice)}
        </p>
      )}
      {error && !dialog && (
        <p className="form-error" role="alert">
          {t(error)}
          <button className="text-button" onClick={() => setVersion((x) => x + 1)}>
            {t('Try again')}
          </button>
        </p>
      )}
      <Panel title="Teammates">
        <div className="table-tools">
          {canRead && (
            <>
              <label className="search-field">
                {t('Search teammates')}
                <input
                  aria-label={t('Search teammates')}
                  value={query}
                  maxLength={200}
                  placeholder={t('Name or email')}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    setPage(0);
                  }}
                />
              </label>
              <label>
                {t('Account status')}
                <select
                  value={disabled}
                  onChange={(e) => {
                    setDisabled(e.target.value);
                    setPage(0);
                  }}
                >
                  <option value="">{t('All accounts')}</option>
                  <option value="false">{t('Active')}</option>
                  <option value="true">{t('Disabled')}</option>
                </select>
              </label>
            </>
          )}
          {can('corebase.users.manage') && (
            <button
              className="primary"
              onClick={() => {
                setError('');
                setDialog('user');
                setInviteMode(false);
              }}
            >
              {t('Add teammate')}
            </button>
          )}
          {canManage && (
            <button className="secondary" onClick={() => void openRoleForm()} disabled={busy}>
              {t('Create role')}
            </button>
          )}
        </div>
        {!canRead ? (
          <p className="muted">{t('Your role cannot view the team directory.')}</p>
        ) : busy || query !== delayed ? (
          <p role="status">{t('Loading teammates…')}</p>
        ) : (
          !error && (
            <>
              <TableScroll label="Teammates">
                <table>
                  <thead>
                    <tr>
                      <th>{t('Name')}</th>
                      <th>{t('Email')}</th>
                      <th>{t('Status')}</th>
                      <th>{t('Details')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr key={String(row.id)}>
                        <td>
                          {String(row.display_name)}
                          {row.id === user.user_id ? t(' (you)') : ''}
                        </td>
                        <td>{String(row.email)}</td>
                        <td>{row.disabled ? t('Disabled') : t('Active')}</td>
                        <td>
                          <button className="text-button" onClick={() => setSelected(row)}>
                            {t('Manage')}
                            <span className="sr-only"> {String(row.display_name)}</span>
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableScroll>
              {!rows.length && <p className="muted">{t('No teammates match this search.')}</p>}
            </>
          )
        )}
        {canRead && (
          <nav className="pagination" aria-label={t('Team pages')}>
            <button
              className="secondary"
              disabled={!page || busy}
              onClick={() => setPage((x) => x - 1)}
            >
              {t('Previous')}
            </button>
            <span>
              {t('Page') + ' '}
              {page + 1}
            </span>
            <button
              className="secondary"
              disabled={!next || busy || !!error || query !== delayed}
              onClick={() => setPage((x) => x + 1)}
            >
              {t('Next')}
            </button>
          </nav>
        )}
      </Panel>
      {canRoles && (
        <Panel title="Roles">
          <p className="muted">
            {t(
              'Roles add together. Module activation and consent still apply to every permission.',
            )}
          </p>
          {roleError && !selected && (
            <p className="form-error" role="alert">
              {t(roleError)}
            </p>
          )}
          <div className="work-list">
            {roles.map((role) => (
              <div className="work-item" key={role.id}>
                <strong>{roleLabel(role.name)}</strong>
                <span className="muted">
                  {role.name === 'tenant_admin'
                    ? t('Full workspace administration')
                    : (role.description ?? t('Custom access role'))}
                </span>
                <button className="text-button" onClick={() => setInspectedRole(role)}>
                  {t('View permissions')}
                  <span className="sr-only"> {roleLabel(role.name)}</span>
                </button>
              </div>
            ))}
          </div>
          {moreRoles && (
            <button className="secondary" disabled={roleBusy} onClick={() => void loadRoles()}>
              {t('Load more roles')}
            </button>
          )}
        </Panel>
      )}
      {dialog && (
        <Modal
          title={dialog === 'user' ? 'Add teammate' : 'Create role'}
          onClose={() => {
            if (!busy) {
              setDialog('');
              setError('');
            }
          }}
        >
          <form onSubmit={(e) => void create(e)}>
            {error && (
              <p className="form-error" role="alert">
                {t(error)}
              </p>
            )}
            <fieldset className="workflow-controls" disabled={busy}>
              {dialog === 'user' ? (
                <>
                  <p className="muted">
                    {t(
                      'Create a sign-in account. New accounts start without roles. Email invitations require SMTP to be configured.',
                    )}
                  </p>
                  <label>
                    {t('Name')}
                    <input name="display_name" required maxLength={200} autoComplete="name" />
                  </label>
                  <label>
                    {t('Email')}
                    <input
                      name="email"
                      type="email"
                      required
                      maxLength={320}
                      autoComplete="email"
                    />
                  </label>
                  <label className="permission-choice">
                    <input
                      type="checkbox"
                      checked={inviteMode}
                      onChange={(e) => setInviteMode(e.target.checked)}
                    />
                    {t('Send an email invitation')}
                  </label>
                  <label>
                    {t('Initial password')}
                    <input
                      name="password"
                      type="password"
                      required={!inviteMode}
                      minLength={8}
                      maxLength={200}
                      autoComplete="new-password"
                      disabled={inviteMode}
                    />
                  </label>
                </>
              ) : (
                <>
                  <label>
                    {t('Role name')}
                    <input name="name" required maxLength={100} />
                  </label>
                  <label>
                    {t('Description')}
                    <textarea name="description" maxLength={500} rows={2} />
                  </label>
                  <p className="muted">
                    {t(
                      'Select the permissions this role needs. You can grant only permissions currently available to your account.',
                    )}
                  </p>
                  <div className="form-actions">
                    {roleTemplates(catalog).map((template) => (
                      <button
                        type="button"
                        className="secondary"
                        key={template.name}
                        onClick={() => setChecked([...template.permissions])}
                      >
                        {t('Start with') + ' '}
                        {t(template.name)}
                      </button>
                    ))}
                  </div>
                  <div className="permission-options">
                    {catalog.map((key) => (
                      <label className="permission-choice" key={key}>
                        <input
                          type="checkbox"
                          checked={checked.includes(key)}
                          onChange={(e) =>
                            setChecked((old) =>
                              e.target.checked ? [...old, key] : old.filter((p) => p !== key),
                            )
                          }
                        />
                        <span>{permissionLabel(key)}</span>
                      </label>
                    ))}
                  </div>
                </>
              )}
              <button className="primary" disabled={busy || (dialog === 'role' && !checked.length)}>
                {busy ? t('Saving…') : dialog === 'user' ? t('Create account') : t('Create role')}
              </button>
            </fieldset>
          </form>
        </Modal>
      )}
      {selected && (
        <Modal
          title={String(selected.display_name)}
          onClose={() => {
            if (!roleBusy) setSelected(null);
          }}
        >
          <p>{String(selected.email)}</p>
          {roleError && (
            <p className="form-error" role="alert">
              {t(roleError)}
            </p>
          )}
          <fieldset className="workflow-controls" disabled={roleBusy}>
            {canRoles && (
              <>
                <h3>{t('Assigned roles')}</h3>
                {!roleBusy && !roleError && !assigned.length && (
                  <p className="muted">
                    {t('No roles assigned. This teammate has no role-based access.')}
                  </p>
                )}
                {assigned.map((role) => (
                  <div className="work-item" key={role.id}>
                    <span>{roleLabel(role.name)}</span>
                    {canManage && selected.id !== user.user_id && (
                      <button
                        className="text-button"
                        onClick={() => void roleAction(role.id, true)}
                      >
                        {t('Remove role')}
                        <span className="sr-only"> {roleLabel(role.name)}</span>
                      </button>
                    )}
                  </div>
                ))}
                {canManage && !selected.disabled && (
                  <>
                    <label>
                      {t('Assign another role')}
                      <select
                        value={selectedRole}
                        onChange={(e) => setSelectedRole(e.target.value)}
                      >
                        <option value="">{t('Choose a role')}</option>
                        {roles
                          .filter((r) => !assigned.some((a) => a.id === r.id))
                          .map((r) => (
                            <option key={r.id} value={r.id}>
                              {r.name === 'tenant_admin'
                                ? t('Workspace administrator — full access')
                                : r.name}
                            </option>
                          ))}
                      </select>
                    </label>
                    {selectedRole && (
                      <p className="form-note">
                        {roles.find((r) => r.id === selectedRole)?.description ??
                          t('This grants all permissions carried by the selected role.')}
                      </p>
                    )}
                    {selectedRole && (
                      <div className="role-preview">
                        {previewBusy ? (
                          <p role="status">{t('Loading permissions…')}</p>
                        ) : previewError ? (
                          <p className="form-error" role="alert">
                            {t(previewError)}
                          </p>
                        ) : (
                          <>
                            <p>{t('Permissions granted by this role:')}</p>
                            <ul>
                              {rolePermissions.map((key) => (
                                <li key={key}>{permissionLabel(key)}</li>
                              ))}
                            </ul>
                          </>
                        )}
                      </div>
                    )}
                    {moreRoles && (
                      <button
                        className="secondary"
                        disabled={roleBusy}
                        onClick={() => void loadRoles()}
                      >
                        {t('Load more roles')}
                      </button>
                    )}
                    <button
                      className="primary"
                      disabled={!selectedRole || roleBusy || previewBusy || !!previewError}
                      onClick={() => void roleAction(selectedRole)}
                    >
                      {t('Assign role')}
                    </button>
                  </>
                )}
              </>
            )}
            {can('corebase.users.manage') && selected.id !== user.user_id && (
              <details>
                <summary>{t('Account access')}</summary>
                {!selected.disabled && (
                  <button
                    className="secondary"
                    disabled={roleBusy}
                    onClick={() => void resendInvite()}
                  >
                    {t('Send sign-in invitation')}
                  </button>
                )}
                <p className="muted">
                  {selected.disabled
                    ? t('Enabling allows a new sign-in. Previous sessions remain revoked.')
                    : t(
                        'Disabling prevents sign-in and revokes existing sessions. Records are retained.',
                      )}
                </p>
                <button className="secondary" onClick={() => void account()}>
                  {selected.disabled ? t('Enable account') : t('Disable account')}
                </button>
              </details>
            )}
          </fieldset>
        </Modal>
      )}
      {inspectedRole && (
        <Modal
          title={t('{0} permissions', roleLabel(inspectedRole.name))}
          onClose={() => setInspectedRole(null)}
        >
          {previewBusy ? (
            <p role="status">{t('Loading permissions…')}</p>
          ) : previewError ? (
            <p className="form-error" role="alert">
              {t(previewError)}
            </p>
          ) : (
            <ul className="role-preview">
              {rolePermissions.map((key) => (
                <li key={key}>{permissionLabel(key)}</li>
              ))}
            </ul>
          )}
        </Modal>
      )}
    </>
  );
}
