import { Localized, useLanguage } from './language';
import { useEffect, useState } from 'react';
import type { ComponentProps } from 'react';
import { api } from './api';
import type { DataRow } from './api';
import { Records } from './components';
import { collectionPermissions, recordQuery } from './features';
import { CustomerImport } from './customer-import';

type Props = Omit<ComponentProps<typeof Records>, 'remote' | 'controls'> & {
  module: string;
  section: string;
  permissions: string[];
  refresh: number;
  userId: string;
  onlyUnassigned: boolean;
};
const paths: Record<string, Record<string, string>> = {
  crm: {
    Contacts: '/crm/contacts',
    'Deals / Pipeline': '/crm/deals',
    Companies: '/foundation/parties',
  },
  helpdesk: { Tickets: '/helpdesk/tickets', Customers: '/foundation/parties' },
};

export function RecordBrowser(props: Props) {
  const { t } = useLanguage();
  const [importOpen, setImportOpen] = useState(false);
  const [importVersion, setImportVersion] = useState(0);
  const path = paths[props.module]?.[props.section];
  if (props.previewMode || !path) return <Records {...props} />;
  if (!props.permissions.includes(collectionPermissions[path]))
    return <p className="muted">{t('Your role does not have access to this collection.')}</p>;
  return (
    <>
      <ServerRecords
        {...props}
        refresh={props.refresh + importVersion}
        toolbarActions={
          ['Companies', 'Customers'].includes(props.section) &&
          props.permissions.includes('corebase.foundation.parties.manage') ? (
            <button className="secondary" onClick={() => setImportOpen(true)}>
              {t('Import CSV')}
            </button>
          ) : undefined
        }
        key={`${path}/${props.section}/${props.onlyUnassigned}`}
        path={path}
      />
      {importOpen && (
        <CustomerImport
          organizationsOnly={props.section === 'Companies'}
          onClose={() => setImportOpen(false)}
          onSaved={() => {
            setImportOpen(false);
            setImportVersion((value) => value + 1);
          }}
        />
      )}
    </>
  );
}

