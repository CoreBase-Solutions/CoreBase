import { Localized, useLanguage } from '../../language';
import { useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError } from '../../api';
import type { DataRow } from '../../api';
import { Panel } from '../../components';
import { decimal, lineErrors, lineTotal, total, uppercaseCurrencyInput } from '../../money';
import type { DocumentLine } from '../../money';
import { OrderStockItem } from '../../order-stock-item';
import { CompanyPicker } from './company-picker';
import { SupplierPicker } from './supplier-picker';
import type { PurchaseOrder, Supplier } from './types';

const blank = (): DocumentLine => ({
  product_code: '',
  unit_of_measure: 'each',
  quantity: '1',
  unit_price: '',
});
const fields = {
  product_code: 'Item',
  unit_of_measure: 'Unit',
  quantity: 'Quantity',
  unit_price: 'Unit price',
} as const;

export function OrderForm({
  permissions,
  onSaved,
  onCancel,
  draft,
  copyFrom,
  inventoryEnabled,
  request = false,
}: {
  permissions: string[];
  onSaved: (id: string) => void;
  onCancel: (checkOrders?: boolean) => void;
  draft?: PurchaseOrder;
  copyFrom?: Pick<PurchaseOrder, 'currency' | 'lines'> & {
    supplier: Supplier | null;
    company: DataRow | null;
  };
  inventoryEnabled?: boolean;
  request?: boolean;
}) {
  const { t } = useLanguage();
  const sourceLines = draft?.lines ?? copyFrom?.lines;
  const [supplier, setSupplier] = useState<Supplier | null>(copyFrom?.supplier ?? null),
    [company, setCompany] = useState<DataRow | null>(copyFrom?.company ?? null),
    [currency, setCurrency] = useState(draft?.currency ?? copyFrom?.currency ?? ''),
    [lines, setLines] = useState<DocumentLine[]>(
      sourceLines?.length ? sourceLines.map((line) => ({ ...line })) : [blank()],
    ),
    [errors, setErrors] = useState<Record<string, string>>({}),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false),
    [supplierBusy, setSupplierBusy] = useState(false),
    [uncertain, setUncertain] = useState(false),
    [retryBlocked, setRetryBlocked] = useState(false);
  const submitting = useRef(false),
    editedCurrency = useRef(!!copyFrom),
    creationKey = useRef<string | null>(null),
    form = useRef<HTMLFormElement>(null);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (submitting.current || supplierBusy || (uncertain && !!draft) || retryBlocked) return;
    const next: Record<string, string> = {};
    if (!draft && !supplier) next.supplier = 'Choose a supplier.';
    if (!draft && !request && !company) next.company = 'Choose a company.';
    if (!/^[A-Z]{3}$/.test(currency))
      next.currency = 'Enter a three-letter currency code, such as USD or AZN.';
    lines.forEach((line, i) =>
      Object.entries(lineErrors(line)).forEach(([field, text]) => {
        if (request && field === 'unit_price' && !line.unit_price.trim()) return;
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
    try {
      if (!draft) creationKey.current ??= crypto.randomUUID();
      const items = lines.map((line) =>
        Object.fromEntries(Object.entries(line).map(([key, value]) => [key, value.trim()])),
      );
      const saved = request
        ? await api<{ id: string }>(
            '/purchase/rfqs',
            {
              vendor_party_id: supplier!.party_id,
              currency,
              lines: lines.map((line) => ({
                product_code: line.product_code.trim(),
                unit_of_measure: line.unit_of_measure.trim(),
                quantity: line.quantity.trim(),
                unit_price: line.unit_price.trim() || null,
              })),
            },
            creationKey.current ?? undefined,
          )
        : draft
          ? await api<PurchaseOrder>(
              `/purchase/orders/${draft.id}`,
              {
                expected_version: draft.draft_version,
                lines: items,
              },
              undefined,
              'PATCH',
            )
          : await api<PurchaseOrder>(
              '/purchase/orders',
              {
                vendor_party_id: supplier!.party_id,
                company_id: company!.id,
                currency,
                lines: items,
              },
              creationKey.current ?? undefined,
            );
      onSaved(saved.id);
    } catch (e) {
      const unknown = !(e instanceof ApiError) || e.status >= 500;
      const conflict = e instanceof ApiError && e.status === 409;
      setUncertain(unknown || uncertain || (!!draft && conflict));
      setRetryBlocked(!draft && uncertain && conflict);
      setError(
        unknown
          ? draft
            ? 'The response was lost. Reload the saved order to check whether your changes were applied.'
            : request
              ? 'We could not confirm whether this request was saved. Retry this save to recover the same request.'
              : 'We could not confirm whether this order was saved. Retry this save to recover the same order.'
          : e.message,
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
    /* Incomplete input has no total. */
  }
  return (
    <Panel
      title={
        request
          ? copyFrom
            ? 'Duplicate request for quotation'
            : 'Request details'
          : draft
            ? 'Edit purchase order items'
            : copyFrom
              ? 'Duplicate purchase order'
              : 'Purchase order details'
      }
    >
      {copyFrom && (
        <p className="muted">
          {request
            ? t('Review the copied details, then save a new request.')
            : t('Review the copied details, then save a new draft order.')}
          {!copyFrom.supplier && ' ' + t('Choose an active supplier for this copy.')}
          {!request && !copyFrom.company && ' ' + t('Choose a company for this copy.')}
        </p>
      )}
      <form noValidate onSubmit={submit} ref={form}>
        <fieldset disabled={busy || uncertain}>
          {draft ? (
            <p>
              {t('Currency:') + ' '}
              <strong>{currency}</strong>
            </p>
          ) : (
            <div className="purchase-fields">
              <div>
                <SupplierPicker
                  value={supplier}
                  canCreate={permissions.includes('corebase.purchase.vendor.manage')}
                  onBusy={setSupplierBusy}
                  invalid={!!errors.supplier}
                  onChange={(value) => {
                    setSupplier(value);
                    setErrors((previous) => ({ ...previous, supplier: '' }));
                  }}
                />
                {errors.supplier && (
                  <p role="alert" className="purchase-error" id="purchase-supplier-error">
                    {t(errors.supplier)}
                  </p>
                )}
              </div>
              <div>
                {!request && (
                  <CompanyPicker
                    value={company}
                    autoSelectSingle={!copyFrom}
                    canSetUp={permissions.includes('corebase.tenancy.manage')}
                    invalid={!!errors.company}
                    onChange={(value) => {
                      setCompany(value);
                      setErrors((previous) => ({ ...previous, company: '' }));
                      if (
                        value &&
                        !editedCurrency.current &&
                        /^[A-Z]{3}$/.test(String(value.currency ?? ''))
                      )
                        setCurrency(String(value.currency));
                    }}
                  />
                )}
                {errors.company && (
                  <p role="alert" className="purchase-error" id="purchase-company-error">
                    {t(errors.company)}
                  </p>
                )}
                <label>
                  <Localized text={'Currency'} />
                  <input
                    aria-label={t('Currency')}
                    value={currency}
                    maxLength={3}
                    placeholder={t('e.g. AZN')}
                    aria-invalid={!!errors.currency}
                    aria-describedby={errors.currency ? 'purchase-currency-error' : undefined}
                    onChange={(event) => {
                      editedCurrency.current = true;
                      setCurrency(uppercaseCurrencyInput(event.target.value));
                      setErrors((previous) => ({ ...previous, currency: '' }));
                    }}
                  />
                </label>
                {errors.currency && (
                  <p role="alert" className="purchase-error" id="purchase-currency-error">
                    {t(errors.currency)}
                  </p>
                )}
              </div>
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
          <div className="purchase-lines">
            {lines.map((line, index) => {
              let subtotal = '—';
              try {
                subtotal = decimal(lineTotal(line));
              } catch {
                /* Incomplete line. */
              }
              return (
                <section
                  className="purchase-line"
                  aria-label={t('Item {0}', index + 1)}
                  key={index}
                >
                  <div className="purchase-line-fields">
                    {(Object.keys(fields) as (keyof DocumentLine)[]).map((field) => {
                      const key = `${index}.${field}`;
                      const label =
                        request && field === 'unit_price'
                          ? 'Target price (optional)'
                          : fields[field];
                      return (
                        <label key={field}>
                          {t(label)}
                          <input
                            aria-label={t(label)}
                            value={line[field]}
                            aria-invalid={!!errors[key]}
                            aria-describedby={
                              errors[key] ? `purchase-${index}-${field}` : undefined
                            }
                            inputMode={
                              field === 'quantity' || field === 'unit_price' ? 'decimal' : undefined
                            }
                            maxLength={
                              field === 'product_code' ? 100 : field === 'unit_of_measure' ? 50 : 60
                            }
                            onChange={(event) => {
                              setLines((previous) =>
                                previous.map((row, i) =>
                                  i === index ? { ...row, [field]: event.target.value } : row,
                                ),
                              );
                              setErrors((previous) => ({ ...previous, [key]: '' }));
                            }}
                          />
                          {errors[key] && (
                            <span className="purchase-error" id={`purchase-${index}-${field}`}>
                              {t(errors[key])}
                            </span>
                          )}
                        </label>
                      );
                    })}
                  </div>
                  <div className="purchase-actions">
                    <span>
                      {request ? t('Target total') : t('Line total')}: {subtotal} {currency}
                    </span>
                    <button
                      type="button"
                      className="text-button"
                      disabled={lines.length === 1}
                      aria-label={t('Remove item {0}', index + 1)}
                      onClick={() => {
                        setLines((previous) => previous.filter((_, i) => i !== index));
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
            onClick={() => setLines((previous) => [...previous, blank()])}
          >
            <Localized text={'Add line'} />
          </button>
          <p className="purchase-total" aria-live="polite">
            {request ? t('Target total') : t('Total')}: <strong>{amount}</strong>
          </p>
        </fieldset>
        {error && (
          <p role="alert" className="form-error">
            {t(error)}
          </p>
        )}
        <div className="purchase-actions">
          <button
            type="button"
            className="secondary"
            disabled={busy || supplierBusy}
            onClick={() => onCancel(uncertain)}
          >
            {uncertain
              ? request
                ? t('Check requests')
                : draft
                  ? t('Reload saved order')
                  : t('Check orders')
              : t('Cancel')}
          </button>
          <button
            type="submit"
            className="primary"
            disabled={busy || supplierBusy || (uncertain && !!draft) || retryBlocked}
          >
            {busy
              ? t('Saving…')
              : uncertain && !draft
                ? t('Retry save')
                : request
                  ? t('Save request')
                  : draft
                    ? t('Save changes')
                    : t('Save draft order')}
          </button>
        </div>
      </form>
    </Panel>
  );
}
