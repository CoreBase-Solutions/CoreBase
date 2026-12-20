import { IconCheck, IconUpload } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { ChangeEvent } from 'react';
import { api, extractErrorMessage, postMultipart } from '../../api/client';
import { usePartiesLookup } from '../../api/queries';
import type { components } from '../../api/schema';
import { formatMoney } from '../../components/money';
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  Modal,
  PageHeader,
  Pagination,
  QueryError,
} from '../../components/ui';
import { useT } from '../../i18n';

type BankStatementMatchOut = components['schemas']['BankStatementMatchOut'];
const PAGE_SIZE = 25;

export function PaymentsPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const canPay = permissions.includes('invoicing.payment.write');
  const [method, setMethod] = useState<'all' | 'bank_transfer' | 'cash' | 'card' | 'other'>('all');
  const [offset, setOffset] = useState(0);
  const [bankModal, setBankModal] = useState(false);
  const [matches, setMatches] = useState<BankStatementMatchOut[]>([]);
  const [recordedRows, setRecordedRows] = useState<Record<number, boolean>>({});
  const [bankError, setBankError] = useState('');

  const listQ = useQuery({
    queryKey: ['invoicing', 'payments-ledger', method, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/invoicing/payments', {
        params: {
          query: {
            method: method === 'all' ? undefined : method,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));

  const previewBank = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append('file', file);
      return await postMultipart<BankStatementMatchOut[]>(
        '/api/v1/invoicing/bank-statement-preview',
        fd,
      );
    },
    onSuccess: (rows) => {
      setBankError('');
      setMatches(rows);
      setRecordedRows({});
    },
    onError: (err) => setBankError(extractErrorMessage(err)),
  });

  const recordMatched = useMutation({
    mutationFn: async (row: BankStatementMatchOut) => {
      if (!row.matched_invoice_id) throw new Error('No matched invoice.');
      const { error } = await api.POST('/api/v1/invoicing/invoices/{invoice_id}/payments', {
        params: { path: { invoice_id: row.matched_invoice_id } },
        body: {
          payment_date: row.transaction_date.slice(0, 10),
          amount: row.amount,
          method: 'bank_transfer',
          reference: row.reference.slice(0, 120) || null,
          idempotency_key: `bank-${row.matched_invoice_id}-${row.row_number}-${row.amount}`,
        },
      });
      if (error) throw error;
      return row.row_number;
    },
    onSuccess: (rowNumber) => {
      setRecordedRows((prev) => ({ ...prev, [rowNumber]: true }));
      qc.invalidateQueries({ queryKey: ['invoicing'] });
    },
    onError: (err) => setBankError(extractErrorMessage(err)),
  });

  function onBankFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (file) {
      previewBank.mutate(file);
      e.target.value = '';
    }
  }

  const partyNames = new Map((partiesQ.data ?? []).map((p) => [p.id, p.name]));
  const items = listQ.data?.items ?? [];
  const total = listQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        pretitle={t('Invoicing')}
        title={t('Payments')}
        actions={
          canPay && (
            <Button
              onClick={() => {
                setBankError('');
                setMatches([]);
                setRecordedRows({});
                setBankModal(true);
              }}
            >
              <IconUpload size={15} />
              {t('Import Bank Statement (CSV)')}
            </Button>
          )
        }
      />

      <Card>
        <div className="px-5 py-3.5 border-b border-border">
          <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'bank_transfer', 'cash', 'card', 'other'] as const).map((k) => (
              <button
                key={k}
                type="button"
                onClick={() => {
                  setMethod(k);
                  setOffset(0);
                }}
                className={`px-3 h-8 font-medium capitalize cursor-pointer ${
                  method === k
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                {k.replace('_', ' ')}
              </button>
            ))}
          </div>
        </div>

        {listQ.isError && (
          <QueryError
            error={listQ.error}
            onRetry={() => void listQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !listQ.isLoading && !listQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">Date</th>
                  <th className="px-4 py-2.5">Invoice #</th>
                  <th className="px-4 py-2.5">Customer</th>
                  <th className="px-4 py-2.5">Method</th>
                  <th className="px-4 py-2.5">Reference</th>
                  <th className="px-5 py-2.5 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((p) => (
                  <tr key={p.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 tabular-nums text-ink-muted">{p.payment_date}</td>
                    <td className="px-4 py-3 font-mono text-xs text-ink">
                      {p.invoice_number ?? p.invoice_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3 text-ink-muted">
                      {partyNames.get(p.party_id) ?? p.party_id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge>{p.method.replace('_', ' ')}</Badge>
                    </td>
                    <td className="px-4 py-3 text-ink-muted">{p.reference ?? '—'}</td>
                    <td className="px-5 py-3 text-right font-medium tabular-nums text-success">
                      {formatMoney(p.amount, p.currency)}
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
        open={bankModal}
        onClose={() => setBankModal(false)}
        title={t('Import Bank Statement (CSV)')}
      >
        <div className="space-y-4">
          <p className="text-xs text-ink-muted">
            Upload an ABB, Kapital Bank, or PASHA Bank CSV export (columns: <code>tarix</code>,{' '}
            <code>qarşı_tərəf</code>, <code>təyinat</code>, <code>məbləğ</code>,{' '}
            <code>valyuta</code>). CoreBase matches rows automatically against open invoices and
            E-qaimə numbers.
          </p>
          <div>
            <label className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle cursor-pointer">
              <IconUpload size={14} />
              <span>{previewBank.isPending ? 'Matching…' : `${t('Choose File')} (.csv)`}</span>
              <input type="file" accept=".csv,text/csv" className="hidden" onChange={onBankFile} />
            </label>
          </div>
          {bankError && <Alert>{bankError}</Alert>}
          {matches.length > 0 && (
            <div className="overflow-x-auto border border-border rounded-md max-h-80">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="bg-surface-subtle border-b border-border text-ink-muted">
                    <th className="px-3 py-2">Date</th>
                    <th className="px-3 py-2">Reference</th>
                    <th className="px-3 py-2 text-right">Amount</th>
                    <th className="px-3 py-2">Match</th>
                    <th className="px-3 py-2 text-right">{t('Actions')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {matches.map((m) => (
                    <tr key={m.row_number}>
                      <td className="px-3 py-2 tabular-nums whitespace-nowrap">
                        {m.transaction_date}
                      </td>
                      <td className="px-3 py-2 text-ink max-w-[180px] truncate" title={m.reference}>
                        {m.reference || m.counterparty || '—'}
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums font-medium whitespace-nowrap">
                        {formatMoney(m.amount, m.currency)}
                      </td>
                      <td className="px-3 py-2">
                        {m.matched_invoice_number ? (
                          <div>
                            <Badge tone={m.match_confidence === 'high' ? 'success' : 'warning'}>
                              {m.matched_invoice_number}
                            </Badge>
                            <div className="text-[10px] text-ink-muted">{m.match_reason}</div>
                          </div>
                        ) : (
                          <Badge>Unmatched</Badge>
                        )}
                      </td>
                      <td className="px-3 py-2 text-right">
                        {m.matched_invoice_id &&
                          (recordedRows[m.row_number] ? (
                            <Badge tone="success">Recorded</Badge>
                          ) : (
                            <Button
                              size="sm"
                              variant="primary"
                              disabled={recordMatched.isPending}
                              onClick={() => recordMatched.mutate(m)}
                            >
                              <IconCheck size={13} />
                              Record
                            </Button>
                          ))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
