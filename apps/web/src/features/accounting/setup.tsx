import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { useState } from 'react';
import type { ReactNode } from 'react';
import { api } from '../../api';
import { Panel } from '../../components';
import { accountLabel, errorMessage, journalLabel, periodLabel, useAccountingPage } from './data';
import type { Account, FiscalYear, Journal, Period } from './data';
import { AccountingPicker, PageControls } from './picker';

type SetupProps = { companyId: string; companyCurrency: string; canManage: boolean };
const accountTypes = ['ASSET', 'LIABILITY', 'EQUITY', 'REVENUE', 'EXPENSE'];
const journalTypes = ['GENERAL', 'SALES', 'PURCHASE', 'BANK', 'CASH', 'PAYROLL', 'ADJUSTMENT'];

function field(data: FormData, name: string) {
  return String(data.get(name) ?? '').trim();
}

function SaveForm({
  children,
  submit,
  onSaved,
  onCancel,
}: {
  children: ReactNode;
  submit: (data: FormData) => Promise<unknown>;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const { t } = useLanguage();
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  return (
    <form
      onSubmit={async (event) => {
        event.preventDefault();
        if (saving) return;
        const data = new FormData(event.currentTarget);
        setError('');
        setSaving(true);
        try {
          await submit(data);
          onSaved();
        } catch (error) {
          setError(errorMessage(error));
        } finally {
          setSaving(false);
        }
      }}
    >
      <fieldset disabled={saving}>
        {children}
        <div className="accounting-actions">
          <button type="submit" className="primary">
            {saving ? t('Saving…') : t('Save')}
          </button>
          <button type="button" onClick={onCancel}>
            <Localized text={'Cancel'} />
          </button>
        </div>
      </fieldset>
      {error && <p role="alert">{t(error)}</p>}
    </form>
  );
}

function SetupRows<T>({
  page,
  empty,
  children,
}: {
  page: ReturnType<typeof useAccountingPage<T>>;
  empty: string;
  children: ReactNode;
}) {
  const { t } = useLanguage();
  if (page.loading) return <p role="status">{t('Loading records…')}</p>;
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
      {page.items.length ? children : <p>{empty}</p>}
      <PageControls previous={page.previous} next={page.next} />
    </>
  );
}

