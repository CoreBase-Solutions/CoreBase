import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { useState } from 'react';
import { Panel } from '../../components';
import { displayDecimal } from '../../money';
import { AccountActivity } from './account-activity';
import { localDate, useAccountingPage } from './data';
import { PageControls } from './picker';

type Balance = {
  id: string;
  account_code: string;
  account_name: string;
  debit: string;
  credit: string;
  balance: string;
};

type Props = { companyId: string; currency: string; userId: string; permissions: string[] };

export function Balances({ companyId, currency, userId, permissions }: Props) {
  const { t } = useLanguage();
  const [asOf, setAsOf] = useState(localDate);
  return (
    <Panel title="Account balances">
      <label>
        {t('As of date')}
        <input
          type="date"
          value={asOf}
          max="9999-12-31"
          onChange={(event) => setAsOf(event.target.value)}
        />
      </label>
      <p>
        {t(
          'Includes posted entries dated through the selected day. Positive balances are net debits.',
        )}
      </p>
      {/^\d{4}-\d{2}-\d{2}$/.test(asOf) ? (
        <BalanceTable
          key={asOf}
          companyId={companyId}
          asOf={asOf}
          currency={currency}
          userId={userId}
          permissions={permissions}
        />
      ) : (
        <p>{t('Choose an as-of date.')}</p>
      )}
    </Panel>
  );
}

function BalanceTable({
  companyId,
  asOf,
  currency,
  userId,
  permissions,
}: Props & { asOf: string }) {
  const { t, language } = useLanguage();
  const [account, setAccount] = useState<Balance | null>(null);
  const query = new URLSearchParams({ company_id: companyId, as_of: asOf });
  const page = useAccountingPage<Balance>(`/accounting/balances?${query}`);
  if (account)
    return (
      <AccountActivity
        accountId={account.id}
        accountLabel={`${account.account_code} — ${account.account_name}`}
        companyId={companyId}
        asOf={asOf}
        currency={currency}
        userId={userId}
        permissions={permissions}
        onBack={() => {
          setAccount(null);
          page.reload();
        }}
      />
    );
  if (page.loading) return <p role="status">{t('Loading balances…')}</p>;
  if (page.error)
    return (
      <p role="alert">
        {t(page.error)}{' '}
        <button type="button" onClick={page.reload}>
          <Localized text={'Try again'} />
        </button>
      </p>
    );
  return (
    <>
      {page.items.length ? (
        <TableScroll label="Account balances table" className="accounting-table">
          <table className="accounting-balances">
            <caption>
              {t('Balances through') + ' '}
              {asOf}
              {currency && ` (${currency})`}
            </caption>
            <thead>
              <tr>
                <th scope="col">{t('Account')}</th>
                <th scope="col">{t('Debits')}</th>
                <th scope="col">{t('Credits')}</th>
                <th scope="col">{t('Net balance')}</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((account) => (
                <tr key={account.id}>
                  <th scope="row">
                    <button type="button" onClick={() => setAccount(account)}>
                      {account.account_code} <small>{account.account_name}</small>
                    </button>
                  </th>
                  <td>{displayDecimal(account.debit, 2, language)}</td>
                  <td>{displayDecimal(account.credit, 2, language)}</td>
                  <td>{displayDecimal(account.balance, 2, language)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      ) : (
        <p>{t('No accounts on this page.')}</p>
      )}
      <PageControls previous={page.previous} next={page.next} />
    </>
  );
}
