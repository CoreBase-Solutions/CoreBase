import { Localized, useLanguage } from '../../language';
import { useRef, useState } from 'react';
import { api, ApiError } from '../../api';

export function RecordReceipt({ orderId, onReload }: { orderId: string; onReload: () => void }) {
  const { t } = useLanguage();
  const [mode, setMode] = useState<'closed' | 'review' | 'unknown' | 'reload'>('closed');
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const submitting = useRef(false);

  async function record() {
    if (submitting.current) return;
    submitting.current = true;
    setSaving(true);
    setError('');
    try {
      await api(`/purchase/orders/${orderId}/receive`, { note: note.trim() || null });
      onReload();
    } catch (error) {
      if (!(error instanceof ApiError) || error.status >= 500) {
        setMode('unknown');
        setError('The response was lost. Retry the same receipt or reload the order.');
      } else {
        if (error.status === 409) setMode('reload');
        setError(error.message);
      }
    } finally {
      submitting.current = false;
      setSaving(false);
    }
  }

  return (
    <section className="document-no-print">
      {mode === 'closed' ? (
        <button type="button" className="primary" onClick={() => setMode('review')}>
          <Localized text={'Record receipt'} />
        </button>
      ) : (
        <>
          {mode === 'review' && (
            <>
              <p>{t('Confirm that all items on this purchase order arrived.')}</p>
              <label>
                {t('Receipt note (optional)')}
                <input
                  value={note}
                  maxLength={500}
                  disabled={saving}
                  onChange={(event) => setNote(event.target.value)}
                />
              </label>
            </>
          )}
          {error && <p role="alert">{t(error)}</p>}
          <div className="document-actions">
            {mode !== 'reload' && (
              <button type="button" className="primary" disabled={saving} onClick={record}>
                {saving
                  ? t('Saving…')
                  : mode === 'unknown'
                    ? t('Retry same receipt')
                    : t('Confirm receipt')}
              </button>
            )}
            {mode === 'review' ? (
              <button
                type="button"
                className="secondary"
                disabled={saving}
                onClick={() => {
                  setMode('closed');
                  setError('');
                }}
              >
                {t('Not yet')}
              </button>
            ) : (
              <button type="button" className="secondary" disabled={saving} onClick={onReload}>
                {t('Reload order')}
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
