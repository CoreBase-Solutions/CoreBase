import { IconCheck, IconFileSpreadsheet, IconUpload } from '@tabler/icons-react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { ChangeEvent } from 'react';
import { extractErrorMessage, postMultipart } from '../../api/client';
import type { components } from '../../api/schema';
import { Alert, Badge, Button, Card, CardHeader, EmptyState, PageHeader } from '../../components/ui';
import { useT } from '../../i18n';

type ImportResultOut = components['schemas']['ImportResultOut'];
type ImportKind = 'parties' | 'products' | 'opening-stock';

export function DataImportPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const [kind, setKind] = useState<ImportKind>('parties');
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResultOut | null>(null);
  const [error, setError] = useState('');

  const canParties = permissions.includes('core.party.write');
  const canProducts = permissions.includes('inventory.product.write');
  const canStock = permissions.includes('inventory.stock.write');

  const allTabs: { id: ImportKind; label: string; enabled: boolean; desc: string }[] = [
    {
      id: 'parties',
      label: t('Parties'),
      enabled: canParties,
      desc: 'Import customers & vendors with VÖEN, legal address, and IBAN from Excel or CSV.',
    },
    {
      id: 'products',
      label: t('Products'),
      enabled: canProducts,
      desc: 'Import product catalog SKUs, names, and units of measure.',
    },
    {
      id: 'opening-stock',
      label: t('Opening Stock'),
      enabled: canStock,
      desc: 'Import opening warehouse stock quantities by warehouse_code and SKU.',
    },
  ];
  const tabs = allTabs.filter((x) => x.enabled);
  const effectiveKind: ImportKind | undefined = tabs.some((x) => x.id === kind)
    ? kind
    : tabs[0]?.id;
  const activeMeta = tabs.find((x) => x.id === effectiveKind);

  const runImport = useMutation({
    mutationFn: async (dryRun: boolean) => {
      if (!effectiveKind) throw new Error('No import permissions enabled.');
      if (!file) throw new Error('Select a .csv or .xlsx file first.');
      const fd = new FormData();
      fd.append('file', file);
      return await postMultipart<ImportResultOut>(
        `/api/v1/imports/${effectiveKind}?dry_run=${dryRun ? 'true' : 'false'}`,
        fd,
      );
    },
    onSuccess: (data) => {
      setError('');
      setResult(data);
      if (!data.dry_run && data.created_count > 0) {
        qc.invalidateQueries({ queryKey: ['parties'] });
        qc.invalidateQueries({ queryKey: ['inventory'] });
      }
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  function onSelectFile(e: ChangeEvent<HTMLInputElement>) {
    setFile(e.target.files?.[0] ?? null);
    setResult(null);
    setError('');
  }

  return (
    <div className="space-y-5">
      <PageHeader pretitle={t('Workspace')} title={t('Data Import')} />

      <Card>
        <CardHeader
          title={t('Bulk CSV / Excel Onboarding')}
          subtitle="Download an Excel template, run a safe dry-run validation first, then commit."
        />
        <div className="p-5 space-y-4">
          {!effectiveKind ? (
            <EmptyState title={t('No records found')} />
          ) : (
            <>
              <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
                {tabs.map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => {
                      setKind(tab.id);
                      setResult(null);
                      setError('');
                    }}
                    className={`px-3.5 h-8 font-medium cursor-pointer ${
                      effectiveKind === tab.id
                        ? 'bg-primary-soft text-primary'
                        : 'bg-surface text-ink-muted hover:text-ink'
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              {activeMeta && <p className="text-xs text-ink-muted">{activeMeta.desc}</p>}

              <div className="flex flex-wrap items-center gap-3">
                <a
                  href={`/api/v1/imports/templates/${effectiveKind}.xlsx`}
                  download
                  className="inline-flex items-center gap-1.5 h-9 px-3 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
                >
                  <IconFileSpreadsheet size={15} />
                  {t('Download Template')} (.xlsx)
                </a>

                <label className="inline-flex items-center gap-1.5 h-9 px-3 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle cursor-pointer">
                  <IconUpload size={15} />
                  <span>{file ? file.name : `${t('Choose File')} (.csv / .xlsx)`}</span>
                  <input
                    type="file"
                    accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    className="hidden"
                    onChange={onSelectFile}
                  />
                </label>

                <Button
                  disabled={!file || runImport.isPending}
                  onClick={() => runImport.mutate(true)}
                >
                  {t('Validate (Dry Run)')}
                </Button>

                <Button
                  variant="primary"
                  disabled={
                    !file ||
                    runImport.isPending ||
                    (result !== null && result.errors.length > 0)
                  }
                  onClick={() => runImport.mutate(false)}
                >
                  <IconCheck size={15} />
                  {t('Import Now')}
                </Button>
              </div>
            </>
          )}

          {error && <Alert>{error}</Alert>}

          {result && (
            <div className="space-y-3 pt-2 border-t border-border">
              <div className="flex flex-wrap gap-2 text-xs">
                <Badge tone={result.dry_run ? 'neutral' : 'success'}>
                  {result.dry_run ? 'Dry Run Preview' : 'Imported'}
                </Badge>
                <Badge>Total rows: {result.total_rows}</Badge>
                <Badge tone="primary">Valid: {result.valid_rows}</Badge>
                <Badge tone="success">Created: {result.created_count}</Badge>
                {result.skipped_count > 0 && (
                  <Badge tone="warning">Skipped duplicates: {result.skipped_count}</Badge>
                )}
                {result.errors.length > 0 && (
                  <Badge tone="danger">Errors: {result.errors.length}</Badge>
                )}
              </div>

              {result.errors.length > 0 && (
                <div className="rounded-md border border-danger/30 bg-danger/5 p-3 space-y-1 text-xs">
                  {result.errors.map((err, i) => (
                    <div key={`${err.row_number}-${i}`} className="text-danger">
                      <span className="font-mono font-semibold">Row {err.row_number}:</span>{' '}
                      {err.message}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}
