import { IconAlertCircle, IconCheck, IconInfoCircle, IconX } from '@tabler/icons-react';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';

export type ToastTone = 'success' | 'error' | 'info';

export interface ToastItem {
  id: string;
  tone: ToastTone;
  message: string;
}

export interface ToastApi {
  success: (message: string) => string;
  error: (message: string) => string;
  info: (message: string) => string;
  dismiss: (id: string) => void;
}

const AUTO_DISMISS_MS = 4000;

let fallbackToastSeq = 0;
function nextToastId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  fallbackToastSeq += 1;
  return `toast-${fallbackToastSeq}`;
}

const noopToast: ToastApi = {
  success: () => '',
  error: () => '',
  info: () => '',
  dismiss: () => {},
};

const ToastContext = createContext<ToastApi>(noopToast);

const toneStyles: Record<ToastTone, { container: string; icon: ReactNode }> = {
  success: {
    container: 'bg-surface border-success/40 text-ink',
    icon: <IconCheck size={16} className="text-success shrink-0" />,
  },
  error: {
    container: 'bg-surface border-danger/40 text-ink',
    icon: <IconAlertCircle size={16} className="text-danger shrink-0" />,
  },
  info: {
    container: 'bg-surface border-primary/40 text-ink',
    icon: <IconInfoCircle size={16} className="text-primary shrink-0" />,
  },
};

export function ToastProvider({
  children,
  durationMs = AUTO_DISMISS_MS,
}: {
  children: ReactNode;
  durationMs?: number;
}) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const timersRef = useRef<Map<string, number>>(new Map());

  const dismiss = useCallback((id: string) => {
    const timer = timersRef.current.get(id);
    if (timer !== undefined) {
      window.clearTimeout(timer);
      timersRef.current.delete(id);
    }
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const push = useCallback(
    (tone: ToastTone, message: string): string => {
      const id = nextToastId();
      setToasts((prev) => [...prev, { id, tone, message }]);
      if (durationMs > 0) {
        const timer = window.setTimeout(() => {
          timersRef.current.delete(id);
          setToasts((prev) => prev.filter((item) => item.id !== id));
        }, durationMs);
        timersRef.current.set(id, timer);
      }
      return id;
    },
    [durationMs],
  );

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers.values()) {
        window.clearTimeout(timer);
      }
      timers.clear();
    };
  }, []);

  const api = useMemo<ToastApi>(
    () => ({
      success: (message: string) => push('success', message),
      error: (message: string) => push('error', message),
      info: (message: string) => push('info', message),
      dismiss,
    }),
    [push, dismiss],
  );

  const viewport = (
    <div
      aria-live="polite"
      aria-atomic="false"
      className="fixed bottom-4 right-4 z-[60] flex flex-col gap-2 w-full max-w-sm pointer-events-none px-4 sm:px-0 no-print"
    >
      {toasts.map((item) => {
        const style = toneStyles[item.tone];
        return (
          <div
            key={item.id}
            role={item.tone === 'error' ? 'alert' : 'status'}
            className={`pointer-events-auto flex items-start gap-2.5 rounded-lg border px-3.5 py-2.5 text-sm shadow-lg ${style.container}`}
          >
            <span className="mt-0.5">{style.icon}</span>
            <span className="flex-1 text-xs leading-relaxed text-ink">{item.message}</span>
            <button
              type="button"
              onClick={() => dismiss(item.id)}
              aria-label="Dismiss notification"
              className="p-0.5 rounded text-ink-subtle hover:text-ink hover:bg-surface-subtle cursor-pointer"
            >
              <IconX size={14} />
            </button>
          </div>
        );
      })}
    </div>
  );

  return (
    <ToastContext.Provider value={api}>
      {children}
      {typeof document !== 'undefined' && document.body
        ? createPortal(viewport, document.body)
        : viewport}
    </ToastContext.Provider>
  );
}

export function useToast(): ToastApi {
  return useContext(ToastContext);
}
