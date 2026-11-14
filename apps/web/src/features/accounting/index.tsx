import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { useEffect, useRef, useState } from 'react';
import type { DataRow } from '../../api';
import { CompanyPicker } from '../../company-picker';
import { Panel, WorkspaceHeader } from '../../components';
import { Balances } from './balances';
import { accountingPermission, useAccountingPage } from './data';
import type { Entry, Journal } from './data';
import { EntryDetail, entryStatus } from './entry-detail';
import { EntryForm } from './entry-form';
import { AccountingPicker, PageControls } from './picker';
import { AccountsSetup, JournalsSetup, PeriodsSetup } from './setup';
import './accounting.css';

const tabs = [
  { name: 'Entries', resource: 'entries' },
  { name: 'Balances', resource: 'balances' },
  { name: 'Accounts', resource: 'accounts' },
  { name: 'Journals', resource: 'journals' },
  { name: 'Periods', resource: 'periods' },
] as const;

type EntryFilters = {
  q: string;
  from: string;
  to: string;
  status: string;
  journal: Journal | null;
};
const emptyEntryFilters: EntryFilters = { q: '', from: '', to: '', status: '', journal: null };

export function AccountingWorkspace({
  section,
  recordId,
  userId,
  permissions,
  navigate,
}: {
  section: string;
  recordId?: string;
  userId: string;
  permissions: string[];
  navigate: (section: string, id?: string) => void;
}) {
  const { t } = useLanguage();
  const [company, setCompany] = useState<DataRow | null>(null);
  const [entryFilters, setEntryFilters] = useState(emptyEntryFilters);
  const heading = useRef<HTMLHeadingElement>(null);
  const permitted = (resource: string, action = 'read') =>
    permissions.includes(accountingPermission(resource, action));
  const canReadCompany = permissions.includes('corebase.tenancy.read');
  const canReadTab = (resource: string) =>
    resource === 'balances'
      ? canReadCompany && permitted('accounts') && permitted('entries')
      : permitted(resource);
  const tab =
    tabs.find((item) => item.name === section) ??
    tabs.find((item) => canReadTab(item.resource)) ??
    tabs[0];
  const entries = tab.resource === 'entries';
  const detail = entries && !!recordId && recordId !== 'new';
  const canRead = canReadTab(tab.resource);
  const companyId = String(company?.id ?? '');
  const companyCurrency = String(company?.currency ?? '');
  const canCreate =
    canReadCompany &&
    permitted('entries', 'create') &&
    ['accounts', 'journals', 'periods'].every((resource) => permitted(resource));
  const setup = {
    companyId,
    companyCurrency,
    canManage: !!companyId && permitted(tab.resource, 'manage'),
  };

  useEffect(() => {
    heading.current?.focus();
  }, [section, recordId]);

  return (
    <div className="accounting-workspace">
      <WorkspaceHeader module="accounting" title="Accounting">
        <nav className="tabs" aria-label={t('Accounting sections')}>
          {tabs
            .filter((item) => canReadTab(item.resource))
            .map((item) => (
              <a
                key={item.name}
                href={`/app/accounting/${item.name}`}
                aria-current={item.name === tab.name ? 'page' : undefined}
                className={item.name === tab.name ? 'active' : ''}
                onClick={(event) => {
                  event.preventDefault();
                  navigate(item.name);
                }}
              >
                <Localized text={item.name} />
              </a>
            ))}
        </nav>
      </WorkspaceHeader>
      <h2 ref={heading} tabIndex={-1}>
        <Localized
          text={
            detail
              ? 'Journal entry'
              : recordId === 'new' && entries
                ? 'New journal entry'
                : tab.name
          }
        />
      </h2>
      {!canRead ? (
        <p>{t('Your role does not include access to this section.')}</p>
      ) : (
        <>
          {!detail && canReadCompany && (
            <CompanyPicker
              value={company}
              onChange={(next) => {
                if (next?.id !== company?.id) setEntryFilters(emptyEntryFilters);
                setCompany(next);
              }}
              canSetUp={permissions.includes('corebase.tenancy.manage')}
              invalid={false}
            />
          )}
          {entries && detail && (
            <>
              <button onClick={() => navigate('Entries')}>
                <Localized text={'Back to entries'} />
              </button>
              {/^[0-9a-f-]{36}$/i.test(recordId) ? (
                <EntryDetail
                  key={recordId}
                  id={recordId}
                  userId={userId}
                  permissions={permissions}
                  openEntry={(id) => navigate('Entries', id)}
                />
              ) : (
                <p>{t('This entry is unavailable.')}</p>
              )}
            </>
          )}
          {entries &&
            recordId === 'new' &&
            (canCreate && companyId ? (
              <Panel title="Balanced draft">
                <EntryForm
                  key={companyId}
                  companyId={companyId}
                  companyCurrency={companyCurrency}
                  onSaved={(id) => navigate('Entries', id)}
                  onHistory={() => navigate('Entries')}
                />
              </Panel>
            ) : (
              <p>
                {canCreate
                  ? t('Choose a company to continue.')
                  : t('Your role does not include all permissions needed to create an entry.')}
              </p>
            ))}
          {entries && !recordId && (
            <>
              {canCreate && companyId && (
                <button className="primary" onClick={() => navigate('Entries', 'new')}>
                  <Localized text={'New journal entry'} />
                </button>
              )}
              <EntryList
                key={companyId}
                companyId={companyId}
                canReadJournals={permitted('journals')}
                filters={entryFilters}
                onFilter={setEntryFilters}
                openEntry={(id) => navigate('Entries', id)}
              />
            </>
          )}
          {tab.resource === 'balances' &&
            (companyId ? (
              <Balances
                key={companyId}
                companyId={companyId}
                currency={companyCurrency}
                userId={userId}
                permissions={permissions}
              />
            ) : (
              <p>{t('Choose a company to view its balances.')}</p>
            ))}
          {tab.resource === 'accounts' && <AccountsSetup key={companyId} {...setup} />}
          {tab.resource === 'journals' && <JournalsSetup key={companyId} {...setup} />}
          {tab.resource === 'periods' && <PeriodsSetup key={companyId} {...setup} />}
        </>
      )}
    </div>
  );
}

