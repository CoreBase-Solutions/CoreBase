import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { useEffect, useRef, useState } from 'react';
import { api, ApiError } from '../../api';
import { Panel } from '../../components';
import { displayDecimal } from '../../money';
import { accountLabel, accountingPermission, errorMessage } from './data';
import type { Account, Entry } from './data';

export const entryStatus = {
  DRAFT: 'Draft',
  PENDING_APPROVAL: 'Pending approval',
  POSTED: 'Posted',
  REVERSED: 'Reversed',
};

async function readNames(lines: Entry['lines']) {
  const ids = [...new Set(lines.map((line) => line.account_id))];
  const names: Record<string, string> = {};
  for (let offset = 0; offset < ids.length; offset += 10) {
    await Promise.all(
      ids.slice(offset, offset + 10).map(async (id) => {
        try {
          names[id] = accountLabel(await api<Account>(`/accounting/accounts/${id}`));
        } catch {
          names[id] = 'Account unavailable';
        }
      }),
    );
  }
  return names;
}

export function EntryDetail({
  id,
  userId,
  permissions,
  openEntry,
}: {
  id: string;
  userId: string;
  permissions: string[];
  openEntry: (id: string) => void;
}) {
  const { t, language } = useLanguage();
  const [entry, setEntry] = useState<Entry | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [reversal, setReversal] = useState<Entry | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const [version, setVersion] = useState(0);
  const [confirm, setConfirm] = useState<'post' | 'reverse' | null>(null);
  const [reason, setReason] = useState('');
  const [date, setDate] = useState('');
  const [saving, setSaving] = useState(false);
  const postKey = useRef(crypto.randomUUID());
  const canReadAccounts = permissions.includes(accountingPermission('accounts'));
  const canPost = permissions.includes(accountingPermission('entries', 'post'));
  const canReverse = permissions.includes(accountingPermission('entries', 'reverse'));

  useEffect(() => {
    let current = true;
    setLoading(true);
    setError('');
    setEntry(null);
    setReversal(null);
    setNames({});
    api<Entry>(`/accounting/entries/${id}`)
      .then((row) => {
        if (!current) return;
        setEntry(row);
        if (canReadAccounts)
          void readNames(row.lines).then((labels) => {
            if (current) setNames(labels);
          });
        if (row.status === 'REVERSED') {
          void api<Entry[]>(`/accounting/entries?reversal_of_entry_id=${id}&limit=1`)
            .then(([found]) => {
              if (current && found) setReversal(found);
            })
            .catch(() => {
              /* The original entry remains readable if lookup fails. */
            });
        }
      })
      .catch((error) => {
        if (current) setError(errorMessage(error));
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [id, version, canReadAccounts]);

  async function save(action: 'post' | 'reverse') {
    if (saving || !entry) return;
    if (action === 'reverse' && reason.trim().length < 3) {
      setActionError('Enter a reversal reason with at least three characters.');
      return;
    }
    setSaving(true);
    setActionError('');
    try {
      const saved = await api<Entry>(
        `/accounting/entries/${id}/${action}`,
        action === 'reverse'
          ? { reason: reason.trim(), accounting_date: date || entry.entry_date }
          : {},
        action === 'post' ? postKey.current : undefined,
      );
      setConfirm(null);
      if (action === 'reverse') openEntry(saved.id);
      else {
        setEntry(saved);
        setVersion((current) => current + 1);
      }
    } catch (error) {
      const unknown = !(error instanceof ApiError) || error.status >= 500;
      setActionError(
        unknown
          ? 'The response was lost. Check the saved status before trying again.'
          : errorMessage(error),
      );
      if (unknown || (error instanceof ApiError && error.status === 409)) {
        setConfirm(null);
        setEntry(null);
        setVersion((current) => current + 1);
      }
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <p role="status">{t('Loading journal entry…')}</p>;
  if (!entry)
    return (
      <p role="alert">
        {error || t('Entry unavailable.')}{' '}
        <button onClick={() => setVersion((current) => current + 1)}>{t('Reload entry')}</button>
      </p>
    );
  const maker = entry.created_by_user_id === userId;
  const debit = displayDecimal(entry.total_debit, 2, language);
  const credit = displayDecimal(entry.total_credit, 2, language);
  const balanced = debit === credit && debit !== '0.00';
  return (
    <Panel title={entry.entry_number}>
      <p>
        <strong>{t(entryStatus[entry.status])}</strong> · {entry.entry_date}
      </p>
      {entry.memo && <p>{entry.memo}</p>}
      {entry.reversal_reason && (
        <p>
          {t('Reversal reason:') + ' '}
          {entry.reversal_reason}
        </p>
      )}
      {entry.reversal_of_entry_id && (
        <button onClick={() => openEntry(entry.reversal_of_entry_id!)}>
          {t('Open original entry')}
        </button>
      )}
      {reversal && (
        <button onClick={() => openEntry(reversal.id)}>
          {t('Open reversal') + ' '}
          {reversal.entry_number}
        </button>
      )}
      <TableScroll label="Journal entry lines" className="accounting-table">
        <table>
          <thead>
            <tr>
              <th>{t('Account')}</th>
              <th>
                <Localized text={'Debit'} />
              </th>
              <th>
                <Localized text={'Credit'} />
              </th>
              <th>{t('Line currency')}</th>
            </tr>
          </thead>
          <tbody>
            {entry.lines.map((line, index) => (
              <tr key={line.id}>
                <td>
                  {canReadAccounts
                    ? (names[line.account_id] ?? t('Loading account…'))
                    : t('Line {0} (account details restricted)', index + 1)}
                  {line.description && <small>{line.description}</small>}
                </td>
                <td>{displayDecimal(line.debit_amount, 2, language)}</td>
                <td>{displayDecimal(line.credit_amount, 2, language)}</td>
                <td>{line.currency}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th>
                <Localized text={'Total'} />
              </th>
              <td>{debit}</td>
              <td>{credit}</td>
              <td />
            </tr>
          </tfoot>
        </table>
      </TableScroll>
      {entry.status === 'DRAFT' && !balanced && (
        <p>{t('Debits and credits must match before posting.')}</p>
      )}
      {entry.status === 'DRAFT' && maker && (
        <p>{t('A different authorized teammate must post this draft.')}</p>
      )}
      {actionError && <p role="alert">{t(actionError)}</p>}
      {confirm === 'post' ? (
        <div className="accounting-actions">
          <p>
            {t(
              'Post this balanced entry to the ledger? Corrections to posted entries use a reversal.',
            )}
          </p>
          <button className="primary" disabled={saving} onClick={() => save('post')}>
            {saving ? t('Posting…') : t('Confirm posting')}
          </button>
          <button disabled={saving} onClick={() => setConfirm(null)}>
            {t('Keep draft')}
          </button>
        </div>
      ) : (
        entry.status === 'DRAFT' &&
        canPost &&
        !maker &&
        balanced && (
          <button className="primary" onClick={() => setConfirm('post')}>
            <Localized text={'Post entry'} />
          </button>
        )
      )}
      {confirm === 'reverse' ? (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void save('reverse');
          }}
        >
          <fieldset disabled={saving}>
            <p>
              {t('Reverse this entry by posting a compensating entry in an open fiscal period.')}
            </p>
            <label>
              {t('Reversal date')}
              <input
                type="date"
                required
                value={date}
                onChange={(event) => setDate(event.target.value)}
              />
            </label>
            <label>
              {t('Reason')}
              <input
                required
                minLength={3}
                maxLength={500}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
            <button type="submit" className="primary">
              {saving ? t('Reversing…') : t('Confirm reversal')}
            </button>
            <button type="button" onClick={() => setConfirm(null)}>
              {t('Keep entry')}
            </button>
          </fieldset>
        </form>
      ) : (
        entry.status === 'POSTED' &&
        canReverse &&
        !maker && (
          <button
            onClick={() => {
              setDate(entry.entry_date);
              setConfirm('reverse');
            }}
          >
            <Localized text={'Reverse entry'} />
          </button>
        )
      )}
    </Panel>
  );
}
