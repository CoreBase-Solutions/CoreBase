import { Localized, useLanguage } from '../../language';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError } from '../../api';
import type { DataRow } from '../../api';
import { Panel } from '../../components';
import { InlineCustomer } from '../../customers';
import { OrderStockItem } from '../../order-stock-item';
import { decimal, lineErrors, lineTotal, total } from './money';
import type { SalesLine } from './money';
import { uppercaseCurrencyInput } from '../../money';
import type { Order, Quote } from './types';

const message = (e: unknown) =>
  e instanceof Error ? e.message : 'Could not complete the request.';
const blankLine = (): SalesLine => ({
  product_code: '',
  unit_of_measure: 'each',
  quantity: '1',
  unit_price: '',
});

export function CustomerPicker({
  value,
  onChange,
  permissions,
  onBusy,
  invalid,
}: {
  value: DataRow | null;
  onChange: (party: DataRow | null) => void;
  permissions: string[];
  onBusy: (busy: boolean) => void;
  invalid: boolean;
}) {
  const { t } = useLanguage();
  const [query, setQuery] = useState(''),
    [rows, setRows] = useState<DataRow[]>([]),
    [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(true),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setBusy(true);
    setError('');
    setRows([]);
    const timer = setTimeout(() => {
      api<DataRow[]>(
        `/foundation/parties?active=true&limit=26&offset=${offset}&q=${encodeURIComponent(query)}`,
      )
        .then((data) => {
          if (active) setRows(data);
        })
        .catch((e) => {
          if (active) setError(message(e));
        })
        .finally(() => {
          if (active) setBusy(false);
        });
    }, 200);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [query, offset, retry]);
  return (
    <div>
      {value ? (
        <p>
          {t('Customer:') + ' '}
          <strong>{String(value.name)}</strong>{' '}
          <button type="button" className="text-button" onClick={() => onChange(null)}>
            <Localized text={'Change'} />
          </button>
        </p>
      ) : (
        <>
          <label>
            {t('Search customers')}
            <input
              aria-invalid={invalid}
              aria-describedby={invalid ? 'sales-customer-error' : undefined}
              value={query}
              maxLength={200}
              onChange={(e) => {
                setQuery(e.target.value);
                setOffset(0);
              }}
            />
          </label>
          {busy ? (
            <p role="status">{t('Finding customers…')}</p>
          ) : error ? (
            <p role="alert">
              {t(error)}{' '}
              <button type="button" onClick={() => setRetry((x) => x + 1)}>
                <Localized text={'Try again'} />
              </button>
            </p>
          ) : (
            <label>
              <Localized text={'Customer'} />
              <select
                aria-label={t('Customer')}
                aria-invalid={invalid}
                aria-describedby={invalid ? 'sales-customer-error' : undefined}
                value=""
                onChange={(e) => onChange(rows.find((row) => row.id === e.target.value) ?? null)}
              >
                <option value="">
                  {rows.length ? t('Choose a customer') : t('No matching customers')}
                </option>
                {rows.slice(0, 25).map((row) => (
                  <option key={String(row.id)} value={String(row.id)}>
                    {String(row.name)} (
                    {row.party_kind === 'person' ? t('Person') : t('Organization')})
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="sales-actions">
            <button
              type="button"
              disabled={busy || offset === 0}
              onClick={() => setOffset((x) => Math.max(0, x - 25))}
            >
              {t('Previous customers')}
            </button>
            <button
              type="button"
              disabled={busy || !!error || rows.length <= 25}
              onClick={() => setOffset((x) => x + 25)}
            >
              {t('More customers')}
            </button>
          </div>
          {permissions.includes('corebase.foundation.parties.manage') && (
            <InlineCustomer onCreated={onChange} onBusy={onBusy} />
          )}
        </>
      )}
    </div>
  );
}

export function SalesDocumentForm({
  permissions,
  inventoryEnabled,
  onSaved,
  onCancel,
  initial,
  initialCustomer,
  order,
  copyFrom,
}: {
  permissions: string[];
  inventoryEnabled?: boolean;
  onSaved: (id: string) => void;
  onCancel: (checkQuotations?: boolean) => void;
  initial?: Quote;
  initialCustomer?: DataRow;
  order?: Order;
  copyFrom?: Pick<Quote, 'currency' | 'lines'>;
}) {
  const { t } = useLanguage();
  const [customer, setCustomer] = useState<DataRow | null>(initialCustomer ?? null),
    [currency, setCurrency] = useState(
      order?.currency ?? initial?.currency ?? copyFrom?.currency ?? '',
    );
  const savedLines = order?.lines ?? initial?.lines ?? copyFrom?.lines;
  const [lines, setLines] = useState<SalesLine[]>(
    savedLines?.length ? savedLines.map((line) => ({ ...line })) : [blankLine()],
  );
  const [errors, setErrors] = useState<Record<string, string>>({}),
    [error, setError] = useState('');
  const [busy, setBusy] = useState(false),
    [customerBusy, setCustomerBusy] = useState(false),
    [uncertain, setUncertain] = useState(false),
    [conflict, setConflict] = useState(false),
    [loadingPrice, setLoadingPrice] = useState(false);
  const submitting = useRef(false),
    applyingPrice = useRef(false),
    form = useRef<HTMLFormElement>(null),
    editedCurrency = useRef(false);
  const creationKey = useRef<string | null>(null);
  const creating = !initial && !order;
  useEffect(() => {
    if (initial || order || copyFrom)
      form.current?.querySelector<HTMLInputElement>('input')?.focus();
  }, [initial, order, copyFrom]);
  useEffect(() => {
    if (initial || order || copyFrom) return;
    if (!permissions.includes('corebase.tenancy.read')) return;
    let active = true;
    api<DataRow[]>('/companies?limit=2')
      .then((rows) => {
        if (
          active &&
          !editedCurrency.current &&
          rows.length === 1 &&
          /^[A-Z]{3}$/.test(String(rows[0].currency ?? ''))
        )
          setCurrency(String(rows[0].currency));
      })
      .catch(() => {
        /* Currency remains an explicit choice when company defaults are unavailable. */
      });
    return () => {
      active = false;
    };
  }, [permissions, initial, order, copyFrom]);
  function change(index: number, field: keyof SalesLine, value: string) {
    setErrors((previous) => {
      const next = { ...previous };
      delete next[`${index}.${field}`];
      return next;
    });
    setLines((rows) => rows.map((line, i) => (i === index ? { ...line, [field]: value } : line)));
  }
  const priceCustomer = order?.customer_party_id ?? customer?.id;
  const canUsePrice =
    !!priceCustomer &&
    /^[A-Z]{3}$/.test(currency) &&
    permissions.includes('corebase.sales.pricing.read');

  async function applyPrice(index: number) {
    if (!canUsePrice || applyingPrice.current || submitting.current || conflict || uncertain)
      return;
    applyingPrice.current = true;
    setLoadingPrice(true);
    setError('');
    try {
      const price = await api<{ unit_price: string; currency: string } | null>(
        '/sales/prices/resolve',
        {
          party_id: priceCustomer,
          product_code: lines[index].product_code.trim(),
        },
      );
      if (!price) setError('There is no saved price for this customer and product.');
      else if (price.currency !== currency)
        setError(`The saved price is in ${price.currency}. Enter a price in ${currency}.`);
      else change(index, 'unit_price', price.unit_price);
    } catch (error) {
      setError(message(error));
    } finally {
      applyingPrice.current = false;
      setLoadingPrice(false);
    }
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (
      submitting.current ||
      applyingPrice.current ||
      customerBusy ||
      (uncertain && !creating) ||
      conflict
    )
      return;
    const next: Record<string, string> = {};
    if (!order && !customer) next.customer = 'Choose a customer.';
    if (!/^[A-Z]{3}$/.test(currency))
      next.currency = 'Enter a three-letter currency code, such as USD or AZN.';
    lines.forEach((line, i) =>
      Object.entries(lineErrors(line)).forEach(([field, text]) => {
        next[`${i}.${field}`] = text;
      }),
    );
    setErrors(next);
    setError('');
    if (Object.keys(next).length) {
      requestAnimationFrame(() =>
        form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(),
      );
      return;
    }
    submitting.current = true;
    setBusy(true);
    if (creating) creationKey.current ??= crypto.randomUUID();
    try {
      const items = lines.map((line) => ({
        product_code: line.product_code.trim(),
        unit_of_measure: line.unit_of_measure.trim(),
        quantity: line.quantity.trim(),
        unit_price: line.unit_price.trim(),
      }));
      const saved = order
        ? await api<Order>(
            `/sales/orders/${order.id}`,
            { expected_version: order.draft_version, lines: items },
            undefined,
            'PATCH',
          )
        : await api<Quote>(
            initial ? `/sales/quotes/${initial.id}` : '/sales/quotes',
            {
              ...(initial ? { expected_version: initial.version } : {}),
              party_id: customer!.id,
              currency,
              lines: items,
            },
            creationKey.current ?? undefined,
            initial ? 'PATCH' : undefined,
          );
      onSaved(saved.id);
    } catch (e) {
      const unknown = !(e instanceof ApiError) || e.status >= 500;
      setUncertain(unknown || uncertain);
      setConflict((!creating || uncertain) && e instanceof ApiError && e.status === 409);
      setError(
        unknown
          ? order
            ? 'We could not confirm whether your changes were saved. Reload the order before trying again.'
            : initial
              ? 'We could not confirm whether your changes were saved. Reload the quotation before trying again.'
              : 'We could not confirm whether this quotation was saved. Retry this save to recover the same quotation.'
          : message(e),
      );
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  let amount = '—';
  try {
    amount = `${total(lines)} ${currency}`;
  } catch {
    /* Incomplete lines have no total. */
  }
  return (
    <Panel
      title={
        order
          ? 'Edit order items'
          : initial
            ? 'Edit quotation'
            : copyFrom
              ? 'Duplicate quotation'
              : 'Quotation details'
      }
    >
      {copyFrom && (
        <p className="muted">
          {t('Review the copied details, then save a new quotation.')}
          {!initialCustomer && ' ' + t('Choose an active customer for this copy.')}
        </p>
      )}
      <form onSubmit={submit} ref={form} noValidate>
        <fieldset disabled={busy || uncertain || loadingPrice}>
          {order ? (
            <p>
              {t('Currency:') + ' '}
              {currency}
            </p>
          ) : (
            <div className="sales-fields">
              <div>
                <CustomerPicker
                  value={customer}
                  onChange={(party) => {
                    setCustomer(party);
                    setErrors((previous) => {
                      const next = { ...previous };
                      delete next.customer;
                      return next;
                    });
                  }}
                  permissions={permissions}
                  onBusy={setCustomerBusy}
                  invalid={!!errors.customer}
                />
                {errors.customer && (
                  <p className="sales-error" role="alert" id="sales-customer-error">
                    {t(errors.customer)}
                  </p>
                )}
              </div>
              <label>
                <Localized text={'Currency'} />
                <input
                  aria-label={t('Currency')}
                  aria-invalid={!!errors.currency}
                  aria-describedby={errors.currency ? 'sales-currency-error' : undefined}
                  value={currency}
                  maxLength={3}
                  placeholder={t('e.g. AZN')}
                  onChange={(e) => {
                    editedCurrency.current = true;
                    setCurrency(uppercaseCurrencyInput(e.target.value));
                    setErrors((previous) => {
                      const next = { ...previous };
                      delete next.currency;
                      return next;
                    });
                  }}
                />
                {errors.currency && (
                  <span className="sales-error" id="sales-currency-error">
                    {t(errors.currency)}
                  </span>
                )}
              </label>
            </div>
          )}
          {inventoryEnabled && permissions.includes('corebase.inventory.catalog.read') && (
            <OrderStockItem
              lines={lines}
              onChange={(items) => {
                setLines(items);
                setErrors({});
              }}
            />
          )}
          <div className="sales-lines">
            {lines.map((line, index) => {
              let amount = '—';
              try {
                amount = decimal(lineTotal(line));
              } catch {
                /* Incomplete line. */
              }
              return (
                <section className="sales-line" key={index} aria-label={t('Line {0}', index + 1)}>
                  <div className="sales-line-fields">
                    {(['product_code', 'unit_of_measure', 'quantity', 'unit_price'] as const).map(
                      (field) => {
                        const key = `${index}.${field}`;
                        return (
                          <label key={field}>
                            {
                              {
                                product_code: 'Item',
                                unit_of_measure: 'Unit',
                                quantity: 'Quantity',
                                unit_price: 'Unit price',
                              }[field]
                            }
                            <input
                              aria-label={t(
                                '{0} {1}',
                                t(
                                  {
                                    product_code: 'Item',
                                    unit_of_measure: 'Unit',
                                    quantity: 'Quantity',
                                    unit_price: 'Unit price',
                                  }[field],
                                ),
                                index + 1,
                              )}
                              aria-invalid={!!errors[key]}
                              aria-describedby={errors[key] ? `sales-${index}-${field}` : undefined}
                              inputMode={
                                ['quantity', 'unit_price'].includes(field) ? 'decimal' : undefined
                              }
                              value={line[field]}
                              maxLength={
                                field === 'product_code'
                                  ? 100
                                  : field === 'unit_of_measure'
                                    ? 50
                                    : 60
                              }
                              onChange={(e) => change(index, field, e.target.value)}
                            />
                            {errors[key] && (
                              <span className="sales-error" id={`sales-${index}-${field}`}>
                                {t(errors[key])}
                              </span>
                            )}
                          </label>
                        );
                      },
                    )}
                  </div>
                  <div className="sales-line-footer">
                    <span>
                      {t('Line total:') + ' '}
                      {amount} {currency}
                    </span>
                    {canUsePrice && !!line.product_code.trim() && (
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => void applyPrice(index)}
                        aria-label={t('Use saved price for item {0}', index + 1)}
                      >
                        {t('Use saved price')}
                      </button>
                    )}
                    <button
                      className="text-button"
                      type="button"
                      disabled={lines.length === 1}
                      aria-label={t('Remove item {0}', index + 1)}
                      onClick={() => {
                        setLines((rows) => rows.filter((_, i) => i !== index));
                        setErrors({});
                      }}
                    >
                      {t('Remove')}
                    </button>
                  </div>
                </section>
              );
            })}
          </div>
          <button
            type="button"
            className="secondary"
            disabled={lines.length >= 200}
            onClick={() => setLines((rows) => [...rows, blankLine()])}
          >
            <Localized text={'Add line'} />
          </button>
          <p className="sales-total" aria-live="polite">
            {t('Total:') + ' '}
            <strong>{amount}</strong>
          </p>
        </fieldset>
        {error && (
          <p role="alert" className="form-error">
            {t(error)}
          </p>
        )}
        <div className="sales-actions">
          <button
            type="button"
            className="secondary"
            disabled={busy || customerBusy || loadingPrice}
            onClick={() => onCancel(creating && uncertain)}
          >
            {creating && uncertain
              ? t('Check quotations')
              : conflict
                ? t('Discard edits and reload')
                : uncertain
                  ? order
                    ? t('Reload order')
                    : t('Reload quotation')
                  : t('Cancel')}
          </button>
          <button
            className="primary"
            disabled={busy || customerBusy || (uncertain && !creating) || conflict || loadingPrice}
          >
            {busy
              ? t('Saving…')
              : !creating
                ? t('Save changes')
                : uncertain
                  ? t('Retry save')
                  : t('Save quotation')}
          </button>
        </div>
      </form>
    </Panel>
  );
}
