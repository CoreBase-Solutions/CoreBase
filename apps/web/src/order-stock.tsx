import { useLanguage } from './language';
import { useEffect, useRef, useState } from 'react';
import { api, ApiError } from './api';
import { CatalogPicker } from './inventory-picker';
import type { CatalogItem } from './inventory-picker';

type Movement = { id: string; number: string; status: string };
const movementCopy = {
  receipt: {
    module: 'purchase',
    section: 'Receipts',
    action: 'Add to stock',
    progress: 'Adding to stock…',
    confirmation: 'Confirm stock receipt',
    done: 'Added to stock',
    review:
      'Choose where all items arrived. Only add this delivery if it has not already been recorded in Inventory.',
  },
  shipment: {
    module: 'sales',
    section: 'Shipments',
    action: 'Ship from stock',
    progress: 'Shipping from stock…',
    confirmation: 'Confirm stock shipment',
    done: 'Shipped from stock',
    review:
      'Choose the warehouse dispatching all items. If you already recorded this shipment in Inventory, leave it as it is.',
  },
};

export function OrderStock({
  kind,
  orderId,
  companyId,
  canPost,
}: {
  kind: keyof typeof movementCopy;
  orderId: string;
  companyId: string;
  canPost: boolean;
}) {
  const { t } = useLanguage();
  const copy = movementCopy[kind];
  const path = `/${copy.module}/orders/${orderId}/stock-${kind}`;
  const [movement, setMovement] = useState<Movement | null>(null);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [loadError, setLoadError] = useState('');
  const [error, setError] = useState('');
  const [unknown, setUnknown] = useState(false);
  const [review, setReview] = useState(false);
  const [warehouse, setWarehouse] = useState<CatalogItem | null>(null);
  const [saving, setSaving] = useState(false);
  const submitting = useRef(false);

  useEffect(() => {
    let active = true;
    api<Movement | null>(path)
      .then((data) => {
        if (active) setMovement(data);
      })
      .catch((error) => {
        if (active)
          setLoadError(
            error instanceof Error ? error.message : `Could not load the Inventory ${kind}.`,
          );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [path, kind, attempt]);

  function reload() {
    setLoading(true);
    setLoadError('');
    setError('');
    setUnknown(false);
    setAttempt((value) => value + 1);
  }

  async function post() {
    if (!canPost || !warehouse || submitting.current) return;
    submitting.current = true;
    setSaving(true);
    setError('');
    try {
      setMovement(await api<Movement>(path, { warehouse_id: warehouse.id }));
    } catch (error) {
      const uncertain = !(error instanceof ApiError) || error.status >= 500;
      setUnknown(uncertain);
      setError(
        uncertain
          ? `The response was lost. Check whether the Inventory ${kind} was saved.`
          : error.message,
      );
    } finally {
      submitting.current = false;
      setSaving(false);
    }
  }

  if (loading)
    return (
      <p role="status">
        {t('Checking for an Inventory') + ' '}
        {t(kind)}…
      </p>
    );
  if (loadError)
    return (
      <p role="alert">
        {t(loadError)}{' '}
        <button type="button" onClick={reload}>
          {t('Check stock') + ' '}
          {t(kind)}
        </button>
      </p>
    );
  if (movement)
    return (
      <p role="status">
        {t(movement.status === 'cancelled' ? t('Inventory {0} reversed', t(kind)) : copy.done)}{' '}
        <a href={`/app/inventory/${copy.section}/${movement.id}`}>{movement.number}</a>
      </p>
    );
  if (!canPost) return null;
  return review ? (
    <div>
      <p>{t(copy.review)}</p>
      <fieldset disabled={saving || unknown}>
        <CatalogPicker
          kind="warehouses"
          companyId={companyId}
          value={warehouse}
          onChange={setWarehouse}
        />
      </fieldset>
      {error && <p role="alert">{t(error)}</p>}
      <div className="document-actions">
        <button
          type="button"
          className="primary"
          disabled={!warehouse || saving || unknown}
          onClick={() => void post()}
        >
          {t(saving ? copy.progress : copy.confirmation)}
        </button>
        {error && (
          <button type="button" className="secondary" disabled={saving} onClick={reload}>
            {t('Check stock') + ' '}
            {t(kind)}
          </button>
        )}
        {!unknown && (
          <button
            type="button"
            className="secondary"
            disabled={saving}
            onClick={() => {
              setReview(false);
              setError('');
            }}
          >
            {t('Not now')}
          </button>
        )}
      </div>
    </div>
  ) : (
    <button type="button" className="primary" onClick={() => setReview(true)}>
      {t(copy.action)}
    </button>
  );
}
