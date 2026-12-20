import { IconCheck } from '@tabler/icons-react';
import type { ReactNode } from 'react';

export interface StatusStep {
  id: string;
  label: string;
}

/**
 * Odoo-inspired horizontal lifecycle statusbar stepper (e.g. Draft -> Confirmed -> Delivered).
 */
export function StatusBar({
  steps,
  current,
  dangerStates = ['cancelled', 'void', 'rejected'],
}: {
  steps: StatusStep[];
  current: string;
  dangerStates?: string[];
}) {
  const isDanger = dangerStates.includes(current);
  const activeIdx = steps.findIndex((s) => s.id === current);

  return (
    <div className="inline-flex flex-wrap items-center rounded-md border border-border bg-surface-subtle p-0.5 text-xs">
      {steps.map((step, idx) => {
        const isCurrent = step.id === current;
        const isDone = !isDanger && activeIdx > idx;
        return (
          <div
            key={step.id}
            className={`inline-flex items-center gap-1.5 px-2.5 h-7 rounded font-medium transition-colors ${
              isCurrent
                ? 'bg-primary text-white shadow-2xs'
                : isDone
                  ? 'text-success'
                  : 'text-ink-muted'
            }`}
          >
            {isDone && <IconCheck size={13} />}
            <span>{step.label}</span>
          </div>
        );
      })}
      {isDanger && (
        <div className="inline-flex items-center px-2.5 h-7 rounded font-medium bg-danger text-white capitalize">
          {current}
        </div>
      )}
    </div>
  );
}

/**
 * Odoo-inspired top-right Smart Stat Button (button_box) linking related records & counts.
 */
export function SmartButton({
  icon,
  value,
  label,
  onClick,
}: {
  icon: ReactNode;
  value: string | number;
  label: string;
  onClick?: () => void;
}) {
  const base =
    'inline-flex items-center gap-2.5 px-3 py-1.5 rounded-md border border-border bg-surface text-left transition-colors';
  const interactive = onClick ? 'hover:border-primary/40 hover:bg-primary-soft/30 cursor-pointer' : '';
  return (
    <button type="button" onClick={onClick} disabled={!onClick} className={`${base} ${interactive}`}>
      <span className="text-primary shrink-0">{icon}</span>
      <span className="leading-tight">
        <span className="block text-sm font-semibold text-ink tabular-nums">{value}</span>
        <span className="block text-[11px] text-ink-muted">{label}</span>
      </span>
    </button>
  );
}
