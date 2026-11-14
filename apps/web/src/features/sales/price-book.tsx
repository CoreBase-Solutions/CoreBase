import { Localized, useLanguage } from '../../language';
import { TableScroll } from '../../table-scroll';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError } from '../../api';
import type { DataRow } from '../../api';
import { Panel } from '../../components';
import { displayDecimal, scaled, uppercaseCurrencyInput } from '../../money';
import { CustomerPicker } from './document-form';

export const pricingRead = 'corebase.sales.pricing.read';
const pricingManage = 'corebase.sales.pricing.manage';
type Price = { id: string; product_code: string; unit_price: string; currency: string };
const message = (error: unknown) =>
  error instanceof Error ? error.message : 'Could not complete the request.';

export function PriceBook({ permissions }: { permissions: string[] }) {
  const { t } = useLanguage();
  const [customer, setCustomer] = useState<DataRow | null>(null);
  return (
    <Panel title="Customer prices">
      <CustomerPicker
        value={customer}
        onChange={setCustomer}
        permissions={[]}
        onBusy={() => {}}
        invalid={false}
      />
      {customer ? (
        <CustomerPrices
          key={String(customer.id)}
          customer={String(customer.id)}
          canManage={permissions.includes(pricingManage)}
        />
      ) : (
        <p>{t('Choose a customer to see saved prices.')}</p>
      )}
    </Panel>
  );
}