function EntryList({
  companyId,
  canReadJournals,
  filters,
  onFilter,
  openEntry,
}: {
  companyId: string;
  canReadJournals: boolean;
  filters: EntryFilters;
  onFilter: (value: EntryFilters) => void;
  openEntry: (id: string) => void;
}) {
  const { t } = useLanguage();
  const [draft, setDraft] = useState(filters);
  const [dateError, setDateError] = useState(false);
  const params = new URLSearchParams();
  if (companyId) params.set('company_id', companyId);
  const journal = companyId && canReadJournals ? filters.journal : null;
  if (journal) params.set('journal_id', journal.id);
  if (filters.status) params.set('status', filters.status);
  if (filters.q) params.set('q', filters.q);
  if (filters.from) params.set('date_from', filters.from);
  if (filters.to) params.set('date_to', filters.to);
  const filtered = !!(filters.q || filters.from || filters.to || filters.status || journal);
  function change(field: 'q' | 'from' | 'to', value: string) {
    setDraft((previous) => ({ ...previous, [field]: value }));
    setDateError(false);
  }
  return (
    <Panel title="Journal entries">
      <form
        className="inline-form"
        onSubmit={(event) => {
          event.preventDefault();
          if (draft.from && draft.to && draft.from > draft.to) {
            setDateError(true);
            return;
          }
          onFilter({ ...filters, q: draft.q.trim(), from: draft.from, to: draft.to });
        }}
      >
        <label>
          <Localized text={'Search reference or memo'} />
          <input value={draft.q} maxLength={160} onChange={(e) => change('q', e.target.value)} />
        </label>
        <label>
          <Localized text={'From date'} />
          <input
            type="date"
            max="9999-12-31"
            value={draft.from}
            onChange={(e) => change('from', e.target.value)}
          />
        </label>
        <label>
          <Localized text={'To date'} />
          <input
            type="date"
            max="9999-12-31"
            value={draft.to}
            aria-invalid={dateError}
            aria-describedby={dateError ? 'entry-date-error' : undefined}
            onChange={(e) => change('to', e.target.value)}
          />
        </label>
        <label>
          <Localized text={'Status'} />
          <select
            aria-label={t('Status')}
            value={filters.status}
            onChange={(event) => onFilter({ ...filters, status: event.target.value })}
          >
            <option value="">
              <Localized text={'All statuses'} />
            </option>
            {Object.entries(entryStatus).map(([key, name]) => (
              <option key={key} value={key}>
                {t(name)}
              </option>
            ))}
          </select>
        </label>
        <button className="secondary" type="submit">
          <Localized text={'Search entries'} />
        </button>
        {(filtered || draft.q || draft.from || draft.to) && (
          <button
            className="text-button"
            type="button"
            onClick={() => {
              setDraft(emptyEntryFilters);
              setDateError(false);
              onFilter(emptyEntryFilters);
            }}
          >
            <Localized text={'Clear filters'} />
          </button>
        )}
      </form>
      {companyId && canReadJournals && (
        <AccountingPicker<Journal>
          path={`/accounting/journals?${new URLSearchParams({ company_id: companyId })}`}
          name="Journal"
          value={journal}
          onChange={(value) => onFilter({ ...filters, journal: value })}
          label={(value) => `${value.journal_code} — ${value.journal_name}`}
        />
      )}
      {dateError && (
        <p id="entry-date-error" className="form-error" role="alert">
          {t('The start date must be on or before the end date.')}
        </p>
      )}
      <EntryRows
        key={String(params)}
        query={String(params)}
        filtered={filtered}
        openEntry={openEntry}
      />
    </Panel>
  );
}

function EntryRows({
  query,
  filtered,
  openEntry,
}: {
  query: string;
  filtered: boolean;
  openEntry: (id: string) => void;
}) {
  const { t } = useLanguage();
  const page = useAccountingPage<Entry>(`/accounting/entries?${query}`);
  if (page.loading) return <p role="status">{t('Loading entries…')}</p>;
  if (page.error)
    return (
      <p role="alert">
        {t(page.error)}{' '}
        <button onClick={page.reload}>
          <Localized text={'Try again'} />
        </button>
      </p>
    );
  return (
    <>
      {page.items.length ? (
        <TableScroll label="Journal entries" className="accounting-table">
          <table>
            <thead>
              <tr>
                <th>
                  <Localized text={'Reference'} />
                </th>
                <th>
                  <Localized text={'Date'} />
                </th>
                <th>
                  <Localized text={'Memo'} />
                </th>
                <th>
                  <Localized text={'Status'} />
                </th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((entry) => (
                <tr key={entry.id}>
                  <td>
                    <button onClick={() => openEntry(entry.id)}>{entry.entry_number}</button>
                  </td>
                  <td>{entry.entry_date}</td>
                  <td>{entry.memo || '—'}</td>
                  <td>
                    <Localized text={entryStatus[entry.status]} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      ) : (
        <p>{filtered ? t('No entries match these filters.') : t('No entries on this page.')}</p>
      )}
      <PageControls previous={page.previous} next={page.next} />
    </>
  );
}
