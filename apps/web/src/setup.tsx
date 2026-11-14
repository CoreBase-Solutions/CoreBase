import { Localized, useLanguage } from './language';
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import type { DataRow, Workspace } from './api';
import { Panel } from './components';
import { mayAdminister } from './features';

export function WorkspaceSetup({
  workspace,
  navigate,
}: {
  workspace: Workspace;
  navigate: (page: string, tab?: string) => void;
}) {
  const canCompany = workspace.permissions.some((p) =>
    ['corebase.tenancy.read', 'corebase.tenancy.manage'].includes(p),
  );
  const customerModule = workspace.modules.includes('helpdesk')
    ? 'helpdesk'
    : workspace.modules.includes('crm')
      ? 'crm'
      : '';
  if (!canCompany && !mayAdminister(workspace.permissions)) return null;
  return (
    <Panel title="Workspace setup">
      <p className="muted">
        <Localized
          text={
            'Start with your company, customers and teammates. These settings apply across your business.'
          }
        />
      </p>
      <div className="quick-actions">
        {canCompany && (
          <button onClick={() => navigate('company')}>
            <Localized text={'Set up your company'} />
          </button>
        )}
        {customerModule && workspace.permissions.includes('corebase.foundation.parties.read') && (
          <button
            onClick={() =>
              navigate(customerModule, customerModule === 'crm' ? 'Companies' : 'Customers')
            }
          >
            <Localized text={'Add or import customers'} />
          </button>
        )}
        {mayAdminister(workspace.permissions) && (
          <button onClick={() => navigate('settings')}>
            <Localized text={'Set up your team and access'} />
          </button>
        )}
        {workspace.permissions.includes('corebase.modules.read') && (
          <a href="/modules-ui">
            <Localized text={'Review module availability'} />
          </a>
        )}
      </div>
    </Panel>
  );
}

export function CompanySetup({ permissions }: { permissions: string[] }) {
  const { t } = useLanguage();
  const read = permissions.includes('corebase.tenancy.read'),
    manage = permissions.includes('corebase.tenancy.manage');
  const [rows, setRows] = useState<DataRow[]>([]);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  useEffect(() => {
    if (!read) return;
    let active = true;
    api<DataRow[]>('/companies?limit=25')
      .then((data) => {
        if (active) {
          setRows(data);
          setMore(data.length === 25);
        }
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not load companies');
      });
    return () => {
      active = false;
    };
  }, [read]);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      values = Object.fromEntries(new FormData(form));
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const row = await api<DataRow>('/companies', values);
      if (!more) setRows((old) => [...old, row]);
      form.reset();
      setNotice('Company added. It is now available in business forms.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save company');
    } finally {
      setBusy(false);
    }
  }
  async function load() {
    setBusy(true);
    setError('');
    try {
      const data = await api<DataRow[]>(`/companies?limit=25&offset=${rows.length}`);
      setRows((old) => [...old, ...data]);
      setMore(data.length === 25);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load companies');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel title="Your companies">
      {!read && !manage ? (
        <p>{t('Your role cannot access company setup.')}</p>
      ) : (
        <>
          {error && (
            <p className="form-error" role="alert">
              {t(error)}
            </p>
          )}
          {notice && <p role="status">{t(notice)}</p>}
          {read && (
            <>
              <div className="work-list">
                {rows.map((row) => (
                  <div className="work-item" key={String(row.id)}>
                    <strong>{String(row.name)}</strong>
                    <span>{String(row.currency ?? 'Currency not set')}</span>
                  </div>
                ))}
              </div>
              {!rows.length && !error && (
                <p className="muted">
                  {t('Add your first company to start using business forms.')}
                </p>
              )}
              {more && (
                <button className="secondary" disabled={busy} onClick={() => void load()}>
                  {t('Load more companies')}
                </button>
              )}
            </>
          )}
          {manage && (
            <form className="settings-form" onSubmit={(e) => void submit(e)}>
              <h3>{t('Add a company')}</h3>
              <fieldset className="workflow-controls" disabled={busy}>
                <label>
                  {t('Company name')}
                  <input name="name" required maxLength={200} />
                </label>
                <label>
                  <Localized text={'Currency'} />
                  <input
                    name="currency"
                    defaultValue="AZN"
                    pattern="[A-Z]{3}"
                    required
                    maxLength={3}
                  />
                </label>
                <button className="primary">{busy ? t('Saving…') : t('Add company')}</button>
              </fieldset>
            </form>
          )}
        </>
      )}
    </Panel>
  );
}
