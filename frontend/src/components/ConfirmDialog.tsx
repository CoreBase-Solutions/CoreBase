import type { ReactNode } from 'react';
import { useCallback, useState } from 'react';
import { useT } from '../i18n';
import { Button, Modal } from './ui';

export interface ConfirmDialogProps {
  open: boolean;
  title: string;
  message: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: 'danger' | 'primary';
  loading?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel,
  cancelLabel,
  variant = 'danger',
  loading = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const { t } = useT();

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!loading) onCancel();
      }}
      title={title}
      size="md"
    >
      <div className="space-y-4">
        <div className="text-sm text-ink-muted leading-relaxed">{message}</div>
        <div className="flex justify-end gap-2 pt-3 border-t border-border">
          <Button variant="secondary" disabled={loading} onClick={onCancel}>
            {cancelLabel ?? t('Cancel')}
          </Button>
          <Button variant={variant} disabled={loading} onClick={onConfirm}>
            {loading ? t('Processing…') : (confirmLabel ?? t('Confirm'))}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

export interface ConfirmState<T> {
  target: T | null;
  ask: (target: T) => void;
  close: () => void;
}

export function useConfirm<T = true>(): ConfirmState<T> {
  const [target, setTarget] = useState<T | null>(null);
  const ask = useCallback((next: T) => setTarget(next), []);
  const close = useCallback(() => setTarget(null), []);
  return { target, ask, close };
}
