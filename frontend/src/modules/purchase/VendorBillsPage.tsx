import { IconCash, IconCheck, IconPaperclip, IconUpload } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage, postMultipart } from '../../api/client';
import { usePartiesLookup } from '../../api/queries';
import type { components } from '../../api/schema';
import { AttachmentsPanel } from '../../components/AttachmentsPanel';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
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

type VendorBillOut = components['schemas']['VendorBillOut'];
const PAGE_SIZE = 20;

export function VendorBillsPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();
  const canWrite = permissions.includes('purchase.bill.write');
  const canPay = permissions.includes('purchase.payment.write');

  const [statusFilter, setStatusFilter] = useState<'all' | 'draft' | 'posted' | 'partially_paid' | 'paid'>('all');
  const [offset, setOffset] = useState(0);
  const [payBill, setPayBill] = useState<VendorBillOut | null>(null);
  const [attachBill, setAttachBill] = useState<VendorBillOut | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [xmlFile, setXmlFile] = useState<File | null>(null);
  const [error, setError] = useState('');
  const confirmPost = useConfirm<VendorBillOut>();

  const [payAmount, setPayAmount] = useState('');
  const [payVatDeposit, setPayVatDeposit] = useState('');
  const [payDate, setPayDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [payMethod, setPayMethod] = useState<'bank_transfer' | 'cash' | 'card' | 'other'>('bank_transfer');
  const [payIdemKey, setPayIdemKey] = useState('');

  const billsQ = useQuery({
    queryKey: ['purchase', 'bills', statusFilter, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/purchase/bills', {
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

  const postBill = useMutation({
    mutationFn: async (billId: string) => {
      const { data, error: err } = await api.POST('/api/v1/purchase/bills/{bill_id}/post', {
        params: { path: { bill_id: billId } },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      void qc.invalidateQueries({ queryKey: ['purchase', 'bills'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmPost.close(),
  });

  const recordPay = useMutation({
    mutationFn: async () => {
      if (!payBill) throw new Error('Select a bill.');
      const { data, error: err } = await api.POST('/api/v1/purchase/bills/{bill_id}/payments', {
        params: { path: { bill_id: payBill.id } },
        body: {
          payment_date: payDate,
          amount: payAmount.trim(),
          vat_deposit_amount: payVatDeposit.trim() || '0',
          method: payMethod,
          idempotency_key: payIdemKey,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['purchase', 'bills'] });
      setPayBill(null);
      toast.success(t('Supplier payment recorded.'));
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const importEqaimeXml = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error(t('Select a legal company first.'));
      if (!xmlFile) throw new Error(t('Choose an e-Qaimə XML file.'));
      const fd = new FormData();
      fd.append('file', xmlFile);
      return postMultipart<VendorBillOut>(
        `/api/v1/purchase/bills/import-eqaime-xml?company_id=${encodeURIComponent(activeCompanyId)}`,
        fd,
      );
    },
    onSuccess: (created) => {
      void qc.invalidateQueries({ queryKey: ['purchase', 'bills'] });
      setImportOpen(false);
      setXmlFile(null);
      toast.success(
        `${t('e-Qaimə XML imported as draft bill')} (${formatMoney(created.grand_total, created.currency)}).`,
      );
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const partyNames = new Map((partiesQ.data ?? []).map((p) => [p.id, p.name]));
  const items = billsQ.data?.items ?? [];
  const total = billsQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        pretitle={t('Purchase')}
        title={t('Vendor Bills')}
        actions={
          canWrite && activeCompanyId ? (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setXmlFile(null);
                setImportOpen(true);
              }}
            >
              <IconUpload size={15} />
              {t('Import e-Qaimə XML')}
            </Button>
          ) : undefined
        }
      />

      <Card>
        <div className="px-5 py-3.5 border-b border-border">
          <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'draft', 'posted', 'partially_paid', 'paid'] as const).map((key) => (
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

        {error && !payBill && (
          <div className="p-4">
            <Alert>{error}</Alert>
          </div>
        )}

        {billsQ.isError && (
          <QueryError
            error={billsQ.error}
            onRetry={() => void billsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !billsQ.isLoading && !billsQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Bill #</th>
                  <th className="px-4 py-2.5">Vendor</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5 text-right">Total</th>
                  <th className="px-4 py-2.5 text-right">Due</th>
                  <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((b) => (
                  <tr key={b.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-medium tabular-nums text-ink">
                      <div>{b.bill_number ?? 'Draft'}</div>
                      {b.eqaime_number && (
                        <div className="font-mono text-[11px] text-ink-muted">
                          e-Qaimə: {b.eqaime_number}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-ink-muted">
                      {partyNames.get(b.party_id) ?? b.party_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge
                        tone={
                          b.status === 'paid'
                            ? 'success'
                            : b.status === 'partially_paid'
                              ? 'warning'
                              : b.status === 'posted'
                                ? 'primary'
                                : 'neutral'
                        }
                      >
                        {b.status.replace('_', ' ')}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-right font-medium tabular-nums text-ink">
                      {formatMoney(b.grand_total, b.currency)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                      {formatMoney(b.amount_due, b.currency)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex gap-1.5">
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => setAttachBill(b)}
                          title={t('Attachments')}
                        >
                          <IconPaperclip size={14} />
                        </Button>
                        {canWrite && b.status === 'draft' && (
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={postBill.isPending}
                            onClick={() => confirmPost.ask(b)}
                          >
                            <IconCheck size={14} />
                            {t('Post')}
                          </Button>
                        )}
                        {canPay && (b.status === 'posted' || b.status === 'partially_paid') && (
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={recordPay.isPending}
                            onClick={() => {
                              setError('');
                              setPayAmount(toFixedDecimal(b.amount_due, 2));
                              setPayVatDeposit('');
                              setPayIdemKey(`ppay-${crypto.randomUUID()}`);
                              setPayBill(b);
                            }}
                          >
                            <IconCash size={14} />
                            {t('Pay')}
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

      <Modal
        open={payBill !== null}
        onClose={() => setPayBill(null)}
        title={`Pay Vendor Bill · ${payBill?.bill_number ?? ''}`}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            recordPay.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-2 gap-3">
            <Field label={`Amount (${payBill?.currency ?? ''})`} required>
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
            <Field label={t('VAT Deposit Amount (Art. 175)')}>
              <Input
                className="tabular-nums"
                placeholder="0.00"
                value={payVatDeposit}
                onChange={(e) => setPayVatDeposit(e.target.value)}
              />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setPayBill(null)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={recordPay.isPending}>
              {t('Save')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        title={t('Import e-Qaimə XML')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            importEqaimeXml.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Vendor e-Qaimə XML File')} required>
            <input
              type="file"
              accept=".xml,application/xml,text/xml"
              required
              onChange={(e) => setXmlFile(e.target.files?.[0] ?? null)}
              className="block w-full text-xs text-ink file:mr-3 file:py-1.5 file:px-3 file:rounded-md file:border file:border-border file:bg-surface-subtle file:text-xs file:font-medium file:text-ink hover:file:bg-surface cursor-pointer"
            />
          </Field>
          <p className="text-xs text-ink-muted">
            {t('Creates a draft Vendor Bill directly from an incoming DVX e-Qaimə XML file.')}
          </p>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setImportOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={importEqaimeXml.isPending}>
              <IconUpload size={14} />
              {importEqaimeXml.isPending ? t('Importing…') : t('Import')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={attachBill !== null}
        onClose={() => setAttachBill(null)}
        title={`${t('Attachments')} · ${attachBill?.bill_number ?? 'Vendor Bill'}`}
      >
        {attachBill && (
          <AttachmentsPanel
            resourceType="purchase_bill"
            resourceId={attachBill.id}
            canWrite={canWrite}
          />
        )}
      </Modal>

      <ConfirmDialog
        open={confirmPost.target !== null}
        title={t('Post Vendor Bill')}
        message={
          <>
            {t('Are you sure you want to post this vendor bill? Once posted, it cannot be edited.')}
            {confirmPost.target && (
              <span className="block mt-1 font-medium text-ink">
                {confirmPost.target.bill_number ?? t('Draft')} ·{' '}
                {formatMoney(confirmPost.target.grand_total, confirmPost.target.currency)}
              </span>
            )}
          </>
        }
        confirmLabel={t('Post')}
        variant="primary"
        loading={postBill.isPending}
        onCancel={confirmPost.close}
        onConfirm={() => {
          if (confirmPost.target) postBill.mutate(confirmPost.target.id);
        }}
      />
    </div>
  );
}
