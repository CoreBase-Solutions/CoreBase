import { IconArrowRight, IconPlus, IconPrinter } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { useCompanies, usePartiesLookup } from '../../api/queries';
import type { components } from '../../api/schema';
import { LineItemsEditor, emptyDraftLine } from '../../components/LineItemsEditor';
import type { DraftLine } from '../../components/LineItemsEditor';
import { StatusBar } from '../../components/StatusBar';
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
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

type QuotationOut = components['schemas']['QuotationOut'];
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
  const [viewQuote, setViewQuote] = useState<QuotationOut | null>(null);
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

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));

  const companiesQ = useCompanies(permissions.includes('core.company.read'));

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
            discount_percent: '0',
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
  const customerParties = parties.filter((p) => p.is_customer);
  const selectableCustomers = customerParties.length > 0 ? customerParties : parties;
  const partyById = new Map(parties.map((p) => [p.id, p]));
  const partyNames = new Map(parties.map((p) => [p.id, p.name]));
  const companyById = new Map((companiesQ.data ?? []).map((c) => [c.id, c]));
  const activeCompany = activeCompanyId ? companyById.get(activeCompanyId) : undefined;
  const defaultTaxRate = activeCompany?.tax_regime === 'simplified' ? '0' : '18';
  const items = quotesQ.data?.items ?? [];
  const total = quotesQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        pretitle={t('Sales')}
        title={t('Quotations')}
        className="no-print"
        actions={
          canWrite && (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setPartyId(selectableCustomers[0]?.id ?? '');
                setCurrency(activeCompany?.currency ?? 'AZN');
                setNotes('');
                setLines([emptyDraftLine(defaultTaxRate)]);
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

      <Card className="no-print">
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

        {quotesQ.isError && (
          <QueryError
            error={quotesQ.error}
            onRetry={() => void quotesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !quotesQ.isLoading && !quotesQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Reference')}</th>
                  <th className="px-4 py-2.5">{t('Customer')}</th>
                  <th className="px-4 py-2.5">{t('Lines')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Total')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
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
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => setViewQuote(q)}
                          title={t('Print')}
                        >
                          <IconPrinter size={14} />
                        </Button>
                        {canWrite && canOrder && q.status === 'open' && (
                          <Button
                            size="sm"
                            disabled={convertToOrder.isPending}
                            onClick={() => convertToOrder.mutate(q.id)}
                          >
                            {t('Convert to Order')}
                            <IconArrowRight size={14} />
                          </Button>
                        )}
                      </div>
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

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={t('New Quotation')} size="lg">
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
              <Field label={t('Customer')} required>
                <Select required value={partyId} onChange={(e) => setPartyId(e.target.value)}>
                  {selectableCustomers.map((p) => (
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

          <LineItemsEditor
            lines={lines}
            onChange={setLines}
            permissions={permissions}
            currency={currency}
            partyId={partyId}
            defaultTaxRate={defaultTaxRate}
          />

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

      <Modal
        open={viewQuote !== null}
        onClose={() => setViewQuote(null)}
        title={`${t('Quotation')} · ${viewQuote?.reference ?? ''}`}
        size="lg"
      >
        {viewQuote && (() => {
          const seller = companyById.get(viewQuote.company_id);
          const buyer = partyById.get(viewQuote.party_id);
          return (
            <div className="space-y-4 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 no-print">
                <StatusBar
                  steps={[
                    { id: 'open', label: t('Open') },
                    { id: 'converted', label: t('Converted') },
                  ]}
                  current={viewQuote.status}
                />
                {canWrite && canOrder && viewQuote.status === 'open' && (
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={convertToOrder.isPending}
                    onClick={() => {
                      convertToOrder.mutate(viewQuote.id);
                      setViewQuote(null);
                    }}
                  >
                    {t('Convert to Order')}
                    <IconArrowRight size={14} />
                  </Button>
                )}
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs text-ink-muted border-b border-border pb-3">
                <div>
                  <div className="uppercase text-[10px] font-semibold tracking-wider text-ink-subtle mb-1">
                    {t('Seller')}
                  </div>
                  <div className="font-semibold text-ink text-sm">
                    {seller?.name ?? 'CoreBase Company'}
                  </div>
                  {seller?.tax_id && (
                    <div className="font-mono">
                      {t('Tax ID')}: {seller.tax_id}
                    </div>
                  )}
                  {seller?.legal_address && <div>{seller.legal_address}</div>}
                  {seller?.bank_name && <div>{seller.bank_name}</div>}
                  {seller?.iban && <div className="font-mono">IBAN: {seller.iban}</div>}
                </div>
                <div className="sm:text-right">
                  <div className="uppercase text-[10px] font-semibold tracking-wider text-ink-subtle mb-1">
                    {t('Buyer')}
                  </div>
                  <div className="font-semibold text-ink text-sm">
                    {buyer?.name ?? partyNames.get(viewQuote.party_id) ?? viewQuote.party_id}
                  </div>
                  {buyer?.tax_id && (
                    <div className="font-mono">
                      {t('Tax ID')}: {buyer.tax_id}
                    </div>
                  )}
                  {buyer?.legal_address && <div>{buyer.legal_address}</div>}
                  <div className="mt-1">
                    <Badge tone="primary">{viewQuote.status}</Badge>
                  </div>
                </div>
              </div>

              <table className="w-full text-left border-collapse text-xs border border-border">
                <thead>
                  <tr className="bg-surface-subtle border-b border-border text-ink-muted">
                    <th className="px-2.5 py-2">#</th>
                    <th className="px-2.5 py-2">{t('Product / Service')}</th>
                    <th className="px-2.5 py-2 text-right">{t('Quantity')}</th>
                    <th className="px-2.5 py-2 text-right">{t('Price')}</th>
                    <th className="px-2.5 py-2 text-right">{t('Amount')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {(viewQuote.lines ?? []).map((ln, idx) => (
                    <tr key={ln.id}>
                      <td className="px-2.5 py-2 tabular-nums">{idx + 1}</td>
                      <td className="px-2.5 py-2 text-ink">{ln.description}</td>
                      <td className="px-2.5 py-2 text-right tabular-nums">
                        {ln.quantity} {ln.unit}
                      </td>
                      <td className="px-2.5 py-2 text-right tabular-nums">
                        {formatMoney(ln.unit_price, viewQuote.currency)}
                      </td>
                      <td className="px-2.5 py-2 text-right tabular-nums font-medium">
                        {formatMoney(ln.line_total, viewQuote.currency)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <div className="flex justify-end">
                <div className="w-56 space-y-1 text-xs tabular-nums">
                  <div className="flex justify-between text-ink-muted">
                    <span>{t('Subtotal')}</span>
                    <span>{formatMoney(viewQuote.subtotal, viewQuote.currency)}</span>
                  </div>
                  <div className="flex justify-between text-ink-muted">
                    <span>{t('Tax')}</span>
                    <span>{formatMoney(viewQuote.tax_total, viewQuote.currency)}</span>
                  </div>
                  <div className="flex justify-between font-semibold text-ink text-sm pt-1 border-t border-border">
                    <span>{t('Total')}</span>
                    <span>{formatMoney(viewQuote.grand_total, viewQuote.currency)}</span>
                  </div>
                </div>
              </div>

              {viewQuote.notes && (
                <div className="text-xs text-ink-muted border-t border-border pt-2">
                  <strong className="text-ink">{t('Notes')}:</strong> {viewQuote.notes}
                </div>
              )}

              <div className="flex justify-end gap-2 pt-3 border-t border-border no-print">
                <Button onClick={() => setViewQuote(null)}>{t('Cancel')}</Button>
                <Button variant="primary" onClick={() => window.print()}>
                  <IconPrinter size={15} />
                  {t('Print')}
                </Button>
              </div>
            </div>
          );
        })()}
      </Modal>
    </div>
  );
}
