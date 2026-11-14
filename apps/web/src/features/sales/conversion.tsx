import { Localized, useLanguage } from '../../language';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError } from '../../api';
import type { DataRow } from '../../api';
import { Panel } from '../../components';
import { total } from './money';
import type { Quote, Order } from './types';

export const conversionPermissions = [
  'corebase.sales.quote.read',
  'corebase.sales.order.read',
  'corebase.sales.order.manage',
  'corebase.tenancy.read',
  'corebase.foundation.parties.read',
];

export function QuoteConversion({
  quote,
  customerName,
  permissions,
  onCreated,
  onCancel,
}: {
  quote: Quote;
  customerName: string;
  permissions: string[];
  onCreated: (id: string) => void;
  onCancel: () => void;
}) {
  const { t } = useLanguage();
  const [companies, setCompanies] = useState<DataRow[]>([]),
    [selected, setSelected] = useState<DataRow | null>(null);
  const [offset, setOffset] = useState(0),
    [loading, setLoading] = useState(true),
    [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [loadError, setLoadError] = useState('');
  const [missing, setMissing] = useState(false),
    [uncertain, setUncertain] = useState(false),
    [conflict, setConflict] = useState(false);
  const submitting = useRef(false),
    select = useRef<HTMLSelectElement>(null),
    createButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!loading) {
      if (selected) createButton.current?.focus();
      else select.current?.focus();
    }
  }, [loading, selected]);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError('');
    setCompanies([]);
    api<DataRow[]>(`/companies?limit=26&offset=${offset}`)
      .then((rows) => {
        if (!active) return;
        setCompanies(rows);
        if (offset === 0 && rows.length === 1) setSelected(rows[0]);
      })
      .catch((e) => {
        if (active) setLoadError(e instanceof Error ? e.message : 'Could not load companies.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [offset, retry]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (submitting.current || conflict) return;
    if (!selected) {
      setMissing(true);
      select.current?.focus();
      return;
    }
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      const order = await api<Order>(`/sales/quotes/${quote.id}/convert`, {
        company_id: selected.id,
        expected_version: quote.version,
      });
      onCreated(order.id);
    } catch (e) {
      const unknown = !(e instanceof ApiError) || e.status >= 500;
      setUncertain(unknown);
      setConflict(e instanceof ApiError && e.status === 409);
      setError(
        unknown
          ? 'We could not confirm whether the order was created. Try again to open the same order.'
          : e instanceof Error
            ? e.message
            : 'Could not create the order.',
      );
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  return (
    <Panel title="Create draft order">
      <p>
        <strong>{customerName}</strong>
      </p>
      <p>
        {quote.lines.length} {quote.lines.length === 1 ? t('item') : t('items')} ·{' '}
        {total(quote.lines)} {quote.currency}
      </p>
      <form onSubmit={submit} noValidate>
        <fieldset disabled={busy || uncertain || conflict}>
          {loading ? (
            <p role="status">{t('Loading companies…')}</p>
          ) : loadError ? (
            <p role="alert">
              {t(loadError)}{' '}
              <button type="button" onClick={() => setRetry((x) => x + 1)}>
                <Localized text={'Try again'} />
              </button>
            </p>
          ) : selected ? (
            <p>
              {t('Company:') + ' '}
              <strong>{String(selected.name)}</strong>
              {(companies.length > 1 || offset > 0) && (
                <button type="button" className="text-button" onClick={() => setSelected(null)}>
                  <Localized text={'Change'} />
                </button>
              )}
            </p>
          ) : !companies.length && offset === 0 ? (
            <p>
              {t('No company has been set up.')}{' '}
              {permissions.includes('corebase.tenancy.manage') ? (
                <a href="/app/company">
                  <Localized text={'Set up your company'} />
                </a>
              ) : (
                'Ask your administrator to set up a company.'
              )}
            </p>
          ) : (
            <>
              <label>
                <Localized text={'Company'} />
                <select
                  aria-label={t('Company')}
                  ref={select}
                  aria-invalid={missing}
                  aria-describedby={missing ? 'sales-company-error' : undefined}
                  value=""
                  onChange={(event) => {
                    setSelected(companies.find((row) => row.id === event.target.value) ?? null);
                    setMissing(false);
                  }}
                >
                  <option value="">{t('Choose a company')}</option>
                  {companies.slice(0, 25).map((row) => (
                    <option key={String(row.id)} value={String(row.id)}>
                      {String(row.name)}
                    </option>
                  ))}
                </select>
              </label>
              {missing && (
                <p className="sales-error" id="sales-company-error">
                  {t('Choose a company.')}
                </p>
              )}
              <div className="sales-actions">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset((x) => Math.max(0, x - 25))}
                >
                  {t('Previous companies')}
                </button>
                <button
                  type="button"
                  disabled={companies.length <= 25}
                  onClick={() => setOffset((x) => x + 25)}
                >
                  {t('More companies')}
                </button>
              </div>
            </>
          )}
        </fieldset>
        <p className="muted">
          {t(
            'The customer, currency and items will be copied from this quotation. The order will be a draft.',
          )}
        </p>
        {error && (
          <p role="alert" className="form-error">
            {t(error)}
          </p>
        )}
        <div className="sales-actions">
          <button type="button" className="secondary" disabled={busy} onClick={onCancel}>
            {conflict ? t('Reload quotation') : uncertain ? t('Check quotation') : t('Cancel')}
          </button>
          <button
            ref={createButton}
            className="primary"
            disabled={busy || loading || !selected || conflict}
          >
            {busy ? t('Creating…') : uncertain ? t('Try again') : t('Create draft order')}
          </button>
        </div>
      </form>
    </Panel>
  );
}
