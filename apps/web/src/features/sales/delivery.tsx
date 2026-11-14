import { useLanguage } from '../../language';
import { useRef, useState } from 'react';
import { api, ApiError } from '../../api';

export function OrderDelivery({ id, onReload }: { id: string; onReload: () => void }) {
  const { t } = useLanguage();
  const [reviewing, setReviewing] = useState(false),
    [busy, setBusy] = useState(false),
    [blocked, setBlocked] = useState(false),
    [error, setError] = useState('');
  const submitting = useRef(false);
  async function deliver() {
    if (submitting.current || blocked) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      await api(`/sales/orders/${id}/deliver`, {});
      onReload();
    } catch (e) {
      setBlocked(true);
      setError(
        !(e instanceof ApiError) || e.status >= 500
          ? 'We could not confirm whether delivery was recorded. Reload the order to check its status.'
          : e.message,
      );
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  return (
    <section aria-label={t('Order delivery')}>
      <p>
        {reviewing
          ? t(
              'Have all items or services been delivered? This marks the whole order delivered and cannot be undone here.',
            )
          : t('Record delivery when all items or services are complete.')}
      </p>
      {error && (
        <p className="form-error" role="alert">
          {t(error)}
        </p>
      )}
      <div className="sales-actions">
        {reviewing && !blocked ? (
          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={() => setReviewing(false)}
          >
            {t('Not yet')}
          </button>
        ) : (
          <button type="button" className="secondary" disabled={busy} onClick={onReload}>
            {t('Reload order')}
          </button>
        )}
        <button
          type="button"
          className="primary"
          disabled={busy || blocked}
          onClick={() => (reviewing ? void deliver() : setReviewing(true))}
        >
          {busy
            ? t('Recording delivery…')
            : reviewing
              ? t('Confirm delivery')
              : t('Mark delivered')}
        </button>
      </div>
    </section>
  );
}
