import {
  IconBan,
  IconCash,
  IconCheck,
  IconFileCode,
  IconFileSpreadsheet,
  IconFileTypePdf,
  IconPlus,
  IconPrinter,
  IconReceiptRefund,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { useCompanies, usePartiesLookup } from '../../api/queries';
import type { components } from '../../api/schema';
import { DocumentChatter } from '../../components/DocumentChatter';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
import { LineItemsEditor, emptyDraftLine } from '../../components/LineItemsEditor';
import type { DraftLine } from '../../components/LineItemsEditor';
import { SmartButton, StatusBar } from '../../components/StatusBar';
import { formatMoney, toFixedDecimal } from '../../components/money';
import { useToast } from '../../components/ToastProvider';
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

type InvoiceOut = components['schemas']['InvoiceOut'];
const PAGE_SIZE = 20;

function eqaimeStatusTone(status: string): 'neutral' | 'primary' | 'success' | 'warning' | 'danger' {
  if (status === 'accepted' || status === 'sent') return 'success';
  if (status === 'xml_exported') return 'primary';
  if (status === 'rejected') return 'danger';
  return 'neutral';
}

export function InvoicesPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();
  const canWrite = permissions.includes('invoicing.invoice.write');
  const canPay = permissions.includes('invoicing.payment.write');

  const [statusFilter, setStatusFilter] = useState<'all' | 'draft' | 'issued' | 'partially_paid' | 'paid'>('all');
  const [offset, setOffset] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [payInvoice, setPayInvoice] = useState<InvoiceOut | null>(null);
  const [viewInvoice, setViewInvoice] = useState<InvoiceOut | null>(null);
  const [error, setError] = useState('');
  const confirmAction = useConfirm<{
    kind: 'issue' | 'void' | 'credit_note';
    invoice: InvoiceOut;
  }>();

  const [partyId, setPartyId] = useState('');
  const [currency, setCurrency] = useState('AZN');
  const [dueDate, setDueDate] = useState('');
  const [eqaimeNum, setEqaimeNum] = useState('');
  const [contractNum, setContractNum] = useState('');
  const [contractDate, setContractDate] = useState('');
  const [lines, setLines] = useState<DraftLine[]>([emptyDraftLine()]);
  const [idemKey, setIdemKey] = useState('');

  const [editEqaime, setEditEqaime] = useState('');
  const [editContract, setEditContract] = useState('');

  const [payAmount, setPayAmount] = useState('');
  const [payDate, setPayDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [payMethod, setPayMethod] = useState<'bank_transfer' | 'cash' | 'card' | 'other'>('bank_transfer');
  const [payRef, setPayRef] = useState('');
  const [payIdemKey, setPayIdemKey] = useState('');

  const summaryQ = useQuery({
    queryKey: ['invoicing', 'summary'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/invoicing/summary');
      if (err) throw err;
      return data;
    },
  });

  const invoicesQ = useQuery({
    queryKey: ['invoicing', 'invoices', statusFilter, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/invoicing/invoices', {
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

  const createInvoice = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a legal company first.');
      const { data, error: err } = await api.POST('/api/v1/invoicing/invoices', {
        body: {
          company_id: activeCompanyId,
          party_id: partyId,
          currency: currency.trim().toUpperCase(),
          due_date: dueDate || null,
          eqaime_number: eqaimeNum.trim() || null,
          contract_number: contractNum.trim() || null,
          contract_date: contractDate || null,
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
      qc.invalidateQueries({ queryKey: ['invoicing'] });
      setCreateOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const issueInvoice = useMutation({
    mutationFn: async (invoiceId: string) => {
      const { data, error: err } = await api.POST('/api/v1/invoicing/invoices/{invoice_id}/issue', {
        params: { path: { invoice_id: invoiceId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      qc.invalidateQueries({ queryKey: ['invoicing'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmAction.close(),
  });

  const voidInvoice = useMutation({
    mutationFn: async (invoiceId: string) => {
      const { data, error: err } = await api.POST('/api/v1/invoicing/invoices/{invoice_id}/void', {
        params: { path: { invoice_id: invoiceId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      qc.invalidateQueries({ queryKey: ['invoicing'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmAction.close(),
  });

  const creditNote = useMutation({
    mutationFn: async (invoiceId: string) => {
      const { data, error: err } = await api.POST(
        '/api/v1/invoicing/invoices/{invoice_id}/credit-note',
        {
          params: { path: { invoice_id: invoiceId } },
        },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      qc.invalidateQueries({ queryKey: ['invoicing'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmAction.close(),
  });

  const saveFiscalRef = useMutation({
    mutationFn: async () => {
      if (!viewInvoice) throw new Error('Select an invoice.');
      const { data, error: err } = await api.PATCH(
        '/api/v1/invoicing/invoices/{invoice_id}/fiscal-ref',
        {
          params: { path: { invoice_id: viewInvoice.id } },
          body: {
            eqaime_number: editEqaime.trim() || null,
            contract_number: editContract.trim() || null,
          },
        },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: (updated) => {
      setViewInvoice(updated);
      qc.invalidateQueries({ queryKey: ['invoicing'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const recordPayment = useMutation({
    mutationFn: async () => {
      if (!payInvoice) throw new Error('Select an invoice.');
      const { data, error: err } = await api.POST('/api/v1/invoicing/invoices/{invoice_id}/payments', {
        params: { path: { invoice_id: payInvoice.id } },
        body: {
          payment_date: payDate,
          amount: payAmount.trim(),
          method: payMethod,
          reference: payRef.trim() || null,
          idempotency_key: payIdemKey,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['invoicing'] });
      setPayInvoice(null);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const exportEqaimeXml = useMutation({
    mutationFn: async (inv: InvoiceOut) => {
      const resp = await fetch(
        `/api/v1/invoicing/invoices/${encodeURIComponent(inv.id)}/eqaime.xml`,
        { credentials: 'include' },
      );
      if (!resp.ok) {
        const text = await resp.text();
        let detail = `Export failed (${resp.status})`;
        try {
          const parsed = JSON.parse(text) as unknown;
          detail = extractErrorMessage(parsed, detail);
        } catch {
          if (text.trim()) detail = text.slice(0, 200);
        }
        throw new Error(detail);
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${inv.invoice_number ?? inv.id}-eqaime.xml`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      return inv;
    },
    onSuccess: (inv) => {
      void qc.invalidateQueries({ queryKey: ['invoicing'] });
      if (viewInvoice && viewInvoice.id === inv.id) {
        setViewInvoice({ ...viewInvoice, eqaime_status: 'xml_exported' });
      }
      toast.success(t('e-Qaimə XML exported.'));
    },
    onError: (err) => {
      const msg = extractErrorMessage(err);
      setError(msg);
      toast.error(msg);
    },
  });

  const parties = partiesQ.data ?? [];
  const customerParties = parties.filter((p) => p.is_customer);
  const selectableCustomers = customerParties.length > 0 ? customerParties : parties;
  const partyById = new Map(parties.map((p) => [p.id, p]));
  const partyNames = new Map(parties.map((p) => [p.id, p.name]));
  const companyById = new Map((companiesQ.data ?? []).map((c) => [c.id, c]));
  const activeCompany = activeCompanyId ? companyById.get(activeCompanyId) : undefined;
  const defaultTaxRate = activeCompany?.tax_regime === 'simplified' ? '0' : '18';
  const items = invoicesQ.data?.items ?? [];
  const total = invoicesQ.data?.total ?? 0;
  const summaries = summaryQ.data ?? [];

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('Invoicing')}
        title={t('Invoices')}
        className="no-print"
        actions={
          <>
            <a
              href={`/api/v1/exports/invoices.xlsx${statusFilter !== 'all' ? `?status=${encodeURIComponent(statusFilter)}` : ''}`}
              download
              className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
            >
              <IconFileSpreadsheet size={15} />
              {t('Export Excel')}
            </a>
            {canWrite && (
              <Button
                variant="primary"
                onClick={() => {
                  setError('');
                  setPartyId(selectableCustomers[0]?.id ?? '');
                  setCurrency(activeCompany?.currency ?? 'AZN');
                  setDueDate('');
                  setEqaimeNum('');
                  setContractNum('');
                  setContractDate('');
                  setLines([emptyDraftLine(defaultTaxRate)]);
                  setIdemKey(`inv-${crypto.randomUUID()}`);
                  setCreateOpen(true);
                }}
              >
                <IconPlus size={16} />
                {t('New Invoice')}
              </Button>
            )}
          </>
        }
      />

      {summaryQ.isError && (
        <Card className="no-print">
          <QueryError
            error={summaryQ.error}
            onRetry={() => void summaryQ.refetch()}
            retryLabel={t('Retry')}
          />
        </Card>
      )}

      {summaries.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 no-print">
          {summaries.map((s) => (
            <Card key={s.currency} className="p-4">
              <div className="flex items-center justify-between text-xs font-medium text-ink-muted">
                <span>Open Receivables ({s.currency})</span>
                <Badge tone={s.overdue_count > 0 ? 'danger' : 'primary'}>
                  {s.open_count} open
                </Badge>
              </div>
              <div className="mt-2 text-xl font-semibold text-ink tabular-nums">
                {formatMoney(s.total_due, s.currency)}
              </div>
              {s.overdue_count > 0 && (
                <div className="mt-1 text-xs text-danger tabular-nums">
                  {s.overdue_count} overdue · {formatMoney(s.overdue_due, s.currency)}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}

      <Card className="no-print">
        <div className="px-5 py-3.5 border-b border-border flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'draft', 'issued', 'partially_paid', 'paid'] as const).map((key) => (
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
                {key.replace('_', ' ')}
              </button>
            ))}
          </div>
        </div>

        {error && !createOpen && !payInvoice && (
          <div className="p-4">
            <Alert>{error}</Alert>
          </div>
        )}

        {invoicesQ.isError && (
          <QueryError
            error={invoicesQ.error}
            onRetry={() => void invoicesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !invoicesQ.isLoading && !invoicesQ.isError ? (
          <EmptyState
            title={t('No invoices yet')}
            description={t(
              'Create your first draft invoice to issue VAT documents, download PDFs, and export DVX e-Qaimə XML.',
            )}
            action={
              canWrite ? (
                <Button
                  variant="primary"
                  onClick={() => {
                    setError('');
                    setPartyId(selectableCustomers[0]?.id ?? '');
                    setCurrency(activeCompany?.currency ?? 'AZN');
                    setDueDate('');
                    setEqaimeNum('');
                    setContractNum('');
                    setContractDate('');
                    setLines([emptyDraftLine(defaultTaxRate)]);
                    setIdemKey(`inv-${crypto.randomUUID()}`);
                    setCreateOpen(true);
                  }}
                >
                  <IconPlus size={16} />
                  {t('New Invoice')}
                </Button>
              ) : undefined
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Invoice #</th>
                  <th className="px-4 py-2.5">Customer</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5">{t('e-Qaimə')}</th>
                  <th className="px-4 py-2.5 text-right">Total</th>
                  <th className="px-4 py-2.5 text-right">Due</th>
                  <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((inv) => {
                  const tone =
                    inv.status === 'paid'
                      ? 'success'
                      : inv.status === 'partially_paid'
                        ? 'warning'
                        : inv.status === 'issued'
                          ? 'primary'
                          : inv.status === 'void'
                            ? 'danger'
                            : 'neutral';
                  return (
                    <tr key={inv.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3">
                        <div className="font-medium tabular-nums text-ink">
                          {inv.invoice_number ?? 'Draft'}
                        </div>
                        {inv.doc_type === 'credit_note' && (
                          <span className="text-[11px] text-warning font-medium">Credit Note</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-ink-muted">
                        {partyNames.get(inv.party_id) ?? inv.party_id.slice(0, 8)}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={tone}>{inv.status.replace('_', ' ')}</Badge>
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={eqaimeStatusTone(inv.eqaime_status)}>
                          {inv.eqaime_status.replace('_', ' ')}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-right font-medium tabular-nums text-ink">
                        {formatMoney(inv.grand_total, inv.currency)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                        {formatMoney(inv.amount_due, inv.currency)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex gap-1.5">
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setEditEqaime(inv.eqaime_number ?? '');
                              setEditContract(inv.contract_number ?? '');
                              setViewInvoice(inv);
                            }}
                            title={t('Print')}
                          >
                            <IconPrinter size={14} />
                          </Button>
                          <a
                            href={`/api/v1/invoicing/invoices/${encodeURIComponent(inv.id)}/pdf`}
                            download
                            title={t('Download PDF')}
                            aria-label={t('Download PDF')}
                            className="inline-flex items-center justify-center h-8 px-2.5 rounded-md border border-transparent text-xs font-medium text-ink-muted hover:bg-surface-subtle hover:text-ink transition-colors"
                          >
                            <IconFileTypePdf size={14} />
                          </a>
                          {(inv.status === 'issued' ||
                            inv.status === 'partially_paid' ||
                            inv.status === 'paid') && (
                            <Button
                              size="sm"
                              variant="secondary"
                              disabled={exportEqaimeXml.isPending}
                              onClick={() => exportEqaimeXml.mutate(inv)}
                              title={t('Export e-Qaimə XML')}
                            >
                              <IconFileCode size={14} />
                              {t('Export e-Qaimə XML')}
                            </Button>
                          )}
                          {canWrite && inv.status === 'draft' && (
                            <>
                              <Button
                                size="sm"
                                variant="primary"
                                disabled={issueInvoice.isPending}
                                onClick={() => confirmAction.ask({ kind: 'issue', invoice: inv })}
                              >
                                <IconCheck size={14} />
                                {t('Issue')}
                              </Button>
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={voidInvoice.isPending}
                                onClick={() => confirmAction.ask({ kind: 'void', invoice: inv })}
                                title={t('Void Invoice')}
                              >
                                <IconBan size={14} />
                              </Button>
                            </>
                          )}
                          {canWrite &&
                            inv.doc_type === 'invoice' &&
                            (inv.status === 'issued' ||
                              inv.status === 'partially_paid' ||
                              inv.status === 'paid') && (
                              <Button
                                size="sm"
                                disabled={creditNote.isPending}
                                onClick={() =>
                                  confirmAction.ask({ kind: 'credit_note', invoice: inv })
                                }
                                title={t('Issue Credit Note')}
                              >
                                <IconReceiptRefund size={14} />
                                {t('Credit Note')}
                              </Button>
                            )}
                          {canPay &&
                            inv.doc_type === 'invoice' &&
                            (inv.status === 'issued' || inv.status === 'partially_paid') && (
                              <Button
                                size="sm"
                                variant="primary"
                                onClick={() => {
                                  setError('');
                                  setPayAmount(toFixedDecimal(inv.amount_due, 2));
                                  setPayRef('');
                                  setPayIdemKey(`pay-${crypto.randomUUID()}`);
                                  setPayInvoice(inv);
                                }}
                              >
                                <IconCash size={14} />
                                {t('Record Payment')}
                              </Button>
                            )}
                        </div>
                      </td>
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

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title={t('New Invoice')} size="lg">
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createInvoice.mutate();
          }}
          className="space-y-4"
        >
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-3 gap-3">
            <Field label={t('Customer')} required>
              <Select required value={partyId} onChange={(e) => setPartyId(e.target.value)}>
                {selectableCustomers.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={t('Currency')} required>
              <Input
                required
                maxLength={3}
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
              />
            </Field>
            <Field label="Due date">
              <Input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
            </Field>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Field label={t('E-qaimə №')}>
              <Input
                placeholder="EQ-2026-..."
                value={eqaimeNum}
                onChange={(e) => setEqaimeNum(e.target.value)}
              />
            </Field>
            <Field label={t('Contract №')}>
              <Input
                placeholder="MÜQ-2026-01"
                value={contractNum}
                onChange={(e) => setContractNum(e.target.value)}
              />
            </Field>
            <Field label={t('Contract Date')}>
              <Input
                type="date"
                value={contractDate}
                onChange={(e) => setContractDate(e.target.value)}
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
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setCreateOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createInvoice.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={payInvoice !== null}
        onClose={() => setPayInvoice(null)}
        title={`Record Payment · ${payInvoice?.invoice_number ?? ''}`}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            recordPayment.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-2 gap-3">
            <Field label={`Amount (${payInvoice?.currency ?? ''})`} required>
              <Input
                required
                className="tabular-nums"
                value={payAmount}
                onChange={(e) => setPayAmount(e.target.value)}
              />
            </Field>
            <Field label="Payment date" required>
              <Input
                type="date"
                required
                value={payDate}
                onChange={(e) => setPayDate(e.target.value)}
              />
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Method">
              <Select
                value={payMethod}
                onChange={(e) =>
                  setPayMethod(e.target.value as 'bank_transfer' | 'cash' | 'card' | 'other')
                }
              >
                <option value="bank_transfer">Bank transfer</option>
                <option value="cash">Cash</option>
                <option value="card">Card</option>
                <option value="other">Other</option>
              </Select>
            </Field>
            <Field label="Reference">
              <Input value={payRef} onChange={(e) => setPayRef(e.target.value)} />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setPayInvoice(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={recordPayment.isPending}>
              {t('Save')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={viewInvoice !== null}
        onClose={() => setViewInvoice(null)}
        title={
          viewInvoice?.doc_type === 'credit_note'
            ? `${t('Credit Note')} · ${viewInvoice.invoice_number ?? t('Draft')}`
            : `${t('Invoice')} · ${viewInvoice?.invoice_number ?? t('Draft')}`
        }
        size="xl"
      >
        {viewInvoice && (() => {
          const seller = companyById.get(viewInvoice.company_id);
          const buyer = partyById.get(viewInvoice.party_id);
          const paymentList = viewInvoice.payments ?? [];
          return (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3 no-print">
              <StatusBar
                steps={[
                  { id: 'draft', label: t('Draft') },
                  { id: 'issued', label: t('Issued') },
                  { id: 'partially_paid', label: t('Partially Paid') },
                  { id: 'paid', label: t('Paid') },
                ]}
                current={viewInvoice.status}
              />
              <div className="flex flex-wrap items-center gap-2">
                <SmartButton
                  icon={<IconCash size={16} />}
                  value={`${paymentList.length} · ${formatMoney(viewInvoice.amount_paid, viewInvoice.currency)}`}
                  label={t('Payments')}
                  onClick={
                    canPay &&
                    viewInvoice.doc_type === 'invoice' &&
                    (viewInvoice.status === 'issued' || viewInvoice.status === 'partially_paid')
                      ? () => {
                          setError('');
                          setPayAmount(toFixedDecimal(viewInvoice.amount_due, 2));
                          setPayRef('');
                          setPayIdemKey(`pay-${crypto.randomUUID()}`);
                          setPayInvoice(viewInvoice);
                          setViewInvoice(null);
                        }
                      : undefined
                  }
                />
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs text-ink-muted border-b border-border pb-3">
              <div>
                <div className="uppercase text-[10px] font-semibold tracking-wider text-ink-subtle mb-1">
                  {t('Seller')}
                </div>
                <div className="font-semibold text-ink text-sm">
                  {seller?.name ?? 'CoreBase Company'}
                </div>
                {seller?.tax_id && <div className="font-mono">VÖEN: {seller.tax_id}</div>}
                {seller?.legal_address && <div>{seller.legal_address}</div>}
                {seller?.bank_name && <div>{seller.bank_name}</div>}
                {seller?.iban && <div className="font-mono">IBAN: {seller.iban}</div>}
                {seller?.swift && <div className="font-mono">SWIFT: {seller.swift}</div>}
              </div>
              <div className="sm:text-right">
                <div className="uppercase text-[10px] font-semibold tracking-wider text-ink-subtle mb-1">
                  {t('Buyer')}
                </div>
                <div className="font-semibold text-ink text-sm">
                  {buyer?.name ?? partyNames.get(viewInvoice.party_id) ?? viewInvoice.party_id}
                </div>
                {buyer?.tax_id && <div className="font-mono">VÖEN: {buyer.tax_id}</div>}
                {buyer?.legal_address && <div>{buyer.legal_address}</div>}
                {buyer?.iban && <div className="font-mono">IBAN: {buyer.iban}</div>}
                <div className="mt-1.5 flex sm:justify-end items-center gap-2">
                  {viewInvoice.issue_date && <span>Issued: {viewInvoice.issue_date}</span>}
                  {viewInvoice.due_date && <span>Due: {viewInvoice.due_date}</span>}
                  <Badge tone="primary">{viewInvoice.status.replace('_', ' ')}</Badge>
                  <Badge tone={eqaimeStatusTone(viewInvoice.eqaime_status)}>
                    e-Qaimə: {viewInvoice.eqaime_status.replace('_', ' ')}
                  </Badge>
                </div>
                {(viewInvoice.eqaime_number || viewInvoice.contract_number) && (
                  <div className="mt-1 flex flex-wrap sm:justify-end gap-x-3 text-ink">
                    {viewInvoice.eqaime_number && (
                      <span className="font-mono">
                        <strong>E-qaimə №:</strong> {viewInvoice.eqaime_number}
                      </span>
                    )}
                    {viewInvoice.contract_number && (
                      <span className="font-mono">
                        <strong>Müqavilə №:</strong> {viewInvoice.contract_number}
                        {viewInvoice.contract_date ? ` (${viewInvoice.contract_date})` : ''}
                      </span>
                    )}
                  </div>
                )}
              </div>
            </div>

            <table className="w-full text-left border-collapse text-xs border border-border">
              <thead>
                <tr className="bg-surface-subtle border-b border-border text-ink-muted">
                  <th className="px-2.5 py-2">{t('Description')}</th>
                  <th className="px-2.5 py-2 text-right">{t('Quantity')}</th>
                  <th className="px-2.5 py-2 text-right">{t('Price')}</th>
                  <th className="px-2.5 py-2 text-right">{t('Total')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {(viewInvoice.lines ?? []).map((ln) => (
                  <tr key={ln.id}>
                    <td className="px-2.5 py-2 text-ink">{ln.description}</td>
                    <td className="px-2.5 py-2 text-right tabular-nums">{ln.quantity}</td>
                    <td className="px-2.5 py-2 text-right tabular-nums">
                      {formatMoney(ln.unit_price, viewInvoice.currency)}
                    </td>
                    <td className="px-2.5 py-2 text-right tabular-nums font-medium">
                      {formatMoney(ln.line_total, viewInvoice.currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="flex justify-end">
              <div className="w-56 space-y-1 text-xs tabular-nums">
                <div className="flex justify-between text-ink-muted">
                  <span>{t('Subtotal')}</span>
                  <span>{formatMoney(viewInvoice.subtotal, viewInvoice.currency)}</span>
                </div>
                <div className="flex justify-between text-ink-muted">
                  <span>{t('Tax')}</span>
                  <span>{formatMoney(viewInvoice.tax_total, viewInvoice.currency)}</span>
                </div>
                <div className="flex justify-between font-semibold text-ink text-sm pt-1 border-t border-border">
                  <span>{t('Total')}</span>
                  <span>{formatMoney(viewInvoice.grand_total, viewInvoice.currency)}</span>
                </div>
                <div className="flex justify-between text-ink-muted">
                  <span>{t('Balance Due')}</span>
                  <span>{formatMoney(viewInvoice.amount_due, viewInvoice.currency)}</span>
                </div>
              </div>
            </div>

            {canWrite && viewInvoice.status !== 'void' && (
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 items-end border-t border-border pt-3 no-print">
                <Field label={t('E-qaimə №')}>
                  <Input
                    className="h-8 text-xs font-mono"
                    value={editEqaime}
                    onChange={(e) => setEditEqaime(e.target.value)}
                  />
                </Field>
                <Field label={t('Contract №')}>
                  <Input
                    className="h-8 text-xs font-mono"
                    value={editContract}
                    onChange={(e) => setEditContract(e.target.value)}
                  />
                </Field>
                <Button
                  size="sm"
                  disabled={saveFiscalRef.isPending}
                  onClick={() => saveFiscalRef.mutate()}
                >
                  {t('Save')}
                </Button>
              </div>
            )}

            {paymentList.length > 0 && (
              <div className="border-t border-border pt-3 space-y-1.5 no-print">
                <div className="text-xs font-semibold text-ink">
                  {t('Payments')} ({paymentList.length})
                </div>
                <div className="divide-y divide-border rounded-md border border-border text-xs">
                  {paymentList.map((p) => (
                    <div key={p.id} className="px-3 py-1.5 flex items-center justify-between gap-2">
                      <span className="tabular-nums text-ink-muted">
                        {p.payment_date} · {p.method.replace('_', ' ')}
                        {p.reference ? ` · ${p.reference}` : ''}
                      </span>
                      <span className="font-medium tabular-nums text-success">
                        {formatMoney(p.amount, p.currency)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <DocumentChatter
              resourceType="invoice"
              resourceId={viewInvoice.id}
              permissions={permissions}
              canWrite={canWrite}
            />

            <div className="flex justify-end gap-2 pt-3 border-t border-border no-print">
              <Button onClick={() => setViewInvoice(null)}>{t('Cancel')}</Button>
              {(viewInvoice.status === 'issued' ||
                viewInvoice.status === 'partially_paid' ||
                viewInvoice.status === 'paid') && (
                <Button
                  disabled={exportEqaimeXml.isPending}
                  onClick={() => exportEqaimeXml.mutate(viewInvoice)}
                >
                  <IconFileCode size={15} />
                  {t('Export e-Qaimə XML')}
                </Button>
              )}
              <a
                href={`/api/v1/invoicing/invoices/${encodeURIComponent(viewInvoice.id)}/pdf`}
                download
                className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-md border border-border bg-surface text-sm font-medium text-ink hover:bg-surface-subtle transition-colors shadow-2xs"
              >
                <IconFileTypePdf size={15} />
                {t('Download PDF')}
              </a>
              <Button variant="primary" onClick={() => window.print()}>
                <IconPrinter size={15} />
                {t('Print')}
              </Button>
            </div>
          </div>
          );
        })()}
      </Modal>

      <ConfirmDialog
        open={confirmAction.target !== null}
        title={
          confirmAction.target?.kind === 'issue'
            ? t('Issue Invoice')
            : confirmAction.target?.kind === 'credit_note'
              ? t('Issue Credit Note')
              : t('Void Invoice')
        }
        message={
          <>
            {confirmAction.target?.kind === 'issue'
              ? t(
                  'Are you sure you want to issue this invoice? Once issued, it receives a sequential number and can no longer be edited.',
                )
              : confirmAction.target?.kind === 'credit_note'
                ? t(
                    'Are you sure you want to issue a credit note for this invoice? This action cannot be undone.',
                  )
                : t('Are you sure you want to void this invoice? This action cannot be undone.')}
            {confirmAction.target && (
              <span className="block mt-1 font-medium text-ink">
                {confirmAction.target.invoice.invoice_number ?? t('Draft')} ·{' '}
                {formatMoney(
                  confirmAction.target.invoice.grand_total,
                  confirmAction.target.invoice.currency,
                )}
              </span>
            )}
          </>
        }
        confirmLabel={
          confirmAction.target?.kind === 'issue'
            ? t('Issue')
            : confirmAction.target?.kind === 'credit_note'
              ? t('Issue Credit Note')
              : t('Void Invoice')
        }
        variant={confirmAction.target?.kind === 'issue' ? 'primary' : 'danger'}
        loading={issueInvoice.isPending || voidInvoice.isPending || creditNote.isPending}
        onCancel={confirmAction.close}
        onConfirm={() => {
          const pending = confirmAction.target;
          if (!pending) return;
          if (pending.kind === 'issue') issueInvoice.mutate(pending.invoice.id);
          else if (pending.kind === 'credit_note') creditNote.mutate(pending.invoice.id);
          else voidInvoice.mutate(pending.invoice.id);
        }}
      />
    </div>
  );
}
