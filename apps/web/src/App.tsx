import { lazy, Suspense, useEffect, useState } from 'react';
import { api, ApiError, download } from './api';
import type { DataRow, User, Workspace } from './api';
import { designs, launcher, samples } from './design';
import type { ModuleId, Metric } from './design';
import { Icon, Logo, ModuleIcon } from './icons';
import { Panel, Empty, Login, Chart, ActionDialog, WorkspaceHeader } from './components';
import { RecordBrowser } from './record-browser';
import { collectionPermissions, mayCreate, mayQuickAction, mayAdminister } from './features';
import { TeamPage } from './team';
import { AccountRecovery, PasswordChange } from './account';
import { summaryMetrics, SummaryReport } from './reporting';
import type { ModuleSummary } from './reporting';
import { CompanySetup, WorkspaceSetup } from './setup';
import { RecordWorkspace, WorkSummary } from './workflows';
import { Modal } from './components';
import { CustomerWorkspace } from './customers';
import { ProjectsWorkspace } from './projects';
import { SalesWorkspace } from './features/sales';
import { PurchaseWorkspace } from './features/purchase';
import { InventoryWorkspace } from './features/inventory';
import { AccountingWorkspace } from './features/accounting';
import { LanguageSelect, useLanguage } from './language';
import { BeginnerGuide } from './getting-started';

const MaintenanceWorkspace = lazy(() => import('./features/maintenance'));
const FleetWorkspace = lazy(() => import('./features/fleet'));

