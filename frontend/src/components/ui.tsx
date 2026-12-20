import { IconX } from '@tabler/icons-react';
import { useEffect, useRef } from 'react';
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
} from 'react';
import { createPortal } from 'react-dom';
import { extractErrorMessage } from '../api/client';

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';
type ButtonSize = 'sm' | 'md';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

const variantClasses: Record<ButtonVariant, string> = {
  primary: 'bg-primary text-white border-primary hover:bg-primary-hover shadow-2xs',
  secondary: 'bg-surface text-ink border-border hover:bg-surface-subtle shadow-2xs',
  ghost: 'bg-transparent text-ink-muted border-transparent hover:bg-surface-subtle hover:text-ink',
  danger: 'bg-danger text-white border-danger hover:opacity-90 shadow-2xs',
};

const sizeClasses: Record<ButtonSize, string> = {
  sm: 'h-8 px-2.5 text-xs',
  md: 'h-9 px-3.5 text-sm',
};

export function Button({
  variant = 'secondary',
  size = 'md',
  className = '',
  type = 'button',
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center gap-1.5 rounded-md border font-medium transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${variantClasses[variant]} ${sizeClasses[size]} ${className}`}
      {...props}
    />
  );
}

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <div className={`bg-surface border border-border rounded-lg shadow-2xs ${className}`}>
      {children}
    </div>
  );
}

export function CardHeader({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-border">
      <div>
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        {subtitle && <p className="text-xs text-ink-muted mt-0.5">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function PageHeader({
  pretitle,
  title,
  actions,
  className = '',
}: {
  pretitle?: string;
  title: string;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <div className={`flex flex-wrap items-end justify-between gap-4 mb-5 ${className}`}>
      <div>
        {pretitle && (
          <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
            {pretitle}
          </div>
        )}
        <h1 className="text-xl font-semibold text-ink tracking-tight mt-0.5">{title}</h1>
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

type BadgeTone = 'neutral' | 'primary' | 'success' | 'warning' | 'danger';

const badgeClasses: Record<BadgeTone, string> = {
  neutral: 'bg-surface-subtle text-ink-muted border-border',
  primary: 'bg-primary-soft text-primary border-primary/20',
  success: 'bg-success-soft text-success border-success/20',
  warning: 'bg-warning-soft text-warning border-warning/20',
  danger: 'bg-danger-soft text-danger border-danger/20',
};

export function Badge({
  children,
  tone = 'neutral',
}: {
  children: ReactNode;
  tone?: BadgeTone;
}) {
  return (
    <span
      className={`inline-flex items-center rounded px-2 py-0.5 text-xs font-medium border ${badgeClasses[tone]}`}
    >
      {children}
    </span>
  );
}

export function Field({
  label,
  required,
  children,
}: {
  label: string;
  required?: boolean;
  children: ReactNode;
}) {
  return (
    <label className="block space-y-1.5">
      <span className="block text-xs font-medium text-ink">
        {label}
        {required && <span className="text-danger ml-0.5">*</span>}
      </span>
      {children}
    </label>
  );
}

export function Input({ className = '', ...props }: InputHTMLAttributes<HTMLInputElement>) {
  const widthCls = /\bw-/.test(className) ? '' : 'w-full';
  const heightCls = /\bh-/.test(className) ? '' : 'h-9';
  return (
    <input
      className={`${widthCls} ${heightCls} rounded-md border border-border-strong bg-surface px-3 text-sm text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/15 ${className}`}
      {...props}
    />
  );
}

export function Select({ className = '', ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  const widthCls = /\bw-/.test(className) ? '' : 'w-full';
  const heightCls = /\bh-/.test(className) ? '' : 'h-9';
  return (
    <select
      className={`${widthCls} ${heightCls} rounded-md border border-border-strong bg-surface px-2.5 text-sm text-ink focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/15 ${className}`}
      {...props}
    />
  );
}

export function Alert({
  children,
  tone = 'danger',
}: {
  children: ReactNode;
  tone?: 'danger' | 'warning' | 'success';
}) {
  const styles =
    tone === 'danger'
      ? 'bg-danger-soft border-danger/30 text-danger'
      : tone === 'warning'
        ? 'bg-warning-soft border-warning/30 text-warning'
        : 'bg-success-soft border-success/30 text-success';
  return (
    <div role="alert" className={`rounded-md border px-3.5 py-2.5 text-sm ${styles}`}>
      {children}
    </div>
  );
}

export function QueryError({
  error,
  onRetry,
  retryLabel = 'Retry',
}: {
  error: unknown;
  onRetry?: () => void;
  retryLabel?: string;
}) {
  return (
    <div className="p-4">
      <Alert>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span>{extractErrorMessage(error, 'Failed to load data.')}</span>
          {onRetry && (
            <Button size="sm" variant="secondary" onClick={onRetry}>
              {retryLabel}
            </Button>
          )}
        </div>
      </Alert>
    </div>
  );
}

let activeModalCount = 0;
let savedBodyOverflow: string | null = null;
const modalEscapeStack: symbol[] = [];

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

function getFocusableElements(container: HTMLElement): HTMLElement[] {
  return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter((el) => {
    if (el.hidden || el.getAttribute('aria-hidden') === 'true') return false;
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden') return false;
    return true;
  });
}

export function Modal({
  title,
  open,
  onClose,
  size = 'md',
  children,
}: {
  title: string;
  open: boolean;
  onClose: () => void;
  size?: 'md' | 'lg' | 'xl';
  children: ReactNode;
}) {
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open || typeof document === 'undefined') return;

    const modalToken = Symbol('modal');
    modalEscapeStack.push(modalToken);
    activeModalCount += 1;
    if (activeModalCount === 1) {
      savedBodyOverflow = document.body.style.overflow;
      document.body.style.overflow = 'hidden';
      document.body.classList.add('cb-modal-open');
    }

    const previouslyFocused =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;

    const dialogEl = dialogRef.current;
    if (dialogEl && !dialogEl.contains(document.activeElement)) {
      const focusables = getFocusableElements(dialogEl);
      if (focusables.length > 0) {
        focusables[0].focus();
      } else {
        dialogEl.focus();
      }
    }

    const onKeyDown = (e: KeyboardEvent) => {
      if (modalEscapeStack[modalEscapeStack.length - 1] !== modalToken) return;

      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        onCloseRef.current();
        return;
      }

      if (e.key === 'Tab') {
        const container = dialogRef.current;
        if (!container) return;
        const focusables = getFocusableElements(container);
        if (focusables.length === 0) {
          e.preventDefault();
          container.focus();
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        const active = document.activeElement;
        if (e.shiftKey) {
          if (active === first || !container.contains(active)) {
            e.preventDefault();
            last.focus();
          }
        } else if (active === last || !container.contains(active)) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener('keydown', onKeyDown);

    return () => {
      window.removeEventListener('keydown', onKeyDown);
      const wasTopmost = modalEscapeStack[modalEscapeStack.length - 1] === modalToken;
      const stackIdx = modalEscapeStack.lastIndexOf(modalToken);
      if (stackIdx !== -1) {
        modalEscapeStack.splice(stackIdx, 1);
      }
      activeModalCount = Math.max(0, activeModalCount - 1);
      if (activeModalCount === 0) {
        document.body.style.overflow = savedBodyOverflow ?? '';
        savedBodyOverflow = null;
        document.body.classList.remove('cb-modal-open');
      }
      if (wasTopmost && previouslyFocused && previouslyFocused.isConnected) {
        previouslyFocused.focus();
      }
    };
  }, [open]);

  if (!open) return null;
  const maxW = size === 'xl' ? 'max-w-4xl' : size === 'lg' ? 'max-w-3xl' : 'max-w-lg';
  const modalTree = (
    <div
      className="cb-modal-backdrop fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-[1px] p-4"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        className={`cb-modal-dialog w-full ${maxW} max-h-[90vh] flex flex-col rounded-lg bg-surface border border-border shadow-xl focus:outline-none`}
      >
        <div className="cb-modal-header flex items-center justify-between px-5 py-3.5 border-b border-border shrink-0">
          <h2 className="text-base font-semibold text-ink">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="no-print p-1 rounded text-ink-muted hover:text-ink hover:bg-surface-subtle cursor-pointer"
          >
            <IconX size={18} />
          </button>
        </div>
        <div className="cb-modal-body p-5 overflow-y-auto">{children}</div>
      </div>
    </div>
  );

  if (typeof document !== 'undefined' && document.body) {
    return createPortal(modalTree, document.body);
  }
  return modalTree;
}

export function EmptyState({ title, description }: { title: string; description?: string }) {
  return (
    <div className="py-12 px-4 text-center">
      <p className="text-sm font-medium text-ink">{title}</p>
      {description && <p className="text-xs text-ink-muted mt-1">{description}</p>}
    </div>
  );
}

export function Pagination({
  total,
  limit,
  offset,
  onChange,
  prevLabel,
  nextLabel,
}: {
  total: number;
  limit: number;
  offset: number;
  onChange: (nextOffset: number) => void;
  prevLabel: string;
  nextLabel: string;
}) {
  if (total <= limit) return null;
  const start = offset + 1;
  const end = Math.min(offset + limit, total);
  return (
    <div className="flex items-center justify-between px-5 py-3 border-t border-border text-xs text-ink-muted">
      <span className="tabular-nums">
        {start}–{end} / {total}
      </span>
      <div className="flex items-center gap-2">
        <Button size="sm" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
          {prevLabel}
        </Button>
        <Button
          size="sm"
          disabled={offset + limit >= total}
          onClick={() => onChange(offset + limit)}
        >
          {nextLabel}
        </Button>
      </div>
    </div>
  );
}
