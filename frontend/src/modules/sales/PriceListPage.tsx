import { IconArchive, IconPlus } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { useCompanies, usePartiesLookup } from '../../api/queries';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
import { formatMoney } from '../../components/money';
import {
  Alert,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

export function PriceListPage({
  permissions,
  activeCompanyId = null,
}: {
  permissions: string[];
  activeCompanyId?: string | null;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('sales.price.write');

  const [modalOpen, setModalOpen] = useState(false);
  const [error, setError] = useState('');
  const confirmArchive = useConfirm<{ id: string; item_code: string; description: string }>();
  const [partyId, setPartyId] = useState('');
  const [itemCode, setItemCode] = useState('');
  const [description, setDescription] = useState('');
  const [unit, setUnit] = useState('EA');
  const [currency, setCurrency] = useState('AZN');
  const [unitPrice, setUnitPrice] = useState('0.00');

  const pricesQ = useQuery({
    queryKey: ['sales', 'prices'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/sales/prices', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));
  const companiesQ = useCompanies(permissions.includes('core.company.read'));

  const createPrice = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/sales/prices', {
        body: {
          party_id: partyId,
          item_code: itemCode.trim(),
          description: description.trim(),
          unit: unit.trim() || 'EA',
          currency: currency.trim().toUpperCase(),
          unit_price: unitPrice.trim(),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['sales', 'prices'] });
      setModalOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const archivePrice = useMutation({
    mutationFn: async (priceId: string) => {
      const { error: err } = await api.POST('/api/v1/sales/prices/{price_id}/archive', {
        params: { path: { price_id: priceId } },
      });
      if (err) throw err;
    },
    onSuccess: () => {
      setError('');
      void qc.invalidateQueries({ queryKey: ['sales', 'prices'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmArchive.close(),
  });

  const parties = partiesQ.data ?? [];
  const partyNames = new Map(parties.map((p) => [p.id, p.name]));
  const companies = companiesQ.data ?? [];
  const activeCompany = companies.find((c) => c.id === activeCompanyId) ?? companies[0];
  const defaultCurrency = activeCompany?.currency ?? 'AZN';
  const items = pricesQ.data ?? [];

  return (
    <div>
      <PageHeader
        pretitle={t('Sales')}
        title={t('Price List')}
        actions={
          canWrite && (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setPartyId(parties[0]?.id ?? '');
                setItemCode('');
                setDescription('');
                setUnit('EA');
                setCurrency(defaultCurrency);
                setUnitPrice('0.00');
                setModalOpen(true);
              }}
            >
              <IconPlus size={16} />
              New Price
            </Button>
          )
        }
      />

      <Card>
        {error && !modalOpen && (
          <div className="p-4">
            <Alert>{error}</Alert>
          </div>
        )}
        {pricesQ.isError && (
          <QueryError
            error={pricesQ.error}
            onRetry={() => void pricesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {items.length === 0 && !pricesQ.isLoading && !pricesQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Customer</th>
                  <th className="px-4 py-2.5">{t('Code')}</th>
                  <th className="px-4 py-2.5">Description</th>
                  <th className="px-4 py-2.5">Unit</th>
                  <th className="px-4 py-2.5 text-right">Unit Price</th>
                  {canWrite && <th className="px-4 py-2.5 text-right">{t('Actions')}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((p) => (
                  <tr key={p.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-medium text-ink">
                      {partyNames.get(p.party_id) ?? p.party_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-ink-muted">{p.item_code}</td>
                    <td className="px-4 py-3 text-ink-muted">{p.description}</td>
                    <td className="px-4 py-3 text-ink-muted">{p.unit}</td>
                    <td className="px-4 py-3 text-right font-medium tabular-nums text-ink">
                      {formatMoney(p.unit_price, p.currency)}
                    </td>
                    {canWrite && (
                      <td className="px-4 py-3 text-right">
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={archivePrice.isPending}
                          onClick={() =>
                            confirmArchive.ask({
                              id: p.id,
                              item_code: p.item_code,
                              description: p.description,
                            })
                          }
                        >
                          <IconArchive size={14} />
                          {t('Archive')}
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title="New Customer Price">
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createPrice.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label="Customer" required>
            <Select required value={partyId} onChange={(e) => setPartyId(e.target.value)}>
              {parties.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Item code" required>
              <Input required value={itemCode} onChange={(e) => setItemCode(e.target.value)} />
            </Field>
            <Field label="Unit" required>
              <Input required value={unit} onChange={(e) => setUnit(e.target.value)} />
            </Field>
          </div>
          <Field label="Description" required>
            <Input required value={description} onChange={(e) => setDescription(e.target.value)} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Unit price" required>
              <Input
                required
                className="tabular-nums"
                value={unitPrice}
                onChange={(e) => setUnitPrice(e.target.value)}
              />
            </Field>
            <Field label={t('Currency')} required>
              <Input
                required
                maxLength={3}
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
              />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createPrice.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={confirmArchive.target !== null}
        title={t('Archive Price')}
        message={
          <>
            {t(
              'Are you sure you want to archive this price entry? It will no longer apply to new documents.',
            )}
            {confirmArchive.target && (
              <span className="block mt-1 font-medium text-ink">
                <span className="font-mono">{confirmArchive.target.item_code}</span> ·{' '}
                {confirmArchive.target.description}
              </span>
            )}
          </>
        }
        confirmLabel={t('Archive')}
        variant="danger"
        loading={archivePrice.isPending}
        onCancel={confirmArchive.close}
        onConfirm={() => {
          if (confirmArchive.target) archivePrice.mutate(confirmArchive.target.id);
        }}
      />
    </div>
  );
}