const preview = new URLSearchParams(location.search).get('preview') === '1';
const demoUser: User = {
  display_name: 'Admin',
  email: 'admin@example.test',
  user_id: 'preview',
  tenant_id: 'preview',
};
function currentRoute() {
  try {
    return location.pathname
      .replace(/^\/app\/?/, '')
      .split('/')
      .filter(Boolean)
      .map(decodeURIComponent);
  } catch {
    return ['not-found'];
  }
}
function initials(name: string) {
  return name
    .split(/\s+/)
    .map((x) => x[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();
}
function routeUrl(module = '', tab = '', recordId = '') {
  return `/app/${module}${tab ? `/${encodeURIComponent(tab)}` : ''}${recordId ? `/${encodeURIComponent(recordId)}` : ''}${preview ? '?preview=1' : ''}`;
}
const livePaths: Record<string, Record<string, string>> = {
  crm: {
    Contacts: '/crm/contacts',
    'Deals / Pipeline': '/crm/deals',
    Companies: '/foundation/parties',
  },
  helpdesk: {
    Tickets: '/helpdesk/tickets',
    Customers: '/foundation/parties',
  },
  sales: { Orders: '/sales/orders', Quotes: '/sales/quotes' },
  purchase: { Orders: '/purchase/orders', Vendors: '/purchase/vendors' },
  inventory: { Products: '/inventory/products', Warehouses: '/inventory/warehouses' },
  accounting: { Accounts: '/accounting/accounts', Journals: '/accounting/journals' },
};

export default function App() {
  const { t } = useLanguage();
  const [route, setRoute] = useState(currentRoute);
  const [user, setUser] = useState<User | null>(preview ? demoUser : null);
  const [workspace, setWorkspace] = useState<Workspace>({ modules: [], permissions: [] });
  const [checking, setChecking] = useState(!preview);
  const [error, setError] = useState('');
  const [records, setRecords] = useState<Record<string, DataRow[]>>({});
  const [loading, setLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [notice, setNotice] = useState('');
  const [summary, setSummary] = useState<ModuleSummary | null>(null);
  const [summaryError, setSummaryError] = useState('');
  const [dialog, setDialog] = useState('');
  const [menu, setMenu] = useState(false);
  const [notifications, setNotifications] = useState(false);
  const [onlyUnassigned, setOnlyUnassigned] = useState(false);
  const [selected, setSelected] = useState<{ section: string; row: DataRow } | null>(null);
  const [customerParent, setCustomerParent] = useState<{ section: string; row: DataRow } | null>(
    null,
  );
  const module = (route[0] ?? '') as ModuleId;
  const design = designs[module];
  const tab = route[1] ?? design?.tabs[0] ?? '';
  const isOverview = !!design && tab === design.tabs[0];
  const allowed = preview || module === 'dashboard' || workspace.modules.includes(module);
  const canSummarize =
    module === 'crm'
      ? workspace.permissions.some((p) =>
          ['corebase.crm.contact.read', 'corebase.crm.deal.read'].includes(p),
        )
      : workspace.permissions.includes('corebase.helpdesk.ticket.read');
  useEffect(() => {
    setSummary(null);
    setSummaryError('');
    if (
      preview ||
      !user ||
      !allowed ||
      !['crm', 'helpdesk'].includes(module) ||
      !canSummarize ||
      (!isOverview && tab !== 'Reports')
    )
      return;
    let active = true;
    api<ModuleSummary>(`/${module}/summary`)
      .then((data) => {
        if (active) setSummary(data);
      })
      .catch((e: unknown) => {
        if (active) setSummaryError(e instanceof Error ? e.message : 'Could not load summary');
      });
    return () => {
      active = false;
    };
  }, [module, tab, isOverview, user, allowed, canSummarize, refresh]);

  function navigate(next = '', nextTab = '', recordId = '') {
    history.pushState(null, '', routeUrl(next, nextTab, recordId));
    setRoute(currentRoute());
    setError('');
    setMenu(false);
    setNotifications(false);
    setOnlyUnassigned(false);
    setSelected(null);
    setCustomerParent(null);
    window.scrollTo({ top: 0 });
  }
  useEffect(() => {
    const listener = () => setRoute(currentRoute());
    window.addEventListener('popstate', listener);
    return () => window.removeEventListener('popstate', listener);
  }, []);
  useEffect(() => {
    document.title = `CoreBase · ${t(design?.title ?? (route[0] === 'guide' ? 'Getting started' : route[0] === 'account' ? 'Settings' : 'Workspace'))}`;
  }, [design, route, t]);
  async function session() {
    const [me, scope] = await Promise.all([api<User>('/auth/me'), api<Workspace>('/workspace')]);
    setUser(me);
    setWorkspace(scope);
  }
  useEffect(() => {
    if (preview) return;
    let active = true;
    Promise.all([api<User>('/auth/me'), api<Workspace>('/workspace')])
      .then(([me, scope]) => {
        if (active) {
          setUser(me);
          setWorkspace(scope);
        }
      })
      .catch((e: unknown) => {
        if (active && (!(e instanceof ApiError) || e.status !== 401))
          setError(e instanceof Error ? e.message : 'Connection failed');
      })
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, []);
  useEffect(() => {
    if (preview || !user || !design || !allowed) return;
    const id = new URLSearchParams(location.search).get('record');
    const path = livePaths[module]?.[tab];
    if (!id || !path || !['crm', 'helpdesk'].includes(module)) return;
    if (!workspace.permissions.includes(collectionPermissions[path])) return;
    let active = true;
    api<DataRow>(`${path}/${encodeURIComponent(id)}`)
      .then((row) => {
        if (active) {
          setSelected({ section: tab, row });
          history.replaceState({}, '', location.pathname);
        }
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not open related record');
      });
    return () => {
      active = false;
    };
  }, [user, design, allowed, module, tab, workspace.permissions]);
  useEffect(() => {
    if (preview || !user || !design || !allowed) return;
    if (['sales', 'purchase', 'inventory', 'accounting'].includes(module)) return;
    if (['crm', 'helpdesk'].includes(module) && !isOverview && tab !== 'Reports') {
      setLoading(false);
      return;
    }
    let active = true;
    const pathMap =
      module === 'dashboard'
        ? (Object.assign(
            {},
            ...workspace.modules
              .filter((x) => ['crm', 'helpdesk'].includes(x))
              .map((x) => livePaths[x]),
          ) as Record<string, string>)
        : (livePaths[module] ?? {});
    setLoading(true);
    setError('');
    setRecords({});
    Promise.allSettled(
      Object.entries(pathMap)
        .filter(([, path]) => workspace.permissions.includes(collectionPermissions[path]))
        .map(async ([name, path]) => {
          const rows = await api<DataRow[]>(`${path}?limit=50`);
          return [
            name,
            name === 'Companies' ? rows.filter((row) => row.party_kind === 'organization') : rows,
          ] as const;
        }),
    )
      .then((results) => {
        if (!active) return;
        const entries = results.flatMap((result) =>
          result.status === 'fulfilled' ? [result.value] : [],
        );
        setRecords(Object.fromEntries(entries));
        const failures = results.filter((result) => result.status === 'rejected');
        if (failures.length)
          setError(
            failures
              .map((result) =>
                result.reason instanceof Error ? result.reason.message : 'Could not load records',
              )
              .join(' '),
          );
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not load records');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [
    module,
    tab,
    isOverview,
    user,
    refresh,
    allowed,
    design,
    workspace.modules,
    workspace.permissions,
  ]);
  useEffect(() => {
    if (!notice) return;
    const id = setTimeout(() => setNotice(''), 4500);
    return () => clearTimeout(id);
  }, [notice]);

  function rowsFor(name: string): DataRow[] {
    return preview ? (records[name] ?? samples[name] ?? []) : (records[name] ?? []);
  }
  async function signOut() {
    if (preview) {
      location.assign('/app/');
      return;
    }
    try {
      await api('/auth/logout', {});
      setUser(null);
      setRecords({});
      setWorkspace({ modules: [], permissions: [] });
      navigate();
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        setUser(null);
        setRecords({});
        setWorkspace({ modules: [], permissions: [] });
        navigate();
        return;
      }
      setError(e instanceof Error ? e.message : 'Could not sign out');
    }
  }
  function action(index: number) {
    if (module === 'crm') setDialog(['Add New Contact', 'Create Deal', 'Log a Call'][index]);
    else if (module === 'helpdesk') {
      if (index === 1) {
        navigate('helpdesk', 'Tickets');
        setOnlyUnassigned(true);
      } else setDialog(design.actions[index]);
    } else if (index === 0 && module === 'dashboard') exportRows();
    else if (index === 1 && module === 'dashboard' && !preview) navigate('settings');
    else if (!['hr', 'automation', 'dashboard'].includes(module)) {
      if (index === 0) navigate(module, design.tabs[1]);
      else if (index === 1) exportRows();
      else setRefresh((x) => x + 1);
    } else setDialog(design.actions[index]);
  }
  function exportRows() {
    const source = preview ? { ...samples, ...records } : records;
    const keys = module === 'dashboard' ? Object.keys(source) : design.tabs;
    const data = keys.flatMap((key) => source[key] ?? []);
    if (!data.length) {
      setNotice('There are no records to export yet.');
      return;
    }
    download(data, module || 'workspace');
    setNotice('Your CSV report has been downloaded.');
  }
  const displayMetrics: Metric[] = preview
    ? (design?.metrics ?? [])
    : ['crm', 'helpdesk'].includes(module)
      ? summaryMetrics(module, summary)
      : Object.entries(records)
          .slice(0, 4)
          .map(([label, rows]) => ({
            value: String(rows.length),
            label: t('Loaded {0}', t(label)),
          }));
  const activity = preview
    ? (design?.activity ?? [])
    : Object.values(records)
        .flat()
        .sort((a, b) => String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')))
        .slice(0, 5)
        .map((r) => String(r.title ?? r.display_name ?? r.name ?? r.id));
  const availableModules = preview
    ? launcher
    : (['dashboard', ...workspace.modules.filter((x) => x in designs)] as ModuleId[]);

  if (!preview && ['recover', 'reset-password'].includes(route[0]))
    return <AccountRecovery reset={route[0] === 'reset-password'} />;
  if (checking)
    return (
      <div className="center-state">
        <Logo />
        <p>{t('Opening your workspace…')}</p>
      </div>
    );
  if (!user)
    return (
      <Login
        error={error}
        onLogin={async () => {
          await session();
          navigate();
        }}
      />
    );
  return (
    <>
      <a className="skip" href="#main">
        {t('Skip to content')}
      </a>
      <header className="topbar">
        <a
          className="brand-link"
          href={routeUrl()}
          onClick={(e) => {
            e.preventDefault();
            navigate();
          }}
          aria-label={t('CoreBase workspace')}
        >
          <Logo />
        </a>
        <div className="header-right">
          {preview && <span className="preview-label">{t('Design preview')}</span>}
          {module && (
            <button
              className="icon-button home-button"
              title={t('All modules')}
              aria-label={t('All modules')}
              onClick={() => navigate()}
            >
              <Icon name="home" />
            </button>
          )}
          <div className="popover-anchor">
            <button
              className="icon-button notification-button"
              aria-label={t('Notifications')}
              aria-expanded={notifications}
              onClick={() => {
                setNotifications((x) => !x);
                setMenu(false);
              }}
            >
              <Icon name="bell" />
            </button>
            {notifications && (
              <section className="popover">
                <h3>{t('Notifications')}</h3>
                <p>
                  {t(preview ? 'No new notifications.' : 'Notifications are not connected yet.')}
                </p>
              </section>
            )}
          </div>
          <div className="popover-anchor">
            <button
              className="profile-button"
              aria-expanded={menu}
              onClick={() => {
                setMenu((x) => !x);
                setNotifications(false);
              }}
            >
              <span className="avatar">{preview ? 'AD' : initials(user.display_name)}</span>
              <span>{user.display_name}</span>
              <Icon name="chevron" />
            </button>
            {menu && (
              <div className="popover profile-menu">
                <strong>{user.display_name}</strong>
                <small>{user.email}</small>
                <button onClick={() => navigate()}>
                  <Icon name="home" />
                  {t('All modules')}
                </button>
                {!preview && mayAdminister(workspace.permissions) && (
                  <button onClick={() => navigate('settings')}>
                    <Icon name="settings" />
                    {t('Team & access')}
                  </button>
                )}
                <button onClick={() => void signOut()}>
                  <Icon name="logout" />
                  {t(preview ? 'Exit preview' : 'Sign out')}
                </button>
                {!preview && (
                  <button onClick={() => navigate('account')}>
                    <Icon name="settings" />
                    {t('Settings')}
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      </header>
      <main id="main" tabIndex={-1} className={module ? 'module-main' : 'workspace-main'}>
        {!module ? (
          <>
            <section className="welcome">
              <h1>
                {t('Welcome back')}, {user.display_name}
              </h1>
              <p>{t('Select a module to get started')}</p>
              {!preview && (
                <a
                  href="/app/guide"
                  onClick={(event) => {
                    event.preventDefault();
                    navigate('guide');
                  }}
                >
                  {t('Open beginner guide')}
                </a>
              )}
            </section>
            <div className="module-launcher">
              {availableModules.map((id) => (
                <a
                  key={id}
                  className="module-tile"
                  href={routeUrl(id)}
                  onClick={(e) => {
                    e.preventDefault();
                    navigate(id);
                  }}
                >
                  <ModuleIcon kind={id} />
                  <span>{t(designs[id].title)}</span>
                </a>
              ))}
            </div>
            {!preview && !workspace.modules.length && (
              <p className="workspace-hint">
                {t(
                  'Your business modules are not active yet. Ask your administrator to set up access.',
                )}
              </p>
            )}
            {!preview && <WorkspaceSetup workspace={workspace} navigate={navigate} />}
          </>
        ) : route[0] === 'guide' && !preview ? (
          <>
            <WorkspaceHeader title="Getting started" />
            <BeginnerGuide modules={workspace.modules} />
          </>
        ) : route[0] === 'company' && !preview ? (
          <>
            <WorkspaceHeader title="Companies" />
            <CompanySetup permissions={workspace.permissions} />
          </>
        ) : route[0] === 'account' && !preview ? (
          <>
            <WorkspaceHeader title="Settings" />
            <Panel title="Language">
              <LanguageSelect />
              <p className="muted">{t('This preference is saved in this browser.')}</p>
            </Panel>
            <PasswordChange />
          </>
        ) : route[0] === 'settings' && !preview ? (
          <TeamPage permissions={workspace.permissions} user={user} />
        ) : !design ? (
          <Empty
            title="Page not found"
            text="Choose a module to return to your workspace."
            action={() => navigate()}
          />
        ) : !allowed ? (
          <Empty
            title="Module unavailable"
            text="This module is not active for your workspace, or you do not have access."
            action={() => navigate()}
          />
        ) : module === 'projects' && !preview ? (
          <ProjectsWorkspace workspace={workspace} user={user} />
        ) : module === 'sales' && !preview ? (
          <SalesWorkspace
            permissions={workspace.permissions}
            inventoryEnabled={workspace.modules.includes('inventory')}
            section={route[1] ?? ''}
            recordId={route[2]}
            navigate={(section, recordId) => navigate('sales', section, recordId)}
          />
        ) : module === 'accounting' && !preview ? (
          <AccountingWorkspace
            permissions={workspace.permissions}
            userId={user.user_id}
            section={route[1] ?? ''}
            recordId={route[2]}
            navigate={(section, id) => navigate('accounting', section, id)}
          />
        ) : module === 'inventory' && !preview ? (
          <InventoryWorkspace
            key={`${route[1] ?? ''}/${route[2] ?? ''}`}
            permissions={workspace.permissions}
            section={route[1] ?? ''}
            recordId={route[2]}
            navigate={(section, id) => navigate('inventory', section, id)}
          />
        ) : module === 'fleet' && !preview ? (
          <Suspense fallback={<p role="status">{t('Loading…')}</p>}>
            <FleetWorkspace
              permissions={workspace.permissions}
              section={route[1] ?? ''}
              id={route[2]}
              navigate={(section, id) => navigate('fleet', section, id)}
            />
          </Suspense>
        ) : module === 'maintenance' && !preview ? (
          <Suspense fallback={<p role="status">{t('Loading…')}</p>}>
            <MaintenanceWorkspace
              permissions={workspace.permissions}
              section={route[1] ?? ''}
              recordId={route[2]}
              navigate={(section, id) => navigate('maintenance', section, id)}
            />
          </Suspense>
        ) : module === 'purchase' && !preview ? (
          <PurchaseWorkspace
            permissions={workspace.permissions}
            inventoryEnabled={workspace.modules.includes('inventory')}
            section={route[1] ?? ''}
            recordId={route[2]}
            navigate={(section, id) => navigate('purchase', section, id)}
          />
        ) : (
          <>
            <WorkspaceHeader module={module} title={design.title}>
              <nav className="tabs" aria-label={t('{0} sections', t(design.title))}>
                {design.tabs
                  .filter((name) => preview || !['Tasks', 'Knowledge Base', 'SLAs'].includes(name))
                  .map((name) => (
                    <a
                      key={name}
                      href={routeUrl(module, name === design.tabs[0] ? '' : name)}
                      className={tab === name ? 'active' : ''}
                      aria-current={tab === name ? 'page' : undefined}
                      onClick={(e) => {
                        e.preventDefault();
                        navigate(module, name === design.tabs[0] ? '' : name);
                      }}
                    >
                      {t(name)}
                    </a>
                  ))}
              </nav>
            </WorkspaceHeader>
            {error && (
              <div className="error-banner" role="alert">
                {t(error)}
                <button onClick={() => setRefresh((x) => x + 1)}>{t('Try again')}</button>
              </div>
            )}
            {!preview && (
              <p className="data-note">
                {!isOverview && tab !== 'Reports' && ['crm', 'helpdesk'].includes(module)
                  ? t(
                      'Search and filters include all records available to your role. CSV exports include the current page.',
                    )
                  : ['crm', 'helpdesk'].includes(module)
                    ? t('Summary totals include all records. Recent-record lists show a sample.')
                    : t('Overview and reports use up to 50 records per list.')}
              </p>
            )}
            {summaryError && (
              <p className="form-error" role="alert">
                {t(summaryError)}
                <button className="text-button" onClick={() => setRefresh((x) => x + 1)}>
                  {t('Retry summary')}
                </button>
              </p>
            )}
            {loading ? (
              <div className="loading" role="status">
                {t('Loading your records…')}
              </div>
            ) : isOverview ? (
              <>
                <section className="metrics" aria-label={t('Overview metrics')}>
                  {displayMetrics.map((metric) => (
                    <div key={metric.label} className="metric card">
                      <div className="metric-line">
                        <strong>{metric.value}</strong>
                        {metric.badge && (
                          <span className={`badge ${metric.tone ?? 'green'}`}>
                            {t(metric.badge)}
                          </span>
                        )}
                      </div>
                      <p>{t(metric.label)}</p>
                    </div>
                  ))}
                </section>
                <div className="dashboard-grid">
                  <Panel
                    title={
                      preview
                        ? design.chartTitle
                        : module === 'crm'
                          ? 'Active deals by stage'
                          : 'Work queue'
                    }
                    className="chart-panel"
                  >
                    {preview ? (
                      <Chart kind={module} />
                    ) : (
                      <WorkSummary
                        completeGroups={
                          module === 'crm'
                            ? summary?.stages
                            : summary?.statuses?.filter((r) =>
                                ['open', 'in_progress', 'pending_requester'].includes(r.label),
                              )
                        }
                        module={module}
                        records={records}
                        onOpen={(section, row) => setSelected({ section, row })}
                      />
                    )}
                  </Panel>
                  <Panel title="Quick Actions" className="quick-panel">
                    <div className="quick-actions">
                      {design.actions.map((label, i) =>
                        !preview && !mayQuickAction(module, i, workspace.permissions) ? null : (
                          <button
                            key={label}
                            onClick={() => action(i)}
                            disabled={!preview && !mayQuickAction(module, i, workspace.permissions)}
                            title={
                              !preview && !mayQuickAction(module, i, workspace.permissions)
                                ? t('Not available for your account or not connected yet')
                                : undefined
                            }
                          >
                            <Icon
                              name={
                                module === 'crm'
                                  ? ['user', 'briefcase', 'phone'][i]
                                  : module === 'helpdesk'
                                    ? ['plus', 'inbox', 'book'][i]
                                    : module === 'automation'
                                      ? ['plus', 'file', 'flow'][i]
                                      : module === 'dashboard'
                                        ? ['download', 'user', 'settings'][i]
                                        : ['user', 'briefcase', 'calendar'][i]
                              }
                            />
                            <span>
                              {!preview && module === 'helpdesk' && i === 1
                                ? t('View unassigned tickets')
                                : t(label)}
                            </span>
                          </button>
                        ),
                      )}
                    </div>
                  </Panel>
                  <Panel
                    title={preview ? design.activityTitle : 'Recent records'}
                    className="activity-panel"
                  >
                    <ul className="feed">
                      {activity.map((text, i) => (
                        <li key={`${i}-${text}`}>
                          <span
                            className={`dot ${module === 'dashboard' ? ['green', 'cyan', 'red', 'gray'][i % 4] : ''}`}
                          />
                          <span>{preview ? t(text) : text}</span>
                        </li>
                      ))}
                    </ul>
                    {!activity.length && (
                      <Empty
                        title="No activity yet"
                        text="Your recent records will appear here."
                        compact
                      />
                    )}
                  </Panel>
                  <Panel
                    title={preview ? design.sideTitle : 'Getting started'}
                    className="alerts-panel"
                  >
                    {preview ? (
                      <ul className="feed alerts">
                        {design.alerts.map((text, i) => (
                          <li key={text}>
                            <span
                              className={`signal ${module === 'crm' || module === 'hr' ? ['mauve', 'purple', 'green'][i] : module === 'dashboard' ? (i === 1 ? 'yellow' : 'green') : ['red', 'yellow', 'yellow'][i]}`}
                            >
                              {module === 'crm' || module === 'hr'
                                ? (module === 'hr' ? ['SJ', 'MC', 'AV'] : ['AC', 'TN', 'GI'])[i]
                                : module === 'dashboard' && i !== 1
                                  ? '✓'
                                  : '!'}
                            </span>
                            <span>{t(text)}</span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <div className="getting-started">
                        <p>
                          {module === 'crm'
                            ? t('Keep every customer conversation attached to the right record.')
                            : module === 'helpdesk'
                              ? t(
                                  'Keep requests moving with clear ownership and a recorded conversation.',
                                )
                              : t('Choose a module to manage your daily work.')}
                        </p>
                        <ol>
                          {(module === 'crm'
                            ? [
                                'Add a contact linked to a customer.',
                                'Create a deal and update its stage.',
                                'Open a record to log calls and notes.',
                              ]
                            : module === 'helpdesk'
                              ? [
                                  'Create a ticket for a customer.',
                                  'Open the ticket and start working on it.',
                                  'Record replies, then add a resolution.',
                                ]
                              : [
                                  'Open an available module.',
                                  'Create your first business record.',
                                  'Invite teammates through administration.',
                                ]
                          ).map((step) => (
                            <li key={step}>{t(step)}</li>
                          ))}
                        </ol>
                      </div>
                    )}
                  </Panel>
                </div>
              </>
            ) : tab === 'Reports' ? (
              <Panel title={t('{0} report', t(design.title))}>
                {['crm', 'helpdesk'].includes(module) ? (
                  <SummaryReport summary={summary} />
                ) : (
                  <>
                    <p className="muted">
                      {t('Export the records currently loaded in this workspace.')}
                    </p>
                    <button className="primary" onClick={exportRows}>
                      <Icon name="download" />
                      {t('Download CSV')}
                    </button>
                  </>
                )}
              </Panel>
            ) : (
              <RecordBrowser
                key={`${module}/${tab}`}
                module={module}
                section={tab}
                permissions={workspace.permissions}
                refresh={refresh}
                userId={user.user_id}
                onlyUnassigned={onlyUnassigned}
                title={
                  onlyUnassigned && module === 'helpdesk' && tab === 'Tickets'
                    ? 'Unassigned tickets'
                    : tab
                }
                rows={
                  onlyUnassigned && module === 'helpdesk' && tab === 'Tickets'
                    ? rowsFor(tab).filter((row) => !row.assigned_user_id && !row.assigned_team_id)
                    : rowsFor(tab)
                }
                onAdd={() =>
                  setDialog(
                    tab === 'Companies'
                      ? 'Add Organization'
                      : tab === 'Customers'
                        ? 'Add Customer'
                        : module === 'crm'
                          ? tab === 'Deals / Pipeline'
                            ? 'Create Deal'
                            : 'Add New Contact'
                          : module === 'helpdesk'
                            ? 'Create New Ticket'
                            : design.actions[0],
                  )
                }
                previewMode={preview}
                onView={
                  !preview &&
                  ((module === 'crm' &&
                    ['Contacts', 'Deals / Pipeline', 'Companies'].includes(tab)) ||
                    (module === 'helpdesk' && ['Tickets', 'Customers'].includes(tab)))
                    ? (row) => setSelected({ section: tab, row })
                    : undefined
                }
                canCreate={preview || mayCreate(module, tab, workspace.permissions)}
              />
            )}
          </>
        )}
      </main>
      <footer>{t('Corebase Business Suite · All rights reserved')}</footer>
      {selected && (
        <Modal
          titleIsRecord
          title={String(
            selected.row.title ??
              selected.row.display_name ??
              selected.row.name ??
              t('Record details'),
          )}
          onClose={() => {
            setSelected(null);
            setCustomerParent(null);
          }}
        >
          {customerParent && (
            <button
              className="text-button"
              onClick={() => {
                setSelected(customerParent);
                setCustomerParent(null);
              }}
            >
              {t('← Back to') + ' '}
              {String(customerParent.row.name)}
            </button>
          )}
          {['Companies', 'Customers'].includes(selected.section) ? (
            <CustomerWorkspace
              key={String(selected.row.id)}
              customer={selected.row}
              modules={workspace.modules}
              permissions={workspace.permissions}
              onOpen={(section, row) => {
                setCustomerParent(selected);
                setSelected({ section, row });
              }}
            />
          ) : (
            <RecordWorkspace
              key={String(selected.row.id)}
              section={selected.section}
              initial={selected.row}
              permissions={workspace.permissions}
              userId={user.user_id}
              onChanged={() => setRefresh((x) => x + 1)}
            />
          )}
        </Modal>
      )}
      {preview && (
        <div className="preview-footnote">
          {t('Sample data · preview changes stay in this tab')}{' '}
          <a href="/app/">{t('Sign in to live workspace')}</a>
        </div>
      )}
      {notice && (
        <div className="toast" role="status">
          <Icon name="check" />
          {t(notice)}
        </div>
      )}
      {dialog && (
        <ActionDialog
          title={dialog}
          module={module}
          previewMode={preview}
          permissions={workspace.permissions}
          onClose={() => setDialog('')}
          onSaved={(row) => {
            if (preview && row) {
              const targets: Record<string, string> = {
                'Create Deal': 'Deals / Pipeline',
                'Add New Contact': 'Contacts',
                'Create New Ticket': 'Tickets',
                'Log a Call': 'Tasks',
                'Start Employee Onboarding': 'Employee Directory',
                'Post New Vacancy': 'Recruitment',
                'Schedule Interview': 'Recruitment',
                'Create New Campaign': 'Campaigns',
                'Design Template': 'Templates',
                'Edit Chatbot Flows': 'Chatbot Flows',
              };
              const key = targets[dialog] ?? design.tabs[1];
              setRecords((prev) => ({
                ...prev,
                [key]: [row, ...(prev[key] ?? samples[key] ?? [])],
              }));
              if (design.tabs.includes(key)) navigate(module, key);
            }
            setDialog('');
            setNotice(preview ? 'Saved in this preview only.' : 'Saved successfully.');
            if (!preview) setRefresh((x) => x + 1);
          }}
        />
      )}
    </>
  );
}
