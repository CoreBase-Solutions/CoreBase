import { IconPlus, IconSearch } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  Pagination,
  QueryError,
} from '../../components/ui';
import { useT } from '../../i18n';

const PAGE_SIZE = 25;

export function ProductsPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('inventory.product.write');

  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);
  const [modalOpen, setModalOpen] = useState(false);
  const [error, setError] = useState('');

  const [sku, setSku] = useState('');
  const [name, setName] = useState('');
  const [unit, setUnit] = useState('EA');

  const productsQ = useQuery({
    queryKey: ['inventory', 'products', search, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/products', {
        params: { query: { search: search.trim() || undefined, limit: PAGE_SIZE, offset } },
      });
      if (err) throw err;
      return data;
    },
  });

  const createProduct = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/inventory/products', {
        body: { sku: sku.trim(), name: name.trim(), unit: unit.trim() || 'EA' },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['inventory', 'products'] });
      setModalOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const items = productsQ.data?.items ?? [];
  const total = productsQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        pretitle={t('Inventory')}
        title={t('Products')}
        actions={
          canWrite && (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setSku('');
                setName('');
                setUnit('EA');
                setModalOpen(true);
              }}
            >
              <IconPlus size={16} />
              New Product
            </Button>
          )
        }
      />

      <Card>
        <div className="px-5 py-3.5 border-b border-border flex justify-end">
          <div className="relative w-full sm:w-64">
            <IconSearch
              size={15}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-subtle"
            />
            <Input
              className="pl-8 h-8 text-xs"
              placeholder={`${t('Search')}…`}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setOffset(0);
              }}
            />
          </div>
        </div>

        {productsQ.isError && (
          <QueryError
            error={productsQ.error}
            onRetry={() => void productsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !productsQ.isLoading && !productsQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">SKU</th>
                  <th className="px-4 py-2.5">{t('Name')}</th>
                  <th className="px-4 py-2.5">Unit</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((p) => (
                  <tr key={p.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-mono text-xs text-ink">{p.sku}</td>
                    <td className="px-4 py-3 font-medium text-ink">{p.name}</td>
                    <td className="px-4 py-3 text-ink-muted">{p.unit}</td>
                    <td className="px-4 py-3">
                      <Badge tone={p.is_active ? 'success' : 'neutral'}>
                        {p.is_active ? t('Active') : t('Inactive')}
                      </Badge>
                    </td>
                  </tr>
                ))}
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

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title="New Product">
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createProduct.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-2 gap-3">
            <Field label="SKU" required>
              <Input required placeholder="LAP-01" value={sku} onChange={(e) => setSku(e.target.value)} />
            </Field>
            <Field label="Unit" required>
              <Input required placeholder="EA" value={unit} onChange={(e) => setUnit(e.target.value)} />
            </Field>
          </div>
          <Field label={t('Name')} required>
            <Input required value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createProduct.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
