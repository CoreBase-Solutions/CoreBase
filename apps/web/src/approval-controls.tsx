import { useLanguage } from './language';
import './document-actions.css';
import { useEffect, useRef, useState } from 'react';
import { api, ApiError } from './api';

type Approval = {
  required: boolean;
  request_id: string | null;
  status: string | null;
  can_decide: boolean;
  draft_version?: number;
};

export function ApprovalControls({
  path,
  canRequest,
  onReload,
  onBusy,
  onBlocked,
  expectedVersion,
}: {
  path: string;
  canRequest: boolean;
  onReload: () => void;
  onBusy: (busy: boolean) => void;
  onBlocked: () => void;
  expectedVersion?: number;
}) {
  const { t } = useLanguage();
  const [approval, setApproval] = useState<Approval | null>(null),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false),
    [blocked, setBlocked] = useState(false);
  const submitting = useRef(false);
  useEffect(() => {
    let active = true;
    api<Approval>(path)
      .then((value) => {
        if (active) setApproval(value);
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not load approval.');
      });
    return () => {
      active = false;
    };
  }, [path]);
  const stale =
    approval && expectedVersion !== undefined && approval.draft_version !== expectedVersion;
  async function act(approve?: boolean) {
    if (submitting.current || blocked || stale) return;
    submitting.current = true;
    setBusy(true);
    onBusy(true);
    setError('');
    try {
      await api(
        approve === undefined ? path : `/approvals/${approval!.request_id}/decision`,
        approve === undefined ? { expected_version: expectedVersion } : { approve },
      );
      onReload();
    } catch (e) {
      setBlocked(true);
      onBlocked();
      setError(
        !(e instanceof ApiError) || e.status >= 500
          ? 'We could not confirm whether the approval action was saved. Reload the order to check its status.'
          : e.message,
      );
    } finally {
      submitting.current = false;
      setBusy(false);
      onBusy(false);
    }
  }
  return (
    <section aria-label={t('Order approval')}>
      {error && (
        <p role="alert" className="form-error">
          {t(error)}
        </p>
      )}
      {!approval && !error && <p role="status">{t('Loading approval…')}</p>}
      {stale && <p role="alert">{t('This draft changed. Reload it before reviewing approval.')}</p>}
      {!stale && approval?.required && approval.status !== 'approved' && (
        <>
          {approval.status === 'pending' ? (
            <p>
              {approval.can_decide
                ? t('Review this order, then approve or reject the request.')
                : t('Approval requested. Another authorized teammate must decide it.')}
            </p>
          ) : (
            <p>
              {approval.status === 'rejected'
                ? t('The last approval request was rejected.') + ' '
                : approval.status === 'cancelled'
                  ? t('The last approval request was cancelled.') + ' '
                  : ''}
              {canRequest
                ? t('Request approval for this order.')
                : t('Ask a teammate with approval-request permission to request approval.')}
            </p>
          )}
          <div className="document-actions">
            {approval.status === 'pending' && approval.can_decide ? (
              <>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy || blocked}
                  onClick={() => void act(false)}
                >
                  {t('Reject request')}
                </button>
                <button
                  type="button"
                  className="primary"
                  disabled={busy || blocked}
                  onClick={() => void act(true)}
                >
                  {t('Approve request')}
                </button>
              </>
            ) : (
              approval.status !== 'pending' &&
              canRequest && (
                <button
                  type="button"
                  className="secondary"
                  disabled={busy || blocked}
                  onClick={() => void act()}
                >
                  {busy ? t('Requesting…') : t('Request approval')}
                </button>
              )
            )}
          </div>
        </>
      )}
    </section>
  );
}
