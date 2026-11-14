import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { useEffect, useRef, useState } from 'react';
import { displayDecimal } from '../../money';
import { useAccountingPage } from './data';
import type { Entry } from './data';
import { EntryDetail, entryStatus } from './entry-detail';
import { PageControls } from './picker';

type Line = {
  id: string;
  entry_id: string;
  entry_number: string;
  entry_date: string;
  status: Entry['status'];
  reversal_of_entry_id: string | null;
  debit: string;
  credit: string;
};

export function AccountActivity({
  accountId,
  accountLabel,
  companyId,
  asOf,
  currency,
  userId,
  permissions,
  onBack,
}: {
  accountId: string;
  accountLabel: string;
  companyId: string;
  asOf: string;
  currency: string;
  userId: string;
  permissions: string[];
  onBack: () => void;
}) {
  const { t, language } = useLanguage();
  const [entry, setEntry] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const back = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (entry) back.current?.focus();
    else heading.current?.focus();
  }, [entry]);
  const query = new URLSearchParams({ company_id: companyId, as_of: asOf });
  const page = useAccountingPage<Line>(`/accounting/accounts/${accountId}/activity?${query}`);
  if (entry)
    return (
      <>
        <button
          ref={back}
          type="button"
          onClick={() => {
            setEntry(null);
            page.reload();
          }}
        >
          {t('Back to account activity')}
        </button>
        <EntryDetail
          key={entry}
          id={entry}
          userId={userId}
          permissions={permissions}
          openEntry={setEntry}
        />
      </>
    );
  return (
    <section aria-label={t('Account activity')}>
      <button type="button" onClick={onBack}>
        {t('Back to balances')}
      </button>
      <h3 ref={heading} tabIndex={-1}>
        {accountLabel}
      </h3>
      {page.loading ? (
        <p role="status">{t('Loading account activity…')}</p>
      ) : page.error ? (
        <p role="alert">
          {t(page.error)}{' '}
          <button type="button" onClick={page.reload}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : (
        <>
          {page.items.length ? (
            <TableScroll label="Posted account activity table" className="accounting-table">
              <table className="accounting-activity">
                <caption>
                  {t('Posted lines through') + ' '}
                  {asOf}
                  {currency && ` (${currency})`}
                </caption>
                <thead>
                  <tr>
                    <th scope="col">{t('Entry')}</th>
                    <th scope="col">
                      <Localized text={'Date'} />
                    </th>
                    <th scope="col">
                      <Localized text={'Debit'} />
                    </th>
                    <th scope="col">
                      <Localized text={'Credit'} />
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {page.items.map((line) => (
                    <tr key={line.id}>
                      <th scope="row">
                        <button type="button" onClick={() => setEntry(line.entry_id)}>
                          {line.entry_number}
                        </button>
                        <small>
                          {t(line.reversal_of_entry_id ? t('Reversal') : entryStatus[line.status])}
                        </small>
                      </th>
                      <td>{line.entry_date}</td>
                      <td>{displayDecimal(line.debit, 2, language)}</td>
                      <td>{displayDecimal(line.credit, 2, language)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          ) : (
            <p>{t('No posted activity on this page.')}</p>
          )}
          <PageControls previous={page.previous} next={page.next} />
        </>
      )}
    </section>
  );
}
