import { useLanguage } from './language';
import type { Metric } from './design';
import { download } from './api';

export type ModuleSummary = {
  contacts?: number | null;
  total_deals?: number | null;
  active_deals?: number | null;
  won_deals?: number | null;
  tickets?: number;
  unresolved?: number;
  unassigned?: number;
  urgent?: number;
  stages?: { label: string; count: number }[];
  statuses?: { label: string; count: number }[];
  pipeline?: { currency: string; amount: string }[];
};
export function summaryMetrics(module: string, summary: ModuleSummary | null): Metric[] {
  return (
    module === 'crm'
      ? [
          ['contacts', 'Active contacts'],
          ['total_deals', 'Total deals'],
          ['active_deals', 'Active deals'],
          ['won_deals', 'Deals won'],
        ]
      : [
          ['tickets', 'Total tickets'],
          ['unresolved', 'Unresolved tickets'],
          ['unassigned', 'Unassigned tickets'],
          ['urgent', 'Urgent tickets'],
        ]
  ).map(([key, label]) => ({
    value:
      summary?.[key as keyof ModuleSummary] === null ||
      summary?.[key as keyof ModuleSummary] === undefined
        ? '—'
        : String(summary[key as keyof ModuleSummary]),
    label,
  }));
}
export function SummaryReport({ summary }: { summary: ModuleSummary | null }) {
  const { t, language } = useLanguage();
  if (!summary) return <p className="muted">{t('Reporting is unavailable or still loading.')}</p>;
  const rows = Object.entries(summary)
    .filter(([, value]) => typeof value === 'number')
    .map(([metric, value]) => ({ metric: t(metric.replaceAll('_', ' ')), value: String(value) }));
  const pipeline = (summary.pipeline ?? []).map((value) => ({
    metric: t('Open pipeline ({0})', value.currency),
    value: value.amount,
  }));
  return (
    <>
      <p className="muted">
        {t(
          'Totals cover all records available to your role. Pipeline amounts are grouped by currency.',
        )}
      </p>
      <dl className="details">
        {[...rows, ...pipeline].map((row) => (
          <div key={row.metric}>
            <dt>{row.metric}</dt>
            <dd>{row.value}</dd>
          </div>
        ))}
      </dl>
      <button
        className="primary"
        onClick={() =>
          download(
            language === 'az'
              ? [...rows, ...pipeline].map((row) => ({ Göstərici: row.metric, Dəyər: row.value }))
              : [...rows, ...pipeline],
            'summary',
          )
        }
      >
        {t('Export summary CSV')}
      </button>
    </>
  );
}