function ServerRecords({
  path,
  section,
  refresh,
  userId,
  onlyUnassigned,
  ...props
}: Props & { path: string }) {
  const { t } = useLanguage();
  const [query, setQuery] = useState('');
  const [stage, setStage] = useState('');
  const [delayed, setDelayed] = useState({ query: '', stage: '' });
  const [status, setStatus] = useState('');
  const [priority, setPriority] = useState('');
  const [assignment, setAssignment] = useState(onlyUnassigned ? 'unassigned' : '');
  const [active, setActive] = useState('');
  const [kind, setKind] = useState('');
  const [newest, setNewest] = useState('true');
  const [page, setPage] = useState(0);
  const [rows, setRows] = useState<DataRow[]>([]);
  const [hasNext, setHasNext] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const pending = query !== delayed.query || stage !== delayed.stage;
  useEffect(() => {
    const timer = setTimeout(() => setDelayed({ query, stage }), 300);
    return () => clearTimeout(timer);
  }, [query, stage]);
  const ticket = section === 'Tickets';
  const deal = section === 'Deals / Pipeline';
  const params = recordQuery(
    path,
    {
      q: delayed.query,
      stage: deal ? delayed.stage : '',
      status: ticket || deal ? status : '',
      priority: ticket ? priority : '',
      active: !ticket && !deal ? active : '',
      party_kind: section === 'Companies' ? 'organization' : section === 'Customers' ? kind : '',
      unassigned: ticket && assignment === 'unassigned' ? 'true' : '',
      assigned_user_id: ticket && assignment === 'mine' ? userId : '',
      newest,
    },
    page,
  );
  useEffect(() => {
    if (pending) return;
    let valid = true;
    setBusy(true);
    setError('');
    setRows([]);
    setHasNext(false);
    api<DataRow[]>(params)
      .then((data) => {
        if (valid) {
          setRows(data.slice(0, 25));
          setHasNext(data.length > 25);
        }
      })
      .catch((e: unknown) => {
        if (valid) setError(e instanceof Error ? e.message : 'Could not load records');
      })
      .finally(() => {
        if (valid) setBusy(false);
      });
    return () => {
      valid = false;
    };
  }, [params, pending, refresh, retry]);
  function change(setter: (value: string) => void, value: string) {
    setter(value);
    setPage(0);
    setError('');
  }
  function reset() {
    setQuery('');
    setStage('');
    setStatus('');
    setPriority('');
    setAssignment('');
    setActive('');
    setKind('');
    setPage(0);
    setError('');
  }
  const filtered = !!(query || stage || status || priority || assignment || active || kind);
  return (
    <Records
      {...props}
      title={section === 'Tickets' ? 'Tickets' : props.title}
      rows={rows}
      remote={{
        query,
        onQuery: (q) => change(setQuery, q),
        page,
        onPage: setPage,
        hasNext,
        busy: busy || pending,
        error,
        filtered,
        onReset: reset,
      }}
      controls={
        <div className="record-filters">
          {(ticket || deal) && (
            <label>
              <Localized text={'Status'} />
              <select value={status} onChange={(e) => change(setStatus, e.target.value)}>
                <option value="">
                  <Localized text={'All statuses'} />
                </option>
                {(ticket
                  ? ['open', 'in_progress', 'pending_requester', 'resolved', 'closed', 'cancelled']
                  : ['open', 'won', 'lost']
                ).map((value) => (
                  <option key={value} value={value}>
                    {t(value.replaceAll('_', ' '))}
                  </option>
                ))}
              </select>
            </label>
          )}
          {deal && (
            <label>
              {t('Stage')}
              <input
                value={stage}
                maxLength={50}
                placeholder={t('Any stage')}
                onChange={(e) => change(setStage, e.target.value)}
              />
            </label>
          )}
          {ticket && (
            <>
              <label>
                <Localized text={'Priority'} />
                <select value={priority} onChange={(e) => change(setPriority, e.target.value)}>
                  <option value="">{t('All priorities')}</option>
                  {['low', 'medium', 'high', 'urgent'].map((value) => (
                    <option key={value} value={value}>
                      {t(value)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {t('Assignment')}
                <select value={assignment} onChange={(e) => change(setAssignment, e.target.value)}>
                  <option value="">{t('Anyone')}</option>
                  <option value="unassigned">{t('Unassigned')}</option>
                  <option value="mine">{t('Assigned to me')}</option>
                </select>
              </label>
            </>
          )}
          {!ticket && !deal && (
            <label>
              <Localized text={'Status'} />
              <select value={active} onChange={(e) => change(setActive, e.target.value)}>
                <option value="">{t('Active and inactive')}</option>
                <option value="true">
                  <Localized text={'Active'} />
                </option>
                <option value="false">{t('Inactive')}</option>
              </select>
            </label>
          )}
          {section === 'Customers' && (
            <label>
              {t('Type')}
              <select value={kind} onChange={(e) => change(setKind, e.target.value)}>
                <option value="">{t('People and organizations')}</option>
                <option value="person">{t('People')}</option>
                <option value="organization">{t('Organizations')}</option>
              </select>
            </label>
          )}
          <label>
            {t('Order')}
            <select value={newest} onChange={(e) => change(setNewest, e.target.value)}>
              <option value="true">{t('Newest first')}</option>
              <option value="false">{t('Oldest first')}</option>
            </select>
          </label>
          {filtered && (
            <button className="secondary" onClick={reset}>
              <Localized text={'Clear filters'} />
            </button>
          )}
          {error && (
            <button className="secondary" onClick={() => setRetry((x) => x + 1)}>
              <Localized text={'Try again'} />
            </button>
          )}
        </div>
      }
    />
  );
}
