import type { ReactNode } from 'react';

type ChartTone = 'primary' | 'success' | 'warning' | 'danger';

const STROKE_BY_TONE: Record<ChartTone, string> = {
  primary: 'var(--cb-primary)',
  success: 'var(--cb-success)',
  warning: 'var(--cb-warning)',
  danger: 'var(--cb-danger)',
};

const BG_BY_TONE: Record<ChartTone, string> = {
  primary: 'bg-primary',
  success: 'bg-success',
  warning: 'bg-warning',
  danger: 'bg-danger',
};

export function DonutGauge({
  percent,
  label,
  sublabel,
  tone = 'primary',
  size = 136,
  strokeWidth = 12,
}: {
  percent: number;
  label: string;
  sublabel?: string;
  tone?: ChartTone;
  size?: number;
  strokeWidth?: number;
}) {
  const clamped = Math.max(0, Math.min(100, Number.isFinite(percent) ? percent : 0));
  const r = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * r;
  const dashOffset = circumference * (1 - clamped / 100);

  return (
    <div className="relative inline-flex items-center justify-center shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--cb-surface-subtle)"
          strokeWidth={strokeWidth}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={STROKE_BY_TONE[tone]}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          className="transition-[stroke-dashoffset] duration-500 ease-out"
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center px-2">
        <span className="text-xl font-bold text-ink tabular-nums leading-tight">{label}</span>
        {sublabel && (
          <span className="text-[11px] text-ink-muted mt-0.5 leading-tight">{sublabel}</span>
        )}
      </div>
    </div>
  );
}

export interface GroupedBarItem {
  label: string;
  seriesA: number;
  seriesB: number;
  seriesALabel: string;
  seriesBLabel: string;
  footerLabel?: string;
}

export function GroupedBarChart({
  items,
  legendA,
  legendB,
  toneA = 'success',
  toneB = 'warning',
  height = 176,
}: {
  items: GroupedBarItem[];
  legendA: string;
  legendB: string;
  toneA?: ChartTone;
  toneB?: ChartTone;
  height?: number;
}) {
  const maxVal = Math.max(
    1,
    ...items.flatMap((it) => [Math.max(0, it.seriesA), Math.max(0, it.seriesB)]),
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-4 text-xs text-ink-muted">
        <span className="inline-flex items-center gap-1.5">
          <span className={`w-2.5 h-2.5 rounded-xs ${BG_BY_TONE[toneA]}`} />
          {legendA}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className={`w-2.5 h-2.5 rounded-xs ${BG_BY_TONE[toneB]}`} />
          {legendB}
        </span>
      </div>

      <div
        className="relative grid gap-4 items-end pt-4 pb-1 border-b border-border"
        style={{
          gridTemplateColumns: `repeat(${Math.max(1, items.length)}, minmax(0, 1fr))`,
          minHeight: height,
        }}
      >
        {/* Subtle horizontal reference lines */}
        <div className="pointer-events-none absolute inset-x-0 top-4 bottom-8 flex flex-col justify-between">
          <div className="border-t border-dashed border-border/70" />
          <div className="border-t border-dashed border-border/70" />
          <div className="border-t border-dashed border-border/70" />
        </div>

        {items.map((item) => {
          const hA = Math.max(item.seriesA > 0 ? 10 : 4, Math.round((Math.max(0, item.seriesA) / maxVal) * (height - 56)));
          const hB = Math.max(item.seriesB > 0 ? 10 : 4, Math.round((Math.max(0, item.seriesB) / maxVal) * (height - 56)));
          return (
            <div key={item.label} className="relative z-10 flex flex-col items-center gap-2">
              <div className="flex items-end justify-center gap-2 w-full" style={{ height: height - 48 }}>
                <div className="flex flex-col items-center gap-1 flex-1 max-w-[44px]">
                  <span className="text-[11px] font-medium text-ink-muted tabular-nums truncate max-w-full">
                    {item.seriesALabel}
                  </span>
                  <div
                    title={`${legendA}: ${item.seriesALabel}`}
                    className={`w-full rounded-t-md ${BG_BY_TONE[toneA]} opacity-90 hover:opacity-100 transition-all`}
                    style={{ height: hA }}
                  />
                </div>
                <div className="flex flex-col items-center gap-1 flex-1 max-w-[44px]">
                  <span className="text-[11px] font-medium text-ink-muted tabular-nums truncate max-w-full">
                    {item.seriesBLabel}
                  </span>
                  <div
                    title={`${legendB}: ${item.seriesBLabel}`}
                    className={`w-full rounded-t-md ${BG_BY_TONE[toneB]} opacity-90 hover:opacity-100 transition-all`}
                    style={{ height: hB }}
                  />
                </div>
              </div>
              <div className="text-center">
                <div className="text-xs font-semibold text-ink">{item.label}</div>
                {item.footerLabel && (
                  <div className="text-[11px] text-ink-muted tabular-nums mt-0.5">
                    {item.footerLabel}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export interface ProgressBarRow {
  key: string;
  label: string;
  valueLabel: string;
  value: number;
  tone?: ChartTone;
  icon?: ReactNode;
}

export function HorizontalProgressBars({ rows }: { rows: ProgressBarRow[] }) {
  const maxVal = Math.max(1, ...rows.map((r) => Math.max(0, r.value)));
  return (
    <div className="space-y-3.5">
      {rows.map((row) => {
        const pct = Math.max(row.value > 0 ? 6 : 0, Math.min(100, (Math.max(0, row.value) / maxVal) * 100));
        return (
          <div key={row.key} className="space-y-1.5">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="inline-flex items-center gap-1.5 font-medium text-ink truncate">
                {row.icon}
                {row.label}
              </span>
              <span className="font-semibold text-ink tabular-nums shrink-0">{row.valueLabel}</span>
            </div>
            <div className="h-2 w-full rounded-full bg-surface-subtle overflow-hidden">
              <div
                className={`h-full rounded-full ${BG_BY_TONE[row.tone ?? 'primary']} transition-all duration-500`}
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}