export function AccountsSetup({ companyId, companyCurrency, canManage }: SetupProps) {
  const { t } = useLanguage();
  const page = useAccountingPage<Account>(
    `/accounting/accounts${companyId ? `?company_id=${companyId}` : ''}`,
  );
  const [editing, setEditing] = useState<Account | 'new' | null>(null);
  const existing = editing && editing !== 'new' ? editing : null;
  const [type, setType] = useState('ASSET');
  const normal = type === 'ASSET' || type === 'EXPENSE' ? 'DEBIT' : 'CREDIT';
  return (
    <Panel title="Chart of accounts">
      {canManage && !editing && (
        <button
          className="primary"
          onClick={() => {
            setType('ASSET');
            setEditing('new');
          }}
        >
          {t('New account')}
        </button>
      )}
      {editing && (
        <SaveForm
          key={existing?.id ?? 'new'}
          onCancel={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            page.reload();
          }}
          submit={(data) => {
            const name = field(data, 'name');
            if (!name) throw new Error('Enter an account name.');
            if (existing)
              return api(
                `/accounting/accounts/${existing.id}`,
                {
                  account_name: name,
                  is_active: data.has('active'),
                  allow_posting: data.has('posting'),
                },
                undefined,
                'PATCH',
              );
            const code = field(data, 'code');
            if (!code) throw new Error('Enter an account code.');
            return api('/accounting/accounts', {
              company_id: companyId,
              account_code: code,
              account_name: name,
              account_type: type,
              account_class: Number(field(data, 'class')),
              normal_balance: field(data, 'balance'),
              currency: field(data, 'currency').toUpperCase(),
              allow_posting: data.has('posting'),
            });
          }}
        >
          <h3>{existing ? t('Edit {0}', accountLabel(existing)) : t('New account')}</h3>
          {!existing && (
            <label>
              {t('Account code')}
              <input name="code" required maxLength={32} />
            </label>
          )}
          <label>
            {t('Account name')}
            <input name="name" required maxLength={255} defaultValue={existing?.account_name} />
          </label>
          {!existing && (
            <>
              <label>
                {t('Account type')}
                <select
                  name="type"
                  aria-label={t('Account type')}
                  value={type}
                  onChange={(event) => setType(event.target.value)}
                >
                  {accountTypes.map((value) => (
                    <option key={value} value={value}>
                      {t(value)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {t('Account class')}
                <input
                  key={type}
                  name="class"
                  type="number"
                  min={1}
                  max={9}
                  required
                  defaultValue={accountTypes.indexOf(type) + 1}
                />
              </label>
              <label>
                {t('Normal balance')}
                <select
                  key={type}
                  name="balance"
                  aria-label={t('Normal balance')}
                  defaultValue={normal}
                >
                  <option value={'DEBIT'}>{t('DEBIT')}</option>
                  <option value={'CREDIT'}>{t('CREDIT')}</option>
                </select>
              </label>
              <label>
                <Localized text={'Currency'} />
                <input
                  name="currency"
                  required
                  pattern="[A-Za-z]{3}"
                  maxLength={3}
                  defaultValue={companyCurrency}
                />
              </label>
            </>
          )}
          {existing && (
            <label className="accounting-check">
              <input name="active" type="checkbox" defaultChecked={existing.is_active} />
              <Localized text={'Active'} />
            </label>
          )}
          <label className="accounting-check">
            <input
              name="posting"
              type="checkbox"
              defaultChecked={existing?.allow_posting ?? true}
            />
            {t('Allow posting')}
          </label>
        </SaveForm>
      )}
      <SetupRows page={page} empty="No accounts on this page.">
        <TableScroll label="Accounts" className="accounting-table">
          <table>
            <thead>
              <tr>
                <th>{t('Account')}</th>
                <th>{t('Type')}</th>
                <th>
                  <Localized text={'Currency'} />
                </th>
                <th>{t('Posting')}</th>
                {canManage && <th>{t('Action')}</th>}
              </tr>
            </thead>
            <tbody>
              {page.items.map((row) => (
                <tr key={row.id}>
                  <td>{accountLabel(row)}</td>
                  <td>{t(row.account_type)}</td>
                  <td>{row.currency}</td>
                  <td>
                    {!row.is_active
                      ? t('Inactive')
                      : row.allow_posting
                        ? t('Allowed')
                        : t('Disabled')}
                  </td>
                  {canManage && (
                    <td>
                      <button
                        aria-label={t('Edit {0}', row.account_name)}
                        disabled={!!editing}
                        onClick={() => setEditing(row)}
                      >
                        <Localized text={'Edit'} />
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      </SetupRows>
    </Panel>
  );
}

export function JournalsSetup({ companyId, canManage }: SetupProps) {
  const { t } = useLanguage();
  const page = useAccountingPage<Journal>(
    `/accounting/journals${companyId ? `?company_id=${companyId}` : ''}`,
  );
  const [creating, setCreating] = useState(false);
  return (
    <Panel title="Journals">
      {canManage && !creating && (
        <button className="primary" onClick={() => setCreating(true)}>
          {t('New journal')}
        </button>
      )}
      {creating && (
        <SaveForm
          onCancel={() => setCreating(false)}
          onSaved={() => {
            setCreating(false);
            page.reload();
          }}
          submit={(data) => {
            const code = field(data, 'code');
            const name = field(data, 'name');
            if (!code || !name) throw new Error('Enter a journal code and name.');
            return api('/accounting/journals', {
              company_id: companyId,
              journal_code: code,
              journal_name: name,
              journal_type: field(data, 'type'),
            });
          }}
        >
          <h3>{t('New journal')}</h3>
          <label>
            {t('Journal code')}
            <input name="code" required maxLength={16} />
          </label>
          <label>
            {t('Journal name')}
            <input name="name" required maxLength={128} />
          </label>
          <label>
            {t('Journal type')}
            <select name="type" aria-label={t('Journal type')}>
              {journalTypes.map((type) => (
                <option key={type} value={type}>
                  {t(type)}
                </option>
              ))}
            </select>
          </label>
        </SaveForm>
      )}
      <SetupRows page={page} empty="No journals on this page.">
        <TableScroll label="Journals" className="accounting-table">
          <table>
            <thead>
              <tr>
                <th>
                  <Localized text={'Journal'} />
                </th>
                <th>{t('Type')}</th>
                <th>
                  <Localized text={'Status'} />
                </th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((row) => (
                <tr key={row.id}>
                  <td>{journalLabel(row)}</td>
                  <td>{t(row.journal_type)}</td>
                  <td>{row.is_active ? t('Active') : t('Inactive')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      </SetupRows>
    </Panel>
  );
}

const yearLabel = (year: FiscalYear) =>
  `${year.year_name} (${year.start_date} to ${year.end_date})`;
const periodStatus = { OPEN: 'Open', SOFT_LOCKED: 'Soft locked', HARD_LOCKED: 'Hard locked' };

export function PeriodsSetup({ companyId, canManage }: SetupProps) {
  const { t } = useLanguage();
  const page = useAccountingPage<Period>(
    `/accounting/fiscal-periods${companyId ? `?company_id=${companyId}` : ''}`,
  );
  const [editing, setEditing] = useState<'year' | 'period' | Period | null>(null);
  const [year, setYear] = useState<FiscalYear | null>(null);
  const [notice, setNotice] = useState('');
  function closeForm() {
    setEditing(null);
    setYear(null);
  }
  return (
    <Panel title="Fiscal periods">
      {notice && <p role="status">{t(notice)}</p>}
      {canManage && !editing && (
        <div className="accounting-actions">
          <button
            onClick={() => {
              setNotice('');
              setEditing('year');
            }}
          >
            {t('New fiscal year')}
          </button>
          <button
            className="primary"
            onClick={() => {
              setNotice('');
              setEditing('period');
            }}
          >
            {t('New period')}
          </button>
        </div>
      )}
      {editing && (
        <SaveForm
          onCancel={closeForm}
          onSaved={() => {
            setNotice(
              editing === 'year'
                ? 'Fiscal year saved. Create a period when ready.'
                : 'Fiscal period saved.',
            );
            closeForm();
            page.reload();
          }}
          submit={(data) => {
            if (typeof editing === 'object')
              return api(`/accounting/fiscal-periods/${editing.id}/lock`, {
                status: field(data, 'status'),
              });
            const name = field(data, 'name');
            if (!name) throw new Error('Enter a name.');
            const dates = {
              company_id: companyId,
              start_date: field(data, 'start'),
              end_date: field(data, 'end'),
            };
            if (editing === 'year')
              return api('/accounting/fiscal-years', { ...dates, year_name: name });
            if (!year) throw new Error('Choose a fiscal year.');
            return api('/accounting/fiscal-periods', {
              ...dates,
              fiscal_year_id: year.id,
              period_number: Number(field(data, 'number')),
              period_name: name,
            });
          }}
        >
          {typeof editing === 'object' ? (
            <>
              <h3>
                {t('Change status for') + ' '}
                {editing.period_name}
              </h3>
              <p>{t('Posting and reversals require an open period.')}</p>
              <label>
                {t('Period status')}
                <select name="status" aria-label={t('Period status')} defaultValue={editing.status}>
                  {Object.entries(periodStatus).map(([value, name]) => (
                    <option key={value} value={value}>
                      {t(name)}
                    </option>
                  ))}
                </select>
              </label>
            </>
          ) : (
            <>
              <h3>{editing === 'year' ? t('New fiscal year') : t('New period')}</h3>
              {editing === 'period' && (
                <>
                  <AccountingPicker
                    path={`/accounting/fiscal-years?company_id=${companyId}`}
                    name="Fiscal year"
                    label={yearLabel}
                    value={year}
                    onChange={setYear}
                    eligible={(value) => !value.is_closed}
                  />
                  <label>
                    {t('Period number')}
                    <input name="number" type="number" required min={1} max={2147483647} />
                  </label>
                </>
              )}
              <label>
                <Localized text={'Name'} />
                <input name="name" required maxLength={64} />
              </label>
              <label>
                {t('Start date')}
                <input
                  name="start"
                  type="date"
                  required
                  min={year?.start_date}
                  max={year?.end_date}
                />
              </label>
              <label>
                {t('End date')}
                <input
                  name="end"
                  type="date"
                  required
                  min={year?.start_date}
                  max={year?.end_date}
                />
              </label>
            </>
          )}
        </SaveForm>
      )}
      <SetupRows page={page} empty="No fiscal periods on this page.">
        <TableScroll label="Fiscal periods" className="accounting-table">
          <table>
            <thead>
              <tr>
                <th>{t('Period')}</th>
                <th>
                  <Localized text={'Status'} />
                </th>
                {canManage && <th>{t('Action')}</th>}
              </tr>
            </thead>
            <tbody>
              {page.items.map((row) => (
                <tr key={row.id}>
                  <td>{periodLabel(row)}</td>
                  <td>{t(periodStatus[row.status])}</td>
                  {canManage && (
                    <td>
                      <button
                        aria-label={t('Change status for {0}', row.period_name)}
                        disabled={!!editing}
                        onClick={() => {
                          setNotice('');
                          setEditing(row);
                        }}
                      >
                        {t('Change status')}
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      </SetupRows>
    </Panel>
  );
}
