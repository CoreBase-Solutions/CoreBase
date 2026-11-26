import { IconArrowRight, IconPlus } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { LineItemsEditor, emptyDraftLine } from '../../components/LineItemsEditor';
import type { DraftLine } from '../../components/LineItemsEditor';
import { formatMoney } from '../../components/money';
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
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

const PAGE_SIZE = 20;

export function QuotationsPage({
  permissions,
  activeCompanyId,
  onOrderCreated,
}: {
  permissions: string[];
  activeCompanyId: string | null;
  onOrderCreated: () => void;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('sales.quote.write');
  const canOrder = permissions.includes('sales.order.write');

  const [statusFilter, setStatusFilter] = useState<'all' | 'open' | 'converted'>('all');
  const [offset, setOffset] = useState(0);
  const [modalOpen, setModalOpen] = useState(false);
  const [error, setError] = useState('');

  const [partyId, setPartyId] = useState('');
  const [currency, setCurrency] = useState('AZN');
  const [notes, setNotes] = useState('');
  const [lines, setLines] = useState<DraftLine[]>([emptyDraftLine()]);
  const [idemKey, setIdemKey] = useState('');

  const quotesQ = useQuery({
    queryKey: ['sales', 'quotations', statusFilter, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/sales/quotations', {
        params: {
          query: {
            status: statusFilter === 'all' ? undefined : statusFilter,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const partiesQ = useQuery({
    queryKey: ['parties', 'lookup'],
    enabled: permissions.includes('core.party.read'),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/parties', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const createQuote = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a legal company first.');
      const { data, error: err } = await api.POST('/api/v1/sales/quotations', {
        body: {
          company_id: activeCompanyId,
          party_id: partyId,
          currency: currency.trim().toUpperCase(),
          notes: notes.trim() || null,
          idempotency_key: idemKey,
          lines: lines.map((ln) => ({
            item_code: ln.item_code.trim() || null,
            description: ln.description.trim(),
            unit: ln.unit.trim() || 'EA',
            quantity: ln.quantity.trim(),
            unit_price: ln.unit_price.trim(),
            tax_rate: ln.tax_rate.trim() || '0',
          })),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['sales', 'quotations'] });
      setModalOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const convertToOrder = useMutation({
    mutationFn: async (quotationId: string) => {
      const { data, error: err } = await api.POST('/api/v1/sales/quotations/{quotation_id}/convert', {
        params: { path: { quotation_id: quotationId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['sales'] });
      onOrderCreated();
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const parties = partiesQ.data ?? [];
  const partyNames = new Map(parties.map((p) => [p.id, p.name]));
  const items = quotesQ.data?.items ?? [];
  const total = quotesQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        pretitle={t('Sales')}
        title={t('Quotations')}
        actions={
          canWrite && (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setPartyId(parties[0]?.id ?? '');
                setCurrency('AZN');
                setNotes('');
                setLines([emptyDraftLine()]);
                setIdemKey(`qt-${crypto.randomUUID()}`);
                setModalOpen(true);
              }}
            >
              <IconPlus size={16} />
              {t('New Quotation')}
            </Button>
          )
        }
      />

      <Card>
        <div className="px-5 py-3.5 border-b border-border flex items-center justify-between gap-3">
          <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'open', 'converted'] as const).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => {
                  setStatusFilter(key);
                  setOffset(0);
                }}
                className={`px-3 h-8 font-medium capitalize cursor-pointer ${
                  statusFilter === key
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                {key}
              </button>
            ))}
          </div>
        </div>

        {error && !modalOpen && (
          <div className="p-4">
            <Alert>{error}</Alert>
          </div>
        )}

        {items.length === 0 && !quotesQ.isLoading ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Reference</th>
                  <th className="px-4 py-2.5">Customer</th>
                  <th className="px-4 py-2.5">Lines</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5 text-right">Total</th>
                  {canWrite && canOrder && (
                    <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((q) => (
                  <tr key={q.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-medium tabular-nums text-ink">{q.reference}</td>
                    <td className="px-4 py-3 text-ink-muted">
                      {partyNames.get(q.party_id) ?? q.party_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3 text-ink-muted tabular-nums">
                      {q.lines?.length ?? 0}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={q.status === 'converted' ? 'success' : 'primary'}>
                        {q.status}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-right font-medium tabular-nums text-ink">
                      {formatMoney(q.grand_total, q.currency)}
                    </td>
                    {canWrite && canOrder && (
                      <td className="px-4 py-3 text-right">
                        {q.status === 'open' ? (
                          <Button
                            size="sm"
                            disabled={convertToOrder.isPending}
                            onClick={() => convertToOrder.mutate(q.id)}
                          >
                            Convert to Order
                            <IconArrowRight size={14} />
                          </Button>
                        ) : (
                          <span className="text-xs text-ink-subtle">—</span>
                        )}
                      </td>
                    )}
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

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={t('New Quotation')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createQuote.mutate();
          }}
          className="space-y-4"
        >
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-3 gap-3">
            <div className="col-span-2">
              <Field label="Customer" required>
                <Select required value={partyId} onChange={(e) => setPartyId(e.target.value)}>
                  {parties.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
            <Field label={t('Currency')} required>
              <Input
                required
                maxLength={3}
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
              />
            </Field>
          </div>

          <LineItemsEditor lines={lines} onChange={setLines} />

          <Field label="Notes">
            <Input value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createQuote.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
