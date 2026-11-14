import { Localized, useLanguage } from '../../language';
import { useRef, useState } from 'react';
import { api, ApiError } from '../../api';
import { scaled } from '../../money';
import { CatalogPicker } from '../../inventory-picker';
import { label, message, movementName } from './types';
import type { CatalogItem, MovementKind } from './types';

export function MovementForm({
  kind,
  onSaved,
  onCancel,
}: {
  kind: MovementKind;
  onSaved: (id: string) => void;
  onCancel: () => void;
}) {
  const { t } = useLanguage();
  const [warehouse, setWarehouse] = useState<CatalogItem | null>(null);
  const [destination, setDestination] = useState<CatalogItem | null>(null);
  const [note, setNote] = useState('');
  const [lines, setLines] = useState<{ product: CatalogItem | null; quantity: string }[]>([
    { product: null, quantity: '1' },
  ]);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const [uncertain, setUncertain] = useState(false),
    [review, setReview] = useState(false);
  const key = useRef(crypto.randomUUID()),
    submitting = useRef(false);
  const body = useRef<unknown>(null);
  const noun = movementName[kind];
  const transfer = kind === 'transfers';
  async function submit() {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      const result = await api<{ id: string }>(`/inventory/${kind}`, body.current, key.current);
      onSaved(result.id);
    } catch (error) {
      setError(message(error));
      // Only an explicit rejection proves that the transaction did not commit.
      if (!(error instanceof ApiError) || error.status >= 500) setUncertain(true);
      else if (!uncertain) {
        setReview(false);
        body.current = null;
      }
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        setError('');
        try {
          if (!warehouse) throw new Error('Choose a warehouse.');
          if (transfer && (!destination || destination.id === warehouse.id))
            throw new Error('Choose two different warehouses.');
          if (lines.some((line) => !line.product))
            throw new Error('Choose a product on every line.');
          if (new Set(lines.map((line) => line.product?.id)).size !== lines.length)
            throw new Error('Use each product once.');
          lines.forEach((line) => scaled(line.quantity));
          body.current = {
            ...(transfer
              ? {
                  source_warehouse_id: warehouse.id,
                  destination_warehouse_id: destination!.id,
                  note: note.trim() || null,
                }
              : { warehouse_id: warehouse.id }),
            lines: lines.map((line) => ({
              product_id: line.product!.id,
              quantity: line.quantity.trim(),
            })),
          };
          setReview(true);
        } catch (error) {
          setError(message(error));
        }
      }}
    >
      <p>
        {transfer
          ? t('A transfer moves stock immediately between warehouses in the same company.')
          : kind === 'receipts'
            ? t('Receiving adds stock immediately.')
            : t('Shipping removes stock immediately. Stock cannot go below zero.')}{' '}
        {t('The source warehouse determines the company and document number.')}
      </p>
      <fieldset disabled={busy || review || uncertain}>
        <CatalogPicker
          kind="warehouses"
          value={warehouse}
          fieldLabel={transfer ? 'Source warehouse' : undefined}
          onChange={(value) => {
            setWarehouse(value);
            if (transfer) setDestination(null);
          }}
        />
        {transfer && warehouse && (
          <CatalogPicker
            key={warehouse.id}
            kind="warehouses"
            fieldLabel="Destination warehouse"
            companyId={warehouse.company_id}
            excludeId={warehouse.id}
            value={destination}
            onChange={setDestination}
          />
        )}
        {transfer && (
          <label>
            {t('Transfer note')}
            <input maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} />
          </label>
        )}
        {lines.map((line, index) => (
          <section className="inventory-line" key={index} aria-label={t('Line {0}', index + 1)}>
            <h3>
              {t('Item') + ' '}
              {index + 1}
            </h3>
            <CatalogPicker
              kind="products"
              value={line.product}
              onChange={(product) =>
                setLines((rows) => rows.map((row, i) => (i === index ? { ...row, product } : row)))
              }
            />
            {line.product && (
              <p>
                {t('Unit:') + ' '}
                {line.product.unit_of_measure}
              </p>
            )}
            <label>
              <Localized text={'Quantity'} />
              <input
                inputMode="decimal"
                value={line.quantity}
                maxLength={22}
                onChange={(e) =>
                  setLines((rows) =>
                    rows.map((row, i) =>
                      i === index ? { ...row, quantity: e.target.value } : row,
                    ),
                  )
                }
              />
            </label>
            {lines.length > 1 && (
              <button
                type="button"
                onClick={() => setLines((rows) => rows.filter((_, i) => i !== index))}
              >
                {t('Remove item') + ' '}
                {index + 1}
              </button>
            )}
          </section>
        ))}
        <button
          type="button"
          disabled={lines.length >= 200}
          onClick={() => setLines((rows) => [...rows, { product: null, quantity: '1' }])}
        >
          {t('Add item')}
        </button>
        <button type="submit" className="primary">
          {t('Review') + ' '}
          {noun}
        </button>
      </fieldset>
      {error && <p role="alert">{t(error)}</p>}
      {uncertain ? (
        <div role="status">
          <p>
            {t('The result is unknown. Keep this form open and retry the same') + ' '}
            {noun}
            {t('; stock will only change once.')}
          </p>
          <button type="button" className="primary" disabled={busy} onClick={submit}>
            {busy ? t('Checking…') : t('Retry same {0}', t(noun))}
          </button>
        </div>
      ) : (
        review && (
          <section aria-label={t('Review movement')}>
            <h3>
              {t('Confirm') + ' '}
              {noun}
            </h3>
            <p>
              {transfer ? t('From') : t('Warehouse')}: {warehouse && label(warehouse)}
            </p>
            {transfer && destination && (
              <p>
                {t('To:') + ' '}
                {label(destination)}
              </p>
            )}
            {transfer && note.trim() && (
              <p>
                {t('Note:') + ' '}
                {note.trim()}
              </p>
            )}
            <ul>
              {lines.map((line) => (
                <li key={line.product!.id}>
                  {label(line.product!)}: {line.quantity} {line.product!.unit_of_measure}
                </li>
              ))}
            </ul>
            <p>{t('This changes stock immediately.')}</p>
            <button type="button" className="primary" disabled={busy} onClick={submit}>
              {busy ? t('Saving…') : t('Confirm {0}', t(noun))}
            </button>
            <button type="button" disabled={busy} onClick={() => setReview(false)}>
              {t('Edit movement')}
            </button>
          </section>
        )
      )}
      {!uncertain && (
        <button type="button" disabled={busy} onClick={onCancel}>
          <Localized text={'Cancel'} />
        </button>
      )}
    </form>
  );
}
