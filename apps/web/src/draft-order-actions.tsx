import { useLanguage } from './language';
import './document-actions.css';
import { useEffect, useRef, useState } from 'react';
import { api, ApiError } from './api';
import { ApprovalControls } from './approval-controls';

type Readiness = {
  has_items: boolean;
  approval_required: boolean;
  approval_available: boolean;
  numbering_available: boolean;
  vendor_available?: boolean;
  draft_version?: number;
  edit_available?: boolean;
};

export function DraftOrderActions({
  endpoint,
  numberingLabel,
  cancellationNote,
  permissions,
  onReload,
  expectedVersion,
  onEdit,
}: {
  endpoint: string;
  numberingLabel: string;
  cancellationNote: string;
  permissions: string[];
  onReload: () => void;
  expectedVersion?: number;
  onEdit?: () => void;
}) {
  const { t } = useLanguage();
  const [state, setState] = useState<Readiness | null>(null),
    [error, setError] = useState('');
  const [loading, setLoading] = useState(true),
    [busy, setBusy] = useState(false),
    [blocked, setBlocked] = useState(false),
    [cancelling, setCancelling] = useState(false),
    [approvalBusy, setApprovalBusy] = useState(false);
  const submitting = useRef(false);
  useEffect(() => {
    let active = true;
    api<Readiness>(`${endpoint}/confirmation`)
      .then((data) => {
        if (active) setState(data);
      })
      .catch((e) => {
        if (active)
          setError(e instanceof Error ? e.message : 'Could not check confirmation requirements.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [endpoint]);
  const stale = state && expectedVersion !== undefined && state.draft_version !== expectedVersion;
  const ready =
    !stale &&
    state?.has_items &&
    state.numbering_available &&
    state.vendor_available !== false &&
    (!state.approval_required || state.approval_available);
  async function confirm() {
    if (!ready || blocked || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      await api(`${endpoint}/confirm`, { expected_version: expectedVersion });
      onReload();
    } catch (e) {
      setBlocked(true);
      setError(
        !(e instanceof ApiError) || e.status >= 500
          ? 'We could not confirm whether the order was confirmed. Reload the order to check its status.'
          : e.message,
      );
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  async function cancel() {
    if (blocked || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      await api(`${endpoint}/cancel`, {});
      onReload();
    } catch (e) {
      setBlocked(true);
      setError(
        !(e instanceof ApiError) || e.status >= 500
          ? 'We could not confirm whether the order was cancelled. Reload the order to check its status.'
          : e.message,
      );
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  return (
    <section aria-label={t('Draft order actions')}>
      {loading ? (
        <p role="status">{t('Checking confirmation requirements…')}</p>
      ) : (
        state && (
          <>
            {state.vendor_available === false && (
              <p>
                {t(
                  'The supplier is inactive or unavailable. Cancel this draft and create a new order with an active supplier.',
                )}
              </p>
            )}
            {!state.has_items && <p>{t('This order has no items and cannot be confirmed.')}</p>}
            {!state.numbering_available && state.vendor_available !== false && (
              <p>
                {t(numberingLabel)}
                {' ' +
                  t('numbering is disabled for this company. Ask your administrator to enable it.')}
              </p>
            )}
            {state.approval_required && !state.approval_available && (
              <p>
                {t(
                  'This order requires approval before confirmation. Ask an authorized teammate to approve it, then reload the order.',
                )}
              </p>
            )}
            {ready && (
              <p>
                {state.approval_required ? t('Approval is recorded.') + ' ' : ''}
                {t('Confirm this order and assign its order number.')}
              </p>
            )}
          </>
        )
      )}
      {error && (
        <p className="form-error" role="alert">
          {t(error)}
        </p>
      )}
      {stale && (
        <p role="alert">{t('This draft changed. Reload the order and review its items.')}</p>
      )}
      {!stale &&
        state?.approval_required &&
        !state.approval_available &&
        state.vendor_available !== false &&
        !cancelling &&
        permissions.includes('corebase.approvals.read') && (
          <ApprovalControls
            path={`${endpoint}/approval`}
            expectedVersion={expectedVersion}
            canRequest={permissions.includes('corebase.approvals.request')}
            onReload={onReload}
            onBusy={setApprovalBusy}
            onBlocked={() => setBlocked(true)}
          />
        )}
      <div className="document-actions">
        {onEdit && state?.edit_available === true && !stale && !cancelling && (
          <button
            type="button"
            className="secondary"
            disabled={busy || approvalBusy || blocked}
            onClick={onEdit}
          >
            {t('Edit items')}
          </button>
        )}
        <button
          type="button"
          className="secondary"
          disabled={busy || approvalBusy}
          onClick={onReload}
        >
          {t('Reload order')}
        </button>
        <button
          type="button"
          className="primary"
          disabled={loading || busy || approvalBusy || blocked || cancelling || !ready}
          onClick={() => void confirm()}
        >
          {busy && !cancelling ? t('Confirming…') : t('Confirm order')}
        </button>
        {!cancelling && (
          <button
            type="button"
            className="secondary"
            disabled={busy || approvalBusy || blocked}
            onClick={() => setCancelling(true)}
          >
            {t('Cancel draft')}
          </button>
        )}
      </div>
      {cancelling && (
        <div role="group" aria-label={t('Cancel draft order')}>
          <p>
            {t('Cancel this draft order? This cannot be undone.') + ' '}
            {cancellationNote}
          </p>
          <div className="document-actions">
            <button
              type="button"
              className="secondary"
              disabled={busy || blocked}
              onClick={() => setCancelling(false)}
            >
              {t('Keep draft')}
            </button>
            <button
              type="button"
              className="secondary"
              disabled={busy || blocked}
              onClick={() => void cancel()}
            >
              {busy ? t('Cancelling…') : t('Cancel order')}
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
