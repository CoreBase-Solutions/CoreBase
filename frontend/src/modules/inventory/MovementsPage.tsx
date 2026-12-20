import { IconArrowBackUp } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
import { formatDecimal } from '../../components/money';
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  PageHeader,
  Pagination,
  QueryError,
} from '../../components/ui';
import { useT } from '../../i18n';

const PAGE_SIZE = 25;

export function MovementsPage({ permissions = [] }: { permissions?: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('inventory.stock.write');
  const canReadProducts = permissions.includes('inventory.product.read');

  const [typeFilter, setTypeFilter] = useState<string>('all');
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState('');
  const confirmReverse = useConfirm<{ documentId: string; summary: string }>();

  const ledgerQ = useQuery({
    queryKey: ['inventory', 'ledger', typeFilter, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/ledger', {
        params: {
          query: {
            movement_type: typeFilter === 'all' ? undefined : typeFilter,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const productsQ = useQuery({
    queryKey: ['inventory', 'products', 'lookup'],
    enabled: canReadProducts,
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/products', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const warehousesQ = useQuery({
    queryKey: ['inventory', 'warehouses'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/warehouses');
      if (err) throw err;
      return data;
    },
  });

  const reverseDoc = useMutation({
    mutationFn: async (documentId: string) => {
      const { data, error: err } = await api.POST(
        '/api/v1/inventory/documents/{document_id}/reverse',
        { params: { path: { document_id: documentId } } },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      void qc.invalidateQueries({ queryKey: ['inventory'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmReverse.close(),
  });

  const productById = new Map((productsQ.data ?? []).map((p) => [p.id, p]));
  const warehouseById = new Map((warehousesQ.data ?? []).map((w) => [w.id, w]));
  const items = ledgerQ.data?.items ?? [];
  const total = ledgerQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader pretitle={t('Inventory')} title={t('Movements')} />

      <Card>
        <div className="px-5 py-3.5 border-b border-border">
          <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
            {['all', 'receipt', 'shipment', 'transfer_in', 'transfer_out', 'adjustment', 'reversal'].map(
              (key) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => {
                    setTypeFilter(key);
                    setOffset(0);
                  }}
                  className={`px-3 h-8 font-medium capitalize cursor-pointer ${
                    typeFilter === key
                      ? 'bg-primary-soft text-primary'
                      : 'bg-surface text-ink-muted hover:text-ink'
                  }`}
                >
                  {key.replace('_', ' ')}
                </button>
              ),
            )}
          </div>
        </div>

        {error && (
          <div className="p-4">
            <Alert>{error}</Alert>
          </div>
        )}

        {ledgerQ.isError && (
          <QueryError
            error={ledgerQ.error}
            onRetry={() => void ledgerQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !ledgerQ.isLoading && !ledgerQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Date')}</th>
                  <th className="px-4 py-2.5">{t('Product')}</th>
                  <th className="px-4 py-2.5">{t('Warehouse')}</th>
                  <th className="px-4 py-2.5">{t('Type')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Delta')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Balance After')}</th>
                  {canWrite && <th className="px-4 py-2.5 text-right">{t('Actions')}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((e) => {
                  const isNeg = e.quantity_delta.startsWith('-');
                  const prod = productById.get(e.product_id);
                  const wh = warehouseById.get(e.warehouse_id);
                  return (
                    <tr key={e.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3 text-xs text-ink-muted tabular-nums whitespace-nowrap">
                        {e.created_at.slice(0, 19).replace('T', ' ')}
                      </td>
                      <td className="px-4 py-3 text-ink">
                        {prod ? (
                          <span>
                            <span className="font-mono text-xs text-ink-muted mr-1.5">
                              {prod.sku}
                            </span>
                            <span className="font-medium">{prod.name}</span>
                          </span>
                        ) : (
                          <span className="font-mono text-xs text-ink-muted">
                            {e.product_id.slice(0, 8)}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-ink-muted">
                        {wh ? (
                          <span>
                            <span className="font-mono text-xs mr-1.5">{wh.code}</span>
                            <span>{wh.name}</span>
                          </span>
                        ) : (
                          <span className="font-mono text-xs">{e.warehouse_id.slice(0, 8)}</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={isNeg ? 'warning' : 'success'}>
                          {e.movement_type.replace('_', ' ')}
                        </Badge>
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-medium tabular-nums ${
                          isNeg ? 'text-danger' : 'text-success'
                        }`}
                      >
                        {isNeg ? '' : '+'}
                        {formatDecimal(e.quantity_delta)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink">
                        {formatDecimal(e.balance_after)}
                      </td>
                      {canWrite && (
                        <td className="px-4 py-3 text-right">
                          {e.movement_type !== 'reversal' ? (
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={reverseDoc.isPending}
                              onClick={() =>
                                confirmReverse.ask({
                                  documentId: e.document_id,
                                  summary: `${prod ? `${prod.sku} · ${prod.name}` : e.product_id.slice(0, 8)} (${e.movement_type.replace('_', ' ')}, ${isNeg ? '' : '+'}${formatDecimal(e.quantity_delta)})`,
                                })
                              }
                            >
                              <IconArrowBackUp size={14} />
                              {t('Reverse')}
                            </Button>
                          ) : (
                            <span className="text-xs text-ink-subtle">—</span>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        <Pagination
          total={total}
          limit={PAGE_SIZE}
          offset={offset}
          onChange={setOffset}
          prevLabel={t('Previous')}
          nextLabel={t('Next')}
        />
      </Card>

      <ConfirmDialog
        open={confirmReverse.target !== null}
        title={t('Reverse Stock Document')}
        message={
          <>
            {t(
              'Are you sure you want to reverse this stock document? Compensating stock movements will be posted and cannot be undone.',
            )}
            {confirmReverse.target && (
              <span className="block mt-1 font-medium text-ink">
                {confirmReverse.target.summary}
              </span>
            )}
          </>
        }
        confirmLabel={t('Reverse')}
        variant="danger"
        loading={reverseDoc.isPending}
        onCancel={confirmReverse.close}
        onConfirm={() => {
          if (confirmReverse.target) reverseDoc.mutate(confirmReverse.target.documentId);
        }}
      />
    </div>
  );
}
