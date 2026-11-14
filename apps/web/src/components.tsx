import { TableScroll } from './table-scroll';
import { useEffect, useId, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { api, download } from './api';
import type { DataRow } from './api';
import type { ModuleId } from './design';
import { Icon, Logo, ModuleIcon } from './icons';
import { InlineCustomer } from './customers';
import { LanguageSelect, useLanguage } from './language';
import { ModuleFirstSteps } from './getting-started';

function heading(key: string) {
  return (
    (
      {
        display_name: 'Name',
        deactivated: 'Status',
        created_at: 'Created',
        updated_at: 'Updated',
        party_kind: 'Type',
      } as Record<string, string>
    )[key] ?? key.replaceAll('_', ' ')
  );
}
function displayValue(
  key: string,
  value: unknown,
  language: string,
  t: (text: string) => string,
  preview: boolean,
) {
  if (key === 'deactivated') return t(value ? 'Inactive' : 'Active');
  if (typeof value === 'boolean') return t(value ? 'Yes' : 'No');
  if (key.endsWith('_at') && typeof value === 'string') {
    const date = new Date(value.replace(' ', 'T'));
    if (!Number.isNaN(date.getTime()))
      return date.toLocaleString(language, { dateStyle: 'medium', timeStyle: 'short' });
  }
  const text = String(value ?? '—');
  return preview || key === 'party_kind' ? t(text) : text;
}

export function WorkspaceHeader({
  title,
  module,
  description,
  actions,
  children,
}: {
  title: string;
  module?: ModuleId;
  description?: string;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  const { t } = useLanguage();
  return (
    <header className="module-heading">
      <div className="module-heading-row">
        <div className="module-title">
          {module && <ModuleIcon kind={module} small />}
          <div>
            <h1>{t(title)}</h1>
            {description && <p className="muted">{t(description)}</p>}
          </div>
        </div>
        {actions}
      </div>
      {children}
      {module && <ModuleFirstSteps module={module} />}
    </header>
  );
}

export function Panel({
  title,
  children,
  className = '',
}: {
  title: string;
  children: ReactNode;
  className?: string;
}) {
  const { t } = useLanguage();
  return (
    <section className={`card panel ${className}`}>
      <h2>{t(title)}</h2>
      {children}
    </section>
  );
}
export function Empty({
  title,
  text,
  action,
  compact = false,
  actionLabel = 'Back to workspace',
}: {
  title: string;
  text: string;
  action?: () => void;
  compact?: boolean;
  actionLabel?: string;
}) {
  const { t } = useLanguage();
  return (
    <div className={`empty ${compact ? 'compact' : ''}`}>
      <h3>{t(title)}</h3>
      <p>{t(text)}</p>
      {action && (
        <button className="primary" onClick={action}>
          {t(actionLabel)}
        </button>
      )}
    </div>
  );
}
export function Login({ error, onLogin }: { error: string; onLogin: () => Promise<void> }) {
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState(error);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setFailure('');
    const values = Object.fromEntries(new FormData(e.currentTarget));
    try {
      await api('/auth/login', values);
      await onLogin();
    } catch (err) {
      setFailure(err instanceof Error ? err.message : 'Could not sign in');
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="login-page">
      <Logo />
      <form className="card login-card" onSubmit={(e) => void submit(e)}>
        <h1>{t('Welcome to CoreBase')}</h1>
        <p className="muted">{t('Your business. One connected workspace.')}</p>
        {new URLSearchParams(location.search).get('passwordChanged') === '1' && (
          <p className="form-note" role="status">
            {t('Password changed. Sign in with your new password.')}
          </p>
        )}
        {failure && (
          <p className="form-error" role="alert">
            {failure}
          </p>
        )}
        <label>
          {t('Company workspace')}
          <input name="tenant_slug" autoComplete="organization" required maxLength={100} />
        </label>
        <label>
          {t('Email')}
          <input name="email" type="email" autoComplete="username" required maxLength={320} />
        </label>
        <label>
          {t('Password')}
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            required
            maxLength={200}
          />
        </label>
        <button className="primary" disabled={busy}>
          {t(busy ? 'Signing in…' : 'Sign in')}
        </button>
        <a className="preview-entry" href="/app/?preview=1">
          {t('Explore the design preview')}
        </a>
        <a className="preview-entry" href="/app/recover">
          {t('Forgot your password?')}
        </a>
        <LanguageSelect />
      </form>
    </div>
  );
}

export function Chart({ kind }: { kind: ModuleId }) {
  const { t, language } = useLanguage();
  if (kind === 'crm')
    return (
      <div className="pipeline-chart">
        <div
          className="pipeline-bar"
          role="img"
          aria-label={t(
            'Lead 40 percent, Qualified 30 percent, Proposal 20 percent, Negotiation 10 percent',
          )}
        >
          {[40, 30, 20, 10].map((v, i) => (
            <span key={i} className={`color-${i}`} style={{ width: `${v}%` }} />
          ))}
        </div>
        <div className="chart-legend columns">
          {['Lead', 'Qualified', 'Proposal', 'Negotiation'].map((x, i) => (
            <div key={x}>
              <span className={`dot color-${i}`} />
              {t(x)}
              <strong>{[40, 30, 20, 10][i]}%</strong>
            </div>
          ))}
        </div>
      </div>
    );
  if (kind === 'dashboard')
    return (
      <div className="line-chart">
        <span className="chart-caption">{t('Illustrative 12-month series')}</span>
        <svg
          viewBox="0 0 820 180"
          role="img"
          aria-label={t('Illustrative revenue growth from November to October')}
          preserveAspectRatio="none"
        >
          {[40, 76, 112, 148].map((y) => (
            <path key={y} d={`M0 ${y}H820`} stroke="#2b2b3b" />
          ))}
          <path
            d="M10 140C70 130 77 129 115 134S180 118 225 112 288 105 330 110 395 90 435 83 488 74 520 80 565 88 605 72 700 49 810 28"
            stroke="#8c6a87"
            strokeWidth="3"
            fill="none"
          />
        </svg>
        <div className="month-labels">
          {Array.from({ length: 12 }, (_, i) => (i + 10) % 12).map((month) => (
            <span key={month}>
              {new Date(Date.UTC(2026, month, 1)).toLocaleDateString(language, {
                month: 'short',
                timeZone: 'UTC',
              })}
            </span>
          ))}
        </div>
      </div>
    );
  if (kind === 'automation')
    return (
      <div className="channel-chart">
        {['WhatsApp', 'Email', 'SMS', 'In-App'].map((x, i) => (
          <div key={x}>
            <span>{t(x)}</span>
            <div className="track">
              <span style={{ width: `${[45, 30, 15, 10][i]}%` }} />
            </div>
            <strong>{[45, 30, 15, 10][i]}%</strong>
          </div>
        ))}
      </div>
    );
  if (kind === 'hr' || kind === 'helpdesk') {
    const labels =
      kind === 'hr'
        ? ['IT', 'Sales', 'Marketing', 'Operations']
        : ['Software', 'Hardware', 'Billing', 'Access/Login'];
    return (
      <div className={`donut-layout ${kind}`}>
        <div
          className="donut"
          style={{
            background:
              kind === 'hr'
                ? '#58435e'
                : 'conic-gradient(#8c6a87 0 40%,#7c36ef 40% 70%,#08b0cc 70% 90%,#10b88d 90% 100%)',
          }}
          role="img"
          aria-label={labels
            .map((x, i) =>
              t('{0} {1} percent', t(x), (kind === 'hr' ? [40, 25, 20, 15] : [40, 30, 20, 10])[i]),
            )
            .join(', ')}
        >
          <span>{kind === 'hr' ? t('Departments') : t('Categories')}</span>
        </div>
        <div className="chart-legend">
          {labels.map((x, i) => (
            <div key={x}>
              <span className={`dot color-${i}`} />
              {t(x)}
              <strong>{(kind === 'hr' ? [40, 25, 20, 15] : [40, 30, 20, 10])[i]}%</strong>
            </div>
          ))}
        </div>
      </div>
    );
  }
  return (
    <Empty title="Ready for your data" text="Your connected reports will appear here." compact />
  );
}

export function Records({
  title,
  rows,
  onAdd,
  canCreate,
  previewMode,
  onView,
  remote,
  controls,
  toolbarActions,
}: {
  title: string;
  rows: DataRow[];
  onAdd: () => void;
  canCreate: boolean;
  previewMode: boolean;
  onView?: (row: DataRow) => void;
  controls?: ReactNode;
  toolbarActions?: ReactNode;
  remote?: {
    query: string;
    onQuery: (query: string) => void;
    page: number;
    onPage: (page: number) => void;
    hasNext: boolean;
    busy: boolean;
    error: string;
    filtered: boolean;
    onReset: () => void;
  };
}) {
  const { t, language } = useLanguage();
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState('');
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<DataRow | null>(null);
  const filtered = remote
    ? rows
    : rows
        .filter((row) => Object.values(row).join(' ').toLowerCase().includes(query.toLowerCase()))
        .sort((a, b) => (sort ? String(a[sort] ?? '').localeCompare(String(b[sort] ?? '')) : 0));
  const keys = [...new Set(rows.flatMap(Object.keys))]
    .filter((k) => k !== 'id' && !k.endsWith('_id'))
    .slice(0, 5);
  const visible = remote ? filtered : filtered.slice(page * 10, page * 10 + 10);
  const currentPage = remote?.page ?? page;
  useEffect(() => {
    setPage(0);
    setQuery('');
    setSelected(null);
  }, [title]);
  return (
    <Panel title={title}>
      <div className="table-tools">
        <label className="search-field">
          <Icon name="search" />
          <input
            aria-label={t('Search {0}', t(title))}
            placeholder={t('Search {0}…', t(title).toLocaleLowerCase())}
            value={remote?.query ?? query}
            maxLength={remote ? 200 : undefined}
            onChange={(e) => {
              if (remote) remote.onQuery(e.target.value);
              else setQuery(e.target.value);
              setPage(0);
            }}
          />
        </label>
        <span className="muted">
          {filtered.length} {remote ? t('records on this page') : t('loaded records')}
        </span>
        {canCreate && (
          <button className="primary" onClick={onAdd}>
            <Icon name="plus" />
            {t('Add new')}
          </button>
        )}
        {toolbarActions}
        <button
          className="secondary"
          disabled={!rows.length || remote?.busy}
          onClick={() => download(filtered, title.toLowerCase())}
        >
          <Icon name="download" />
          {remote ? t('Export page') : t('Export')}
        </button>
      </div>
      {controls}
      {remote?.error && (
        <p className="form-error" role="alert">
          {t(remote.error)}
        </p>
      )}
      {remote?.busy ? (
        <p className="loading" role="status">
          {t('Loading records…')}
        </p>
      ) : remote?.error ? null : !rows.length && remote && (remote.filtered || remote.page > 0) ? (
        <Empty
          title="No matching records"
          text="Try a different search or clear the filters to see more records."
          action={remote.onReset}
          actionLabel="Clear search and filters"
          compact
        />
      ) : !rows.length ? (
        <Empty
          title={t('No {0} yet', t(title).toLocaleLowerCase())}
          text={
            previewMode
              ? 'This section is ready for your next design detail.'
              : title === 'Tasks'
                ? 'Open a contact or deal to log calls, notes and meetings in its activity history.'
                : canCreate
                  ? 'Add your first record to start tracking work here.'
                  : 'Records shared with your account will appear here.'
          }
          action={canCreate ? onAdd : undefined}
          actionLabel={
            title === 'Contacts'
              ? 'Add a contact'
              : title === 'Deals / Pipeline'
                ? 'Add a deal'
                : title === 'Companies' || title === 'Customers'
                  ? 'Add a customer'
                  : 'Add a ticket'
          }
          compact
        />
      ) : (
        <TableScroll label={title}>
          <table>
            <thead>
              <tr>
                {keys.map((k) => (
                  <th key={k}>
                    {remote ? (
                      heading(k)
                    ) : (
                      <button onClick={() => setSort(k)}>
                        {t(heading(k))}
                        {sort === k ? ' ↑' : ''}
                      </button>
                    )}
                  </th>
                ))}
                <th>{t('Details')}</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((row, i) => (
                <tr key={String(row.id ?? i)}>
                  {keys.map((k) => (
                    <td key={k}>
                      {['status', 'priority', 'stage'].includes(k) ? (
                        <span className={`status status-${String(row[k]).toLowerCase()}`}>
                          {t(String(row[k] ?? '—').replaceAll('_', ' '))}
                        </span>
                      ) : (
                        displayValue(k, row[k], language, t, previewMode)
                      )}
                    </td>
                  ))}
                  <td>
                    <button
                      className="text-button"
                      onClick={() => (onView ? onView(row) : setSelected(row))}
                    >
                      {t('View')}
                      <span className="sr-only">
                        {' '}
                        {String(row.title ?? row.name ?? row.display_name ?? row.id)}
                      </span>
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!visible.length && (
            <p className="empty-search">{t('No matching records. Try a different search.')}</p>
          )}
        </TableScroll>
      )}
      <nav className="pagination" aria-label={t('{0} pages', t(title))}>
        <button
          className="secondary"
          disabled={currentPage === 0 || remote?.busy}
          onClick={() => (remote ? remote.onPage(currentPage - 1) : setPage((x) => x - 1))}
        >
          {t('Previous')}
        </button>
        <span>
          {t('Page') + ' '}
          {currentPage + 1}
          {remote ? '' : t(' of {0}', Math.max(1, Math.ceil(filtered.length / 10)))}
        </span>
        <button
          className="secondary"
          disabled={
            remote
              ? !remote.hasNext || remote.busy || !!remote.error
              : (page + 1) * 10 >= filtered.length
          }
          onClick={() => (remote ? remote.onPage(currentPage + 1) : setPage((x) => x + 1))}
        >
          {t('Next')}
        </button>
      </nav>
      {selected && (
        <Modal
          titleIsRecord
          title={String(
            selected.title ?? selected.display_name ?? selected.name ?? t('Record details'),
          )}
          onClose={() => setSelected(null)}
        >
          <dl className="details">
            {Object.entries(selected).map(([k, v]) => (
              <div key={k}>
                <dt>{t(heading(k))}</dt>
                <dd>
                  {['status', 'priority', 'stage'].includes(k)
                    ? t(String(v ?? '—').replaceAll('_', ' '))
                    : displayValue(k, v, language, t, previewMode)}
                </dd>
              </div>
            ))}
          </dl>
        </Modal>
      )}
    </Panel>
  );
}

export function Modal({
  title,
  titleIsRecord = false,
  onClose,
  children,
}: {
  title: string;
  titleIsRecord?: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const { t } = useLanguage();
  const ref = useRef<HTMLDialogElement>(null);
  const headingId = useId();
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialog?.showModal();
    return () => {
      dialog?.close();
      if (previous?.isConnected) previous.focus();
      else document.getElementById('main')?.focus();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={headingId}
      className="modal"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target !== e.currentTarget) return;
        const { left, right, top, bottom } = e.currentTarget.getBoundingClientRect();
        if (e.clientX < left || e.clientX >= right || e.clientY < top || e.clientY >= bottom) {
          onClose();
        }
      }}
    >
      <div className="modal-heading">
        <h2 id={headingId}>{titleIsRecord ? title : t(title)}</h2>
        <button
          type="button"
          className="icon-button"
          aria-label={t('Close dialog')}
          onClick={onClose}
        >
          <Icon name="close" />
        </button>
      </div>
      {children}
    </dialog>
  );
}

export function ActionDialog({
  title,
  module,
  previewMode,
  onClose,
  onSaved,
  permissions = [],
}: {
  title: string;
  module: ModuleId;
  previewMode: boolean;
  onClose: () => void;
  onSaved: (row?: DataRow) => void;
  permissions?: string[];
}) {
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [options, setOptions] = useState<{ parties: DataRow[]; companies: DataRow[] }>({
    parties: [],
    companies: [],
  });
  const key = useRef(crypto.randomUUID());
  const customerForm = title === 'Add Customer' || title === 'Add Organization';
  const [partyId, setPartyId] = useState('');
  const [creatingCustomer, setCreatingCustomer] = useState(false);
  const supported =
    customerForm || ['Add New Contact', 'Create Deal', 'Create New Ticket'].includes(title);
  useEffect(() => {
    if (previewMode || !supported || customerForm) return;
    let active = true;
    Promise.all([
      api<DataRow[]>('/foundation/parties?limit=200'),
      title === 'Create New Ticket' ? api<DataRow[]>('/companies?limit=200') : Promise.resolve([]),
    ])
      .then(([parties, companies]) => {
        if (active) setOptions({ parties, companies });
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not load form options');
      });
    return () => {
      active = false;
    };
  }, [title, previewMode, supported, customerForm]);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError('');
    const values = Object.fromEntries(new FormData(e.currentTarget));
    try {
      if (previewMode) {
        onSaved({ id: crypto.randomUUID(), ...values, status: 'Draft' } as DataRow);
        return;
      }
      if (customerForm) await api('/foundation/parties', values);
      else if (title === 'Add New Contact') {
        if (values.account_party_id === '') delete values.account_party_id;
        await api('/crm/contacts', values);
      } else if (title === 'Create Deal') await api('/crm/deals', values);
      else if (title === 'Create New Ticket')
        await api('/helpdesk/tickets', { ...values, source_channel: 'web' }, key.current);
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={title} onClose={onClose}>
      {!supported && !previewMode ? (
        <>
          <p className="muted">
            {t(
              'This action is not connected to an API yet. Your existing data has not been changed.',
            )}
          </p>
          <button className="secondary" onClick={onClose}>
            {t('Close')}
          </button>
        </>
      ) : (
        <form onSubmit={(e) => void submit(e)}>
          {previewMode && (
            <p className="form-note">
              {t('Design preview only. This does not create a real')}{' '}
              {module === 'automation' ? t('campaign') : t('business record')}.
            </p>
          )}
          {error && (
            <p className="form-error" role="alert">
              {t(error)}
            </p>
          )}
          <fieldset className="workflow-controls" disabled={busy}>
            <label>
              {title === 'Add New Contact'
                ? t('Contact name')
                : customerForm
                  ? t('Customer name')
                  : title === 'Create New Ticket'
                    ? t('Ticket title')
                    : t('Name / title')}
              <input
                autoFocus
                name={
                  customerForm ? 'name' : title === 'Add New Contact' ? 'display_name' : 'title'
                }
                maxLength={title === 'Create New Ticket' ? 255 : 300}
                required
              />
            </label>
            {customerForm && (
              <label>
                {t('Customer type')}
                <select
                  name="party_kind"
                  defaultValue="organization"
                  disabled={title === 'Add Organization'}
                >
                  {title === 'Add Organization' ? (
                    <option value="organization">{t('Organization')}</option>
                  ) : (
                    <>
                      <option value="organization">{t('Organization')}</option>
                      <option value="person">{t('Person')}</option>
                    </>
                  )}
                </select>
                {title === 'Add Organization' && (
                  <input type="hidden" name="party_kind" value="organization" />
                )}
              </label>
            )}
            {!previewMode && supported && !customerForm && (
              <div>
                <label>
                  {title === 'Create New Ticket' || title === 'Create Deal'
                    ? t('Customer')
                    : t('Person or organization')}
                  <select
                    name={title === 'Create New Ticket' ? 'customer_party_id' : 'party_id'}
                    required
                    value={partyId}
                    onChange={(e) => setPartyId(e.target.value)}
                  >
                    <option value="">{t('Choose an existing person or organization')}</option>
                    {options.parties
                      .filter((p) => !p.deactivated)
                      .map((p) => (
                        <option key={String(p.id)} value={String(p.id)}>
                          {String(p.name)}
                        </option>
                      ))}
                  </select>
                </label>
                {permissions.includes('corebase.foundation.parties.manage') && (
                  <InlineCustomer
                    onBusy={setCreatingCustomer}
                    onCreated={(row) => {
                      setOptions((old) => ({ ...old, parties: [...old.parties, row] }));
                      setPartyId(String(row.id));
                    }}
                  />
                )}
              </div>
            )}
            {!previewMode && title === 'Add New Contact' && (
              <label>
                {t('Customer organization (optional)')}
                <select name="account_party_id">
                  <option value="">{t('No organization')}</option>
                  {options.parties
                    .filter((p) => !p.deactivated && p.party_kind === 'organization')
                    .map((p) => (
                      <option key={String(p.id)} value={String(p.id)}>
                        {String(p.name)}
                      </option>
                    ))}
                </select>
              </label>
            )}
            {title === 'Create New Ticket' && (
              <>
                <label>
                  {t('Description')}
                  <textarea name="description" required rows={4} />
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
                {!previewMode && (
                  <label>
                    {t('Company')}
                    <select name="company_id" required>
                      <option value="">{t('Choose a company')}</option>
                      {options.companies.map((p) => (
                        <option key={String(p.id)} value={String(p.id)}>
                          {String(p.name)}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </>
            )}
            {title === 'Create Deal' && (
              <>
                <label>
                  {t('Expected value')}
                  <input
                    name="expected_value"
                    inputMode="decimal"
                    pattern="[0-9]+([.][0-9]{1,6})?"
                    placeholder="50000.00"
                    required
                  />
                </label>
                <label>
                  {t('Currency')}
                  <input
                    name="currency"
                    defaultValue="AZN"
                    pattern="[A-Z]{3}"
                    maxLength={3}
                    required
                  />
                </label>
              </>
            )}
            {!supported && previewMode && (
              <label>
                {t('Notes')}
                <textarea name="notes" rows={3} />
              </label>
            )}
          </fieldset>
          <div className="form-actions">
            <button type="button" className="secondary" onClick={onClose}>
              {t('Cancel')}
            </button>
            <button className="primary" disabled={busy || creatingCustomer}>
              {busy ? t('Saving…') : previewMode ? t('Save to preview') : t('Save')}
            </button>
          </div>
        </form>
      )}
    </Modal>
  );
}