function CustomerPrices({ customer, canManage }: { customer: string; canManage: boolean }) {
  const { t, language } = useLanguage();
  const [query, setQuery] = useState('');
  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  const [editing, setEditing] = useState<Price | 'new' | null>(null);
  const [result, setResult] = useState<{ key: string; rows: Price[]; error: string }>();
  const key = `${offset}:${reload}:${search}`;
  useEffect(() => {
    let active = true;
    const params = new URLSearchParams({
      party_id: customer,
      q: search,
      limit: '26',
      offset: String(offset),
    });
    api<Price[]>(`/sales/prices?${params}`)
      .then((rows) => {
        if (active) setResult({ key, rows, error: '' });
      })
      .catch((error) => {
        if (active) setResult({ key, rows: [], error: message(error) });
      });
    return () => {
      active = false;
    };
  }, [customer, key, offset, search]);
  const page = result?.key === key ? result : undefined;
  if (editing)
    return (
      <PriceEditor
        customer={customer}
        price={editing === 'new' ? undefined : editing}
        onCancel={() => setEditing(null)}
        onDone={() => {
          setEditing(null);
          setOffset(0);
          setQuery('');
          setSearch('');
          setReload((value) => value + 1);
        }}
      />
    );
  return (
    <>
      <form
        className="sales-actions"
        onSubmit={(event) => {
          event.preventDefault();
          setSearch(query.trim());
          setOffset(0);
          setReload((value) => value + 1);
        }}
      >
        <label>
          {t('Find product code')}
          <input value={query} maxLength={100} onChange={(event) => setQuery(event.target.value)} />
        </label>
        <button type="submit" className="secondary">
          <Localized text={'Search'} />
        </button>
        {canManage && (
          <button type="button" className="primary" onClick={() => setEditing('new')}>
            {t('Set price')}
          </button>
        )}
      </form>
      {!page ? (
        <p role="status">{t('Loading prices…')}</p>
      ) : page.error ? (
        <p role="alert">
          {t(page.error)}{' '}
          <button type="button" onClick={() => setReload((value) => value + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : (
        <>
          {page.rows.length ? (
            <TableScroll label="Saved customer prices" className="sales-table-scroll">
              <table>
                <thead>
                  <tr>
                    <th scope="col">{t('Product code')}</th>
                    <th scope="col">
                      <Localized text={'Unit price'} />
                    </th>
                    {canManage && <th scope="col">{t('Action')}</th>}
                  </tr>
                </thead>
                <tbody>
                  {page.rows.slice(0, 25).map((price) => (
                    <tr key={price.product_code}>
                      <th scope="row">{price.product_code}</th>
                      <td>
                        {displayDecimal(price.unit_price, 2, language)} {price.currency}
                      </td>
                      {canManage && (
                        <td>
                          <button
                            type="button"
                            onClick={() => setEditing(price)}
                            aria-label={t('Edit price for {0}', price.product_code)}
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
          ) : (
            <p>{t('No matching prices.')}</p>
          )}
          {(offset > 0 || page.rows.length > 25) && (
            <nav className="pagination" aria-label={t('Customer price pages')}>
              <button
                className="secondary"
                type="button"
                disabled={!offset}
                onClick={() => setOffset(offset - 25)}
              >
                {t('Previous')}
              </button>
              <span>
                {t('Page') + ' '}
                {Math.floor(offset / 25) + 1}
              </span>
              <button
                className="secondary"
                type="button"
                disabled={page.rows.length <= 25}
                onClick={() => setOffset(offset + 25)}
              >
                {t('Next')}
              </button>
            </nav>
          )}
        </>
      )}
    </>
  );
}

function PriceEditor({
  customer,
  price,
  onCancel,
  onDone,
}: {
  customer: string;
  price?: Price;
  onCancel: () => void;
  onDone: () => void;
}) {
  const { t } = useLanguage();
  const [code, setCode] = useState(price?.product_code ?? '');
  const [amount, setAmount] = useState(price ? displayDecimal(price.unit_price) : '');
  const [currency, setCurrency] = useState(price?.currency ?? '');
  const [busy, setBusy] = useState(false);
  const [needsReload, setNeedsReload] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [error, setError] = useState('');
  const submitting = useRef(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (submitting.current || needsReload) return;
    if (!archiving) {
      if (!code.trim() || !/^[A-Z]{3}$/.test(currency)) {
        setError('Enter a product code and a three-letter currency.');
        return;
      }
      try {
        scaled(amount);
      } catch (error) {
        setError(message(error));
        return;
      }
    }
    setBusy(true);
    submitting.current = true;
    setError('');
    try {
      if (archiving && price) {
        await api(`/sales/prices/${price.id}`, undefined, undefined, 'DELETE');
      } else {
        await api('/sales/prices', {
          party_id: customer,
          product_code: price ? code : code.trim(),
          unit_price: amount.trim(),
          currency,
          expected_price_id: price?.id ?? null,
        });
      }
      onDone();
    } catch (error) {
      const lost = !(error instanceof ApiError) || error.status >= 500;
      setNeedsReload(lost || (error instanceof ApiError && error.status === 409));
      setError(
        lost ? 'The response was lost. Check saved prices before trying again.' : error.message,
      );
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit}>
      <fieldset disabled={busy || needsReload || archiving}>
        <label>
          {t('Product code')}
          <input
            value={code}
            readOnly={!!price}
            maxLength={100}
            onChange={(event) => setCode(event.target.value.trimStart())}
          />
        </label>
        <label>
          <Localized text={'Unit price'} />
          <input
            value={amount}
            inputMode="decimal"
            onChange={(event) => setAmount(event.target.value)}
          />
        </label>
        <label>
          <Localized text={'Currency'} />
          <input
            value={currency}
            maxLength={3}
            onChange={(event) => setCurrency(uppercaseCurrencyInput(event.target.value))}
          />
        </label>
      </fieldset>
      {archiving && (
        <p>
          {t('Archive the saved price for') + ' '}
          {code}
          {t('? Existing quotations and orders keep their prices.')}
        </p>
      )}
      {error && <p role="alert">{t(error)}</p>}
      <div className="sales-actions">
        {needsReload ? (
          <button type="button" onClick={onDone}>
            {t('Check saved prices')}
          </button>
        ) : (
          <>
            <button className="primary" type="submit" disabled={busy}>
              {busy ? t('Saving…') : archiving ? t('Confirm archive') : t('Save price')}
            </button>
            {price && !archiving && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setArchiving(true);
                  setError('');
                }}
              >
                {t('Archive price')}
              </button>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={
                archiving
                  ? () => {
                      setArchiving(false);
                      setError('');
                    }
                  : onCancel
              }
            >
              {archiving ? t('Keep price') : t('Cancel')}
            </button>
          </>
        )}
      </div>
    </form>
  );
}
