import { Localized, useLanguage } from '../../language';
import { useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError } from '../../api';
import { decimal, scaled } from '../../money';
import { accountLabel, errorMessage, journalLabel, localDate, periodLabel } from './data';
import type { Account, Entry, Journal, Period } from './data';
import { AccountingPicker } from './picker';

type Line = { id: number; account: Account | null; side: 'debit' | 'credit'; amount: string };

function totals(lines: Line[]) {
  let debit = 0n;
  let credit = 0n;
  for (const line of lines) {
    const amount = scaled(line.amount);
    if (line.side === 'debit') debit += amount;
    else credit += amount;
  }
  return { debit, credit };
}

export function EntryForm({
  companyId,
  companyCurrency,
  onSaved,
  onHistory,
}: {
  companyId: string;
  companyCurrency: string;
  onSaved: (id: string) => void;
  onHistory: () => void;
}) {
  const { t } = useLanguage();
  const [journal, setJournal] = useState<Journal | null>(null);
  const [period, setPeriod] = useState<Period | null>(null);
  const [date, setDate] = useState(localDate);
  const [currency, setCurrency] = useState(companyCurrency);
  const [memo, setMemo] = useState('');
  const [lines, setLines] = useState<Line[]>([
    { id: 1, account: null, side: 'debit', amount: '' },
    { id: 2, account: null, side: 'credit', amount: '' },
  ]);
  const [lineId, setLineId] = useState(3);
  const [saving, setSaving] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [error, setError] = useState('');
  const requestKey = useRef(crypto.randomUUID());
  const pending = useRef<object | null>(null);
  const submitting = useRef(false);
  const company = `company_id=${encodeURIComponent(companyId)}`;
  const currencyCode = currency.trim().toUpperCase();
  const validCurrency = /^[A-Z]{3}$/.test(currencyCode);
  let amounts: ReturnType<typeof totals> | undefined;
  try {
    amounts = totals(lines);
  } catch {
    /* Incomplete line amounts have no total. */
  }

  function changeLine(id: number, changes: Partial<Line>) {
    setLines((current) => current.map((line) => (line.id === id ? { ...line, ...changes } : line)));
  }

  function save(event: FormEvent) {
    event.preventDefault();
    if (submitting.current || uncertain) return;
    if (!journal || !period || !validCurrency || lines.some((line) => !line.account)) {
      setError('Choose a journal, an open period, a currency and an account for every line.');
      return;
    }
    if (!amounts || amounts.debit !== amounts.credit) {
      setError(
        'Enter positive amounts with up to six decimal places. Debits and credits must match.',
      );
      return;
    }
    pending.current = {
      company_id: companyId,
      journal_id: journal.id,
      period_id: period.id,
      entry_date: date,
      memo: memo.trim() || null,
      lines: lines.map((line, index) => ({
        account_id: line.account!.id,
        line_number: index + 1,
        currency: currencyCode,
        amount_currency: line.amount.trim(),
        debit_amount: line.side === 'debit' ? line.amount.trim() : '0',
        credit_amount: line.side === 'credit' ? line.amount.trim() : '0',
      })),
    };
    void submit();
  }

  async function submit() {
    if (submitting.current || !pending.current) return;
    submitting.current = true;
    setError('');
    setSaving(true);
    try {
      const entry = await api<Entry>('/accounting/entries', pending.current, requestKey.current);
      onSaved(entry.id);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status >= 500) {
        setUncertain(true);
        setError('The draft may have been saved. Retry the same draft to recover it.');
      } else {
        setError(errorMessage(error));
      }
    } finally {
      submitting.current = false;
      setSaving(false);
    }
  }

  return (
    <form onSubmit={save}>
      <p>
        {t('Record a balanced draft in one currency. A different authorized teammate posts it.')}
      </p>
      <fieldset disabled={saving || uncertain}>
        <label>
          {t('Entry date')}
          <input
            type="date"
            required
            value={date}
            onChange={(event) => {
              setDate(event.target.value);
              setPeriod(null);
            }}
          />
        </label>
        <AccountingPicker
          path={`/accounting/journals?${company}`}
          name="Journal"
          label={journalLabel}
          value={journal}
          onChange={setJournal}
          eligible={(row) => row.is_active}
        />
        {date && (
          <AccountingPicker
            key={date}
            path={`/accounting/fiscal-periods?${company}&on_date=${encodeURIComponent(date)}`}
            name="Fiscal period"
            label={periodLabel}
            value={period}
            onChange={setPeriod}
            eligible={(row) => row.status === 'OPEN'}
          />
        )}
        {companyCurrency ? (
          <p>
            {t('Currency:') + ' '}
            <strong>{companyCurrency}</strong>
          </p>
        ) : (
          <label>
            <Localized text={'Currency'} />
            <input
              required
              maxLength={3}
              value={currency}
              onChange={(event) => {
                setCurrency(event.target.value);
                setLines((current) => current.map((line) => ({ ...line, account: null })));
              }}
            />
          </label>
        )}
        <label>
          <Localized text={'Memo'} />
          <input maxLength={1000} value={memo} onChange={(event) => setMemo(event.target.value)} />
        </label>
        {lines.map((line, index) => (
          <fieldset className="accounting-line" key={line.id}>
            <legend>
              {t('Line') + ' '}
              {index + 1}
            </legend>
            {validCurrency && (
              <AccountingPicker
                path={`/accounting/accounts?${company}&is_active=true`}
                name={`Account for line ${index + 1}`}
                label={accountLabel}
                value={line.account}
                onChange={(account) => changeLine(line.id, { account })}
                eligible={(row) => row.allow_posting && row.currency === currencyCode}
              />
            )}
            <label>
              {t('Side')}
              <select
                aria-label={t('Side for line {0}', index + 1)}
                value={line.side}
                onChange={(event) =>
                  changeLine(line.id, {
                    side: event.target.value === 'credit' ? 'credit' : 'debit',
                  })
                }
              >
                <option value="debit">
                  <Localized text={'Debit'} />
                </option>
                <option value="credit">
                  <Localized text={'Credit'} />
                </option>
              </select>
            </label>
            <label>
              {t('Amount')}
              <input
                aria-label={t('Amount for line {0}', index + 1)}
                inputMode="decimal"
                maxLength={22}
                required
                value={line.amount}
                onChange={(event) => changeLine(line.id, { amount: event.target.value })}
              />
            </label>
            {lines.length > 2 && (
              <button
                type="button"
                onClick={() => setLines((current) => current.filter((item) => item.id !== line.id))}
              >
                {t('Remove line') + ' '}
                {index + 1}
              </button>
            )}
          </fieldset>
        ))}
        <button
          type="button"
          disabled={lines.length >= 200}
          onClick={() => {
            setLines((current) => [
              ...current,
              { id: lineId, account: null, side: 'debit', amount: '' },
            ]);
            setLineId((current) => current + 1);
          }}
        >
          <Localized text={'Add line'} />
        </button>
        {amounts && (
          <p>
            {t('Debits') + ' '}
            <strong>{decimal(amounts.debit, 6)}</strong>
            {' ' + t('· Credits')} <strong>{decimal(amounts.credit, 6)}</strong>
          </p>
        )}
        <button className="primary" type="submit">
          {saving ? t('Saving…') : t('Save draft')}
        </button>
      </fieldset>
      {error && <p role="alert">{t(error)}</p>}
      {uncertain && (
        <button type="button" className="primary" onClick={submit} disabled={saving}>
          {saving ? t('Checking…') : t('Retry same draft')}
        </button>
      )}
      <button type="button" onClick={onHistory} disabled={saving}>
        <Localized text={'Back to entries'} />
      </button>
    </form>
  );
}
