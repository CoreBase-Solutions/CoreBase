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
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

const PAGE_SIZE = 25;

type ProductType = 'storable' | 'service' | 'consumable';
type ValuationMethod = 'avco' | 'fifo';

const PRODUCT_TYPE_LABELS: Record<string, string> = {
  storable: 'Storable',
  service: 'Service',
  consumable: 'Consumable',
};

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
  const [productType, setProductType] = useState<ProductType>('storable');
  const [valuationMethod, setValuationMethod] = useState<ValuationMethod>('avco');
  const [barcode, setBarcode] = useState('');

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
        body: {
          sku: sku.trim(),
          name: name.trim(),
          unit: unit.trim() || 'EA',
          product_type: productType,
          valuation_method: valuationMethod,
          barcode: barcode.trim() || null,
        },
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
                setProductType('storable');
                setValuationMethod('avco');
                setBarcode('');
                setModalOpen(true);
              }}
            >
              <IconPlus size={16} />
              {t('New Product')}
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
                  <th className="px-4 py-2.5">{t('Type')}</th>
                  <th className="px-4 py-2.5">{t('Valuation Method')}</th>
                  <th className="px-4 py-2.5">{t('Barcode')}</th>
                  <th className="px-4 py-2.5">{t('Unit')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((p) => (
                  <tr key={p.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-mono text-xs text-ink">{p.sku}</td>
                    <td className="px-4 py-3 font-medium text-ink">{p.name}</td>
                    <td className="px-4 py-3">
                      <Badge tone={p.product_type === 'storable' ? 'primary' : 'neutral'}>
                        {t(PRODUCT_TYPE_LABELS[p.product_type] ?? p.product_type)}
                      </Badge>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone="neutral">{p.valuation_method.toUpperCase()}</Badge>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-ink-muted">
                      {p.barcode ?? '—'}
                    </td>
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

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={t('New Product')}>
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
            <Field label={t('Unit')} required>
              <Input required placeholder="EA" value={unit} onChange={(e) => setUnit(e.target.value)} />
            </Field>
          </div>
          <Field label={t('Name')} required>
            <Input required value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Product Type')} required>
              <Select
                value={productType}
                onChange={(e) => setProductType(e.target.value as ProductType)}
              >
                <option value="storable">{t('Storable')}</option>
                <option value="service">{t('Service')}</option>
                <option value="consumable">{t('Consumable')}</option>
              </Select>
            </Field>
            <Field label={t('Valuation Method')} required>
              <Select
                value={valuationMethod}
                onChange={(e) => setValuationMethod(e.target.value as ValuationMethod)}
              >
                <option value="avco">AVCO</option>
                <option value="fifo">FIFO</option>
              </Select>
            </Field>
          </div>
          <Field label={t('Barcode')}>
            <Input
              placeholder="4760000000001"
              value={barcode}
              onChange={(e) => setBarcode(e.target.value)}
            />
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
