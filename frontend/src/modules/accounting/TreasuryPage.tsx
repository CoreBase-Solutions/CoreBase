import {
  IconAlertTriangle,
  IconBan,
  IconBriefcase,
  IconBuildingBank,
  IconCash,
  IconCheck,
  IconFileTypePdf,
  IconLink,
  IconListDetails,
  IconPlus,
  IconSend,
  IconUpload,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage, postMultipart } from '../../api/client';
import { usePartiesLookup } from '../../api/queries';
import type { components } from '../../api/schema';
import { formatMoney } from '../../components/money';
import { useToast } from '../../components/ToastProvider';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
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

type CashVoucherOut = components['schemas']['CashVoucherOut'];
type BankStatementImportOut = components['schemas']['BankStatementImportOut'];
type BankTransactionOut = components['schemas']['BankTransactionOut'];
type ExpenseAdvanceOut = components['schemas']['ExpenseAdvanceOut'];
type ExpenseCategory = components['schemas']['ExpenseItemCreate']['category'];
type BankFormat = 'generic' | 'kapital' | 'pasha' | 'abb' | 'access' | 'respublika';

const PAGE_SIZE = 20;

const BANK_FORMATS: Array<{ value: BankFormat; label: string }> = [
  { value: 'generic', label: 'Generic CSV' },
  { value: 'kapital', label: 'Kapital Bank' },
  { value: 'pasha', label: 'PASHA Bank' },
  { value: 'abb', label: 'ABB (IBAR)' },
  { value: 'access', label: 'AccessBank' },
  { value: 'respublika', label: 'Bank Respublika' },
];

const EXPENSE_CATEGORIES: ExpenseCategory[] = [
  'per_diem',
  'hotel',
  'transport',
  'fuel',
  'meals',
  'office',
  'other',
];

function previewAzPerDiem(destination: string, isForeign: boolean): number {
  if (isForeign) return 150;
  const dest = destination.trim().toLowerCase();
  if (dest.includes('baku') || dest.includes('bakı') || dest.includes('baki')) return 125;
  return 95;
}

export function TreasuryPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const [activeTab, setActiveTab] = useState<'cashbook' | 'bank' | 'expenses'>('cashbook');

  const canSetup = permissions.includes('accounting.setup.write');
  const canDraft = permissions.includes('accounting.entry.draft');
  const canPost = permissions.includes('accounting.entry.post');

  return (
    <div className="space-y-5">
      <PageHeader pretitle={t('Accounting')} title={t('Treasury & Cash')} />

      <div className="inline-flex flex-wrap rounded-md border border-border bg-surface p-1 gap-1">
        {(
          [
            { id: 'cashbook', label: t('Cashbook (Kassa)'), icon: <IconCash size={15} /> },
            { id: 'bank', label: t('Bank-Client'), icon: <IconBuildingBank size={15} /> },
            { id: 'expenses', label: t('Expenses & Business Trips'), icon: <IconBriefcase size={15} /> },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id)}
            className={`inline-flex items-center gap-1.5 px-3.5 h-8 rounded text-xs font-medium transition-colors cursor-pointer ${
              activeTab === tab.id
                ? 'bg-primary text-white shadow-2xs'
                : 'text-ink-muted hover:text-ink hover:bg-surface-subtle'
            }`}
          >
            {tab.icon}
            {tab.label}
          </button>
        ))}
      </div>

      {!activeCompanyId ? (
        <Card>
          <EmptyState
            title={t('No company selected')}
            description={t('Select a legal company from the top bar to manage treasury operations.')}
          />
        </Card>
      ) : activeTab === 'cashbook' ? (
        <CashbookTab
          activeCompanyId={activeCompanyId}
          permissions={permissions}
          canSetup={canSetup}
          canDraft={canDraft}
        />
      ) : activeTab === 'bank' ? (
        <BankClientTab
          activeCompanyId={activeCompanyId}
          permissions={permissions}
          canSetup={canSetup}
          canDraft={canDraft}
        />
      ) : (
        <ExpensesTab
          activeCompanyId={activeCompanyId}
          permissions={permissions}
          canDraft={canDraft}
          canPost={canPost}
        />
      )}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 1: Cashbook (Kassa)                                                    */
/* -------------------------------------------------------------------------- */

function CashbookTab({
  activeCompanyId,
  permissions,
  canSetup,
  canDraft,
}: {
  activeCompanyId: string;
  permissions: string[];
  canSetup: boolean;
  canDraft: boolean;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const [selectedRegisterId, setSelectedRegisterId] = useState<string>('');
  const [offset, setOffset] = useState(0);
  const [registerModalOpen, setRegisterModalOpen] = useState(false);
  const [voucherModalOpen, setVoucherModalOpen] = useState(false);
  const [formError, setFormError] = useState('');
  const [limitWarningVoucher, setLimitWarningVoucher] = useState<CashVoucherOut | null>(null);

  // New register state
  const [regCode, setRegCode] = useState('');
  const [regName, setRegName] = useState('');
  const [regCurrency, setRegCurrency] = useState('AZN');
  const [regLimit, setRegLimit] = useState('15000');

  // New voucher state
  const [vRegisterId, setVRegisterId] = useState('');
  const [vType, setVType] = useState<'in' | 'out'>('in');
  const [vDate, setVDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [vPartyId, setVPartyId] = useState('');
  const [vCounterparty, setVCounterparty] = useState('');
  const [vPersonDoc, setVPersonDoc] = useState('');
  const [vBasis, setVBasis] = useState('');
  const [vAmount, setVAmount] = useState('');

  const registersQ = useQuery({
    queryKey: ['cash', 'registers', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/cash/registers', {
        params: { query: { company_id: activeCompanyId } },
      });
      if (error) throw error;
      return data;
    },
  });

  const vouchersQ = useQuery({
    queryKey: ['cash', 'vouchers', activeCompanyId, selectedRegisterId, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/cash/vouchers', {
        params: {
          query: {
            company_id: activeCompanyId,
            register_id: selectedRegisterId || undefined,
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

  const createRegister = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/cash/registers', {
        body: {
          company_id: activeCompanyId,
          code: regCode.trim().toUpperCase(),
          name: regName.trim(),
          currency: regCurrency.trim().toUpperCase() || 'AZN',
          monthly_cash_limit: regLimit.trim() || '15000',
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['cash'] });
      setRegisterModalOpen(false);
      toast.success(t('Cash register created.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const createVoucher = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/cash/vouchers', {
        body: {
          register_id: vRegisterId,
          voucher_type: vType,
          voucher_date: vDate,
          party_id: vPartyId || null,
          counterparty_name: vCounterparty.trim(),
          person_id_doc: vPersonDoc.trim() || null,
          basis: vBasis.trim(),
          amount: vAmount.trim(),
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (created) => {
      void qc.invalidateQueries({ queryKey: ['cash'] });
      setVoucherModalOpen(false);
      if (created.cash_limit_warning) {
        setLimitWarningVoucher(created);
        toast.error(t('Monthly cashless-law cash-out limit exceeded!'));
      } else {
        toast.success(t('Cash voucher recorded.'));
      }
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const registers = registersQ.data ?? [];
  const registerById = new Map(registers.map((r) => [r.id, r]));
  const vouchers = vouchersQ.data?.items ?? [];
  const total = vouchersQ.data?.total ?? 0;
  const parties = partiesQ.data ?? [];

  return (
    <div className="space-y-5">
      {limitWarningVoucher && (
        <Alert tone="warning">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-start gap-2">
              <IconAlertTriangle size={18} className="shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold">{t('Cashless Law Limit Warning')}</div>
                <div className="text-xs mt-0.5">
                  {t('Voucher')} <span className="font-mono">{limitWarningVoucher.voucher_number}</span>{' '}
                  {t('exceeded the monthly cash-out limit (AZ Law on Cashless Settlements).')}{' '}
                  {limitWarningVoucher.monthly_cash_out_total && (
                    <span className="font-semibold tabular-nums">
                      {t('Monthly Cash-Out Total')}:{' '}
                      {formatMoney(limitWarningVoucher.monthly_cash_out_total, limitWarningVoucher.currency)}
                    </span>
                  )}
                </div>
              </div>
            </div>
            <Button size="sm" variant="secondary" onClick={() => setLimitWarningVoucher(null)}>
              {t('Dismiss')}
            </Button>
          </div>
        </Alert>
      )}

      <Card>
        <CardHeader
          title={t('Cash Registers')}
          subtitle={t('AZ cash registers with monthly cash-out limit tracking (15,000 / 30,000 AZN).')}
          action={
            canSetup && (
              <Button
                size="sm"
                variant="primary"
                onClick={() => {
                  setFormError('');
                  setRegCode('');
                  setRegName('');
                  setRegCurrency('AZN');
                  setRegLimit('15000');
                  setRegisterModalOpen(true);
                }}
              >
                <IconPlus size={14} />
                {t('New Cash Register')}
              </Button>
            )
          }
        />
        {registersQ.isError && (
          <QueryError
            error={registersQ.error}
            onRetry={() => void registersQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {registers.length === 0 && !registersQ.isLoading && !registersQ.isError ? (
          <EmptyState
            title={t('No cash registers yet')}
            description={t('Create a cash register (e.g. KASSA-AZN) to start recording KMO/KMI vouchers.')}
          />
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 p-4">
            {registers.map((reg) => {
              const isSelected = selectedRegisterId === reg.id;
              return (
                <button
                  key={reg.id}
                  type="button"
                  onClick={() => {
                    setSelectedRegisterId(isSelected ? '' : reg.id);
                    setOffset(0);
                  }}
                  className={`text-left rounded-md border p-3.5 transition-colors cursor-pointer ${
                    isSelected
                      ? 'border-primary bg-primary-soft/50'
                      : 'border-border bg-surface hover:bg-surface-subtle/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-primary">{reg.code}</span>
                    <Badge tone="neutral">{reg.currency}</Badge>
                  </div>
                  <div className="mt-1 text-sm font-medium text-ink truncate">{reg.name}</div>
                  <div className="mt-2 text-lg font-semibold tabular-nums text-ink">
                    {formatMoney(reg.balance, reg.currency)}
                  </div>
                  <div className="mt-1 text-[11px] text-ink-muted tabular-nums">
                    {t('Monthly Limit')}: {formatMoney(reg.monthly_cash_limit, reg.currency)}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </Card>

      <Card>
        <CardHeader
          title={t('Cash Vouchers (KMO / KMI)')}
          subtitle={
            selectedRegisterId && registerById.has(selectedRegisterId)
              ? `${t('Filtered by')}: ${registerById.get(selectedRegisterId)!.code} · ${registerById.get(selectedRegisterId)!.name}`
              : t('Cash-In (KMO) and Cash-Out (KMI) orders with printable PDF receipts.')
          }
          action={
            <div className="flex items-center gap-2">
              {selectedRegisterId && (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    setSelectedRegisterId('');
                    setOffset(0);
                  }}
                >
                  {t('All Registers')}
                </Button>
              )}
              {canDraft && registers.length > 0 && (
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => {
                    setFormError('');
                    setVRegisterId(selectedRegisterId || registers[0].id);
                    setVType('in');
                    setVDate(new Date().toISOString().slice(0, 10));
                    setVPartyId('');
                    setVCounterparty('');
                    setVPersonDoc('');
                    setVBasis('');
                    setVAmount('');
                    setVoucherModalOpen(true);
                  }}
                >
                  <IconPlus size={14} />
                  {t('New Voucher')}
                </Button>
              )}
            </div>
          }
        />

        {vouchersQ.isError && (
          <QueryError
            error={vouchersQ.error}
            onRetry={() => void vouchersQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {vouchers.length === 0 && !vouchersQ.isLoading && !vouchersQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Voucher #')}</th>
                  <th className="px-4 py-2.5">{t('Date')}</th>
                  <th className="px-4 py-2.5">{t('Type')}</th>
                  <th className="px-4 py-2.5">{t('Counterparty')}</th>
                  <th className="px-4 py-2.5">{t('Basis')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Amount')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Balance After')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {vouchers.map((v) => {
                  const isIn = v.voucher_type === 'in';
                  return (
                    <tr key={v.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3 font-mono text-xs font-semibold text-ink">
                        <div>{v.voucher_number}</div>
                        {v.cash_limit_warning && (
                          <Badge tone="warning">{t('Limit Warning')}</Badge>
                        )}
                      </td>
                      <td className="px-4 py-3 tabular-nums text-xs text-ink-muted">
                        {v.voucher_date}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={isIn ? 'success' : 'warning'}>
                          {isIn ? t('KMO (Cash-In)') : t('KMI (Cash-Out)')}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-ink">{v.counterparty_name}</td>
                      <td className="px-4 py-3 text-xs text-ink-muted max-w-xs truncate">
                        {v.basis}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-medium tabular-nums ${
                          isIn ? 'text-success' : 'text-danger'
                        }`}
                      >
                        {isIn ? '+' : '-'}
                        {formatMoney(v.amount, v.currency)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                        {formatMoney(v.balance_after, v.currency)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <a
                          href={`/api/v1/cash/vouchers/${encodeURIComponent(v.id)}/pdf`}
                          target="_blank"
                          rel="noopener noreferrer"
                          title={t('Print PDF')}
                          className="inline-flex items-center gap-1 h-8 px-2.5 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
                        >
                          <IconFileTypePdf size={14} />
                          PDF
                        </a>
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

      <Modal
        open={registerModalOpen}
        onClose={() => setRegisterModalOpen(false)}
        title={t('New Cash Register')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createRegister.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Code')} required>
              <Input
                required
                placeholder="KASSA-AZN"
                value={regCode}
                onChange={(e) => setRegCode(e.target.value)}
              />
            </Field>
            <Field label={t('Currency')} required>
              <Input
                required
                maxLength={3}
                value={regCurrency}
                onChange={(e) => setRegCurrency(e.target.value)}
              />
            </Field>
          </div>
          <Field label={t('Name')} required>
            <Input
              required
              placeholder={t('Main AZN Cash Register')}
              value={regName}
              onChange={(e) => setRegName(e.target.value)}
            />
          </Field>
          <Field label={t('Monthly Cash Limit')} required>
            <Input
              required
              className="tabular-nums"
              value={regLimit}
              onChange={(e) => setRegLimit(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setRegisterModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createRegister.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={voucherModalOpen}
        onClose={() => setVoucherModalOpen(false)}
        title={t('New Cash Voucher')}
        size="lg"
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createVoucher.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label={t('Cash Register')} required>
              <Select required value={vRegisterId} onChange={(e) => setVRegisterId(e.target.value)}>
                {registers.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.code} · {r.name} ({r.currency})
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={t('Voucher Type')} required>
              <Select
                value={vType}
                onChange={(e) => setVType(e.target.value as 'in' | 'out')}
              >
                <option value="in">{t('KMO (Cash-In)')}</option>
                <option value="out">{t('KMI (Cash-Out)')}</option>
              </Select>
            </Field>
            <Field label={t('Date')} required>
              <Input
                type="date"
                required
                value={vDate}
                onChange={(e) => setVDate(e.target.value)}
              />
            </Field>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {parties.length > 0 && (
              <Field label={t('Party (optional)')}>
                <Select
                  value={vPartyId}
                  onChange={(e) => {
                    const id = e.target.value;
                    setVPartyId(id);
                    const found = parties.find((p) => p.id === id);
                    if (found) setVCounterparty(found.name);
                  }}
                >
                  <option value="">— {t('Manual counterparty')} —</option>
                  {parties.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
            <Field label={t('Counterparty Name')} required>
              <Input
                required
                value={vCounterparty}
                onChange={(e) => setVCounterparty(e.target.value)}
              />
            </Field>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('Amount')} required>
              <Input
                required
                className="tabular-nums"
                placeholder="0.00"
                value={vAmount}
                onChange={(e) => setVAmount(e.target.value)}
              />
            </Field>
            <Field label={t('ID Document (optional)')}>
              <Input
                placeholder="AZE 12345678"
                value={vPersonDoc}
                onChange={(e) => setVPersonDoc(e.target.value)}
              />
            </Field>
          </div>

          <Field label={t('Basis / Purpose')} required>
            <Input
              required
              placeholder={t('Payment for services / cash receipt')}
              value={vBasis}
              onChange={(e) => setVBasis(e.target.value)}
            />
          </Field>

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setVoucherModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createVoucher.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 2: Persisted Bank-Client (Bank)                                        */
/* -------------------------------------------------------------------------- */

function BankClientTab({
  activeCompanyId,
  permissions,
  canSetup,
  canDraft,
}: {
  activeCompanyId: string;
  permissions: string[];
  canSetup: boolean;
  canDraft: boolean;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const [selectedAccountId, setSelectedAccountId] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'unmatched' | 'reconciled' | 'ignored'>('all');
  const [offset, setOffset] = useState(0);
  const [acctModalOpen, setAcctModalOpen] = useState(false);
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [reconcileTx, setReconcileTx] = useState<BankTransactionOut | null>(null);
  const [formError, setFormError] = useState('');
  const [lastImportResult, setLastImportResult] = useState<BankStatementImportOut | null>(null);

  // Create bank account form
  const [bankName, setBankName] = useState('');
  const [iban, setIban] = useState('');
  const [swift, setSwift] = useState('');
  const [currency, setCurrency] = useState('AZN');
  const [openingBalance, setOpeningBalance] = useState('0');

  // Import CSV form
  const [importAccountId, setImportAccountId] = useState('');
  const [bankFormat, setBankFormat] = useState<BankFormat>('generic');
  const [csvFile, setCsvFile] = useState<File | null>(null);

  // Reconcile modal form
  const [targetKind, setTargetKind] = useState<'invoice' | 'bill'>('invoice');
  const [selectedInvoiceId, setSelectedInvoiceId] = useState('');
  const [selectedBillId, setSelectedBillId] = useState('');
  const [vatDepositAmount, setVatDepositAmount] = useState('0');

  const accountsQ = useQuery({
    queryKey: ['banking', 'accounts', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/banking/accounts', {
        params: { query: { company_id: activeCompanyId } },
      });
      if (error) throw error;
      return data;
    },
  });

  const txQ = useQuery({
    queryKey: ['banking', 'transactions', activeCompanyId, selectedAccountId, statusFilter, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/banking/transactions', {
        params: {
          query: {
            company_id: activeCompanyId,
            bank_account_id: selectedAccountId || undefined,
            status: statusFilter === 'all' ? undefined : statusFilter,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const openInvoicesQ = useQuery({
    queryKey: ['invoicing', 'invoices', 'open-for-reconcile'],
    enabled: reconcileTx !== null && permissions.includes('invoicing.invoice.read'),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/invoicing/invoices', {
        params: { query: { limit: 100 } },
      });
      if (error) throw error;
      return data.items.filter(
        (inv) =>
          inv.company_id === activeCompanyId &&
          (inv.status === 'issued' || inv.status === 'partially_paid'),
      );
    },
  });

  const openBillsQ = useQuery({
    queryKey: ['purchase', 'bills', 'open-for-reconcile'],
    enabled: reconcileTx !== null && permissions.includes('purchase.bill.read'),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/purchase/bills', {
        params: { query: { limit: 100 } },
      });
      if (error) throw error;
      return data.items.filter(
        (b) =>
          b.company_id === activeCompanyId &&
          (b.status === 'posted' || b.status === 'partially_paid'),
      );
    },
  });

  const createAccount = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/banking/accounts', {
        body: {
          company_id: activeCompanyId,
          bank_name: bankName.trim(),
          iban: iban.replace(/\s+/g, '').toUpperCase(),
          swift: swift.trim().toUpperCase() || null,
          currency: currency.trim().toUpperCase() || 'AZN',
          opening_balance: openingBalance.trim() || '0',
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['banking'] });
      setAcctModalOpen(false);
      toast.success(t('Bank account created.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const importCsv = useMutation({
    mutationFn: async () => {
      if (!importAccountId) throw new Error(t('Select a bank account.'));
      if (!csvFile) throw new Error(t('Choose a CSV statement file.'));
      const fd = new FormData();
      fd.append('file', csvFile);
      return postMultipart<BankStatementImportOut>(
        `/api/v1/banking/accounts/${encodeURIComponent(importAccountId)}/import-csv?bank_format=${encodeURIComponent(bankFormat)}`,
        fd,
      );
    },
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ['banking'] });
      setLastImportResult(res);
      setImportModalOpen(false);
      toast.success(
        `${t('Statement imported')}: ${res.imported_count} ${t('new')}, ${res.duplicate_skipped_count} ${t('duplicates skipped')}.`,
      );
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const reconcileMutation = useMutation({
    mutationFn: async () => {
      if (!reconcileTx) throw new Error('No transaction selected.');
      const { data, error } = await api.POST('/api/v1/banking/transactions/{tx_id}/reconcile', {
        params: { path: { tx_id: reconcileTx.id } },
        body: {
          invoice_id: targetKind === 'invoice' ? selectedInvoiceId || null : null,
          bill_id: targetKind === 'bill' ? selectedBillId || null : null,
          vat_deposit_amount: targetKind === 'bill' ? vatDepositAmount.trim() || '0' : '0',
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['banking'] });
      void qc.invalidateQueries({ queryKey: ['invoicing'] });
      void qc.invalidateQueries({ queryKey: ['purchase'] });
      setReconcileTx(null);
      toast.success(t('Bank transaction reconciled.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const ignoreMutation = useMutation({
    mutationFn: async (txId: string) => {
      const { data, error } = await api.PATCH('/api/v1/banking/transactions/{tx_id}/ignore', {
        params: { path: { tx_id: txId } },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['banking'] });
      toast.info(t('Bank transaction ignored.'));
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  });

  const accounts = accountsQ.data ?? [];
  const transactions = txQ.data?.items ?? [];
  const total = txQ.data?.total ?? 0;
  const openInvoices = openInvoicesQ.data ?? [];
  const openBills = openBillsQ.data ?? [];

  return (
    <div className="space-y-5">
      {lastImportResult && (
        <Alert tone="success">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              <strong>{lastImportResult.filename}</strong> ({lastImportResult.bank_format}):{' '}
              {lastImportResult.imported_count} {t('imported')},{' '}
              {lastImportResult.duplicate_skipped_count} {t('duplicates skipped')}.
            </span>
            <Button size="sm" variant="secondary" onClick={() => setLastImportResult(null)}>
              {t('Dismiss')}
            </Button>
          </div>
        </Alert>
      )}

      <Card>
        <CardHeader
          title={t('Bank Accounts')}
          subtitle={t('Persisted corporate bank accounts for AZ Bank-Client CSV imports & reconciliation.')}
          action={
            <div className="flex items-center gap-2">
              {canDraft && accounts.length > 0 && (
                <Button
                  size="sm"
                  onClick={() => {
                    setFormError('');
                    setImportAccountId(selectedAccountId || accounts[0].id);
                    setBankFormat('generic');
                    setCsvFile(null);
                    setImportModalOpen(true);
                  }}
                >
                  <IconUpload size={14} />
                  {t('Import CSV Statement')}
                </Button>
              )}
              {canSetup && (
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => {
                    setFormError('');
                    setBankName('');
                    setIban('');
                    setSwift('');
                    setCurrency('AZN');
                    setOpeningBalance('0');
                    setAcctModalOpen(true);
                  }}
                >
                  <IconPlus size={14} />
                  {t('New Bank Account')}
                </Button>
              )}
            </div>
          }
        />

        {accountsQ.isError && (
          <QueryError
            error={accountsQ.error}
            onRetry={() => void accountsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {accounts.length === 0 && !accountsQ.isLoading && !accountsQ.isError ? (
          <EmptyState
            title={t('No bank accounts yet')}
            description={t('Add an IBAN bank account to import statements from Kapital, PASHA, ABB, Access, or Respublika.')}
          />
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 p-4">
            {accounts.map((acct) => {
              const isSelected = selectedAccountId === acct.id;
              return (
                <button
                  key={acct.id}
                  type="button"
                  onClick={() => {
                    setSelectedAccountId(isSelected ? '' : acct.id);
                    setOffset(0);
                  }}
                  className={`text-left rounded-md border p-3.5 transition-colors cursor-pointer ${
                    isSelected
                      ? 'border-primary bg-primary-soft/50'
                      : 'border-border bg-surface hover:bg-surface-subtle/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-ink truncate">{acct.bank_name}</span>
                    <Badge tone="neutral">{acct.currency}</Badge>
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-ink-muted truncate">{acct.iban}</div>
                  {acct.swift && (
                    <div className="font-mono text-[10px] text-ink-subtle">SWIFT: {acct.swift}</div>
                  )}
                  <div className="mt-2 text-lg font-semibold tabular-nums text-ink">
                    {formatMoney(acct.current_balance, acct.currency)}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </Card>

      <Card>
        <div className="px-5 py-3.5 border-b border-border flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'unmatched', 'reconciled', 'ignored'] as const).map((key) => (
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
                {t(key === 'all' ? 'All' : key === 'unmatched' ? 'Unmatched' : key === 'reconciled' ? 'Reconciled' : 'Ignored')}
              </button>
            ))}
          </div>
          {selectedAccountId && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setSelectedAccountId('');
                setOffset(0);
              }}
            >
              {t('All Accounts')}
            </Button>
          )}
        </div>

        {txQ.isError && (
          <QueryError
            error={txQ.error}
            onRetry={() => void txQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {transactions.length === 0 && !txQ.isLoading && !txQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Date')}</th>
                  <th className="px-4 py-2.5">{t('Counterparty')}</th>
                  <th className="px-4 py-2.5">{t('Reference')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Amount')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {transactions.map((tx) => {
                  const isCredit = tx.direction === 'credit';
                  const statusTone =
                    tx.status === 'reconciled'
                      ? 'success'
                      : tx.status === 'ignored'
                        ? 'neutral'
                        : 'warning';
                  return (
                    <tr key={tx.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3 tabular-nums text-xs text-ink-muted">
                        {tx.tx_date}
                      </td>
                      <td className="px-4 py-3 font-medium text-ink">{tx.counterparty || '—'}</td>
                      <td className="px-4 py-3 text-xs text-ink-muted max-w-xs truncate">
                        {tx.reference || '—'}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-medium tabular-nums ${
                          isCredit ? 'text-success' : 'text-danger'
                        }`}
                      >
                        {isCredit ? '+' : '-'}
                        {formatMoney(tx.amount, tx.currency)}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={statusTone}>{t(tx.status === 'reconciled' ? 'Reconciled' : tx.status === 'ignored' ? 'Ignored' : 'Unmatched')}</Badge>
                      </td>
                      <td className="px-4 py-3 text-right">
                        {canDraft && tx.status === 'unmatched' && (
                          <div className="inline-flex gap-1.5">
                            <Button
                              size="sm"
                              variant="primary"
                              onClick={() => {
                                setFormError('');
                                setTargetKind(isCredit ? 'invoice' : 'bill');
                                setSelectedInvoiceId('');
                                setSelectedBillId('');
                                setVatDepositAmount('0');
                                setReconcileTx(tx);
                              }}
                            >
                              <IconLink size={14} />
                              {t('Reconcile')}
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={ignoreMutation.isPending}
                              onClick={() => ignoreMutation.mutate(tx.id)}
                              title={t('Ignore')}
                            >
                              <IconBan size={14} />
                              {t('Ignore')}
                            </Button>
                          </div>
                        )}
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

      <Modal
        open={acctModalOpen}
        onClose={() => setAcctModalOpen(false)}
        title={t('New Bank Account')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createAccount.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <Field label={t('Bank Name')} required>
            <Input
              required
              placeholder="Kapital Bank ASC"
              value={bankName}
              onChange={(e) => setBankName(e.target.value)}
            />
          </Field>
          <Field label="IBAN" required>
            <Input
              required
              className="font-mono"
              placeholder="AZ21NABZ00000000137010001944"
              value={iban}
              onChange={(e) => setIban(e.target.value)}
            />
          </Field>
          <div className="grid grid-cols-3 gap-3">
            <Field label="SWIFT">
              <Input
                className="font-mono"
                placeholder="AIIBAZ2X"
                value={swift}
                onChange={(e) => setSwift(e.target.value)}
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
            <Field label={t('Opening Balance')}>
              <Input
                className="tabular-nums"
                value={openingBalance}
                onChange={(e) => setOpeningBalance(e.target.value)}
              />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setAcctModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createAccount.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={importModalOpen}
        onClose={() => setImportModalOpen(false)}
        title={t('Import CSV Statement')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            importCsv.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <Field label={t('Bank Account')} required>
            <Select
              required
              value={importAccountId}
              onChange={(e) => setImportAccountId(e.target.value)}
            >
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.bank_name} · {a.iban} ({a.currency})
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t('Bank Format')} required>
            <Select
              value={bankFormat}
              onChange={(e) => setBankFormat(e.target.value as BankFormat)}
            >
              {BANK_FORMATS.map((fmt) => (
                <option key={fmt.value} value={fmt.value}>
                  {fmt.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t('CSV Statement File')} required>
            <input
              type="file"
              accept=".csv,text/csv"
              required
              onChange={(e) => setCsvFile(e.target.files?.[0] ?? null)}
              className="block w-full text-xs text-ink file:mr-3 file:py-1.5 file:px-3 file:rounded-md file:border file:border-border file:bg-surface-subtle file:text-xs file:font-medium file:text-ink hover:file:bg-surface cursor-pointer"
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setImportModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={importCsv.isPending}>
              <IconUpload size={14} />
              {importCsv.isPending ? t('Importing…') : t('Import')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={reconcileTx !== null}
        onClose={() => setReconcileTx(null)}
        title={t('Reconcile Bank Transaction')}
      >
        {reconcileTx && (
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              setFormError('');
              reconcileMutation.mutate();
            }}
            className="space-y-3.5"
          >
            {formError && <Alert>{formError}</Alert>}
            <div className="rounded-md border border-border bg-surface-subtle/60 p-3 text-xs space-y-1">
              <div className="flex justify-between">
                <span className="text-ink-muted">{t('Date')}:</span>
                <span className="font-medium tabular-nums">{reconcileTx.tx_date}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">{t('Counterparty')}:</span>
                <span className="font-medium">{reconcileTx.counterparty || '—'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">{t('Amount')}:</span>
                <span className="font-semibold tabular-nums">
                  {formatMoney(reconcileTx.amount, reconcileTx.currency)}
                </span>
              </div>
            </div>

            <Field label={t('Match Against')}>
              <Select
                value={targetKind}
                onChange={(e) => setTargetKind(e.target.value as 'invoice' | 'bill')}
              >
                <option value="invoice">{t('Open Customer Invoice')}</option>
                <option value="bill">{t('Open Vendor Bill')}</option>
              </Select>
            </Field>

            {targetKind === 'invoice' ? (
              <Field label={t('Invoice')} required>
                <Select
                  required
                  value={selectedInvoiceId}
                  onChange={(e) => setSelectedInvoiceId(e.target.value)}
                >
                  <option value="">— {t('Select open invoice')} —</option>
                  {openInvoices.map((inv) => (
                    <option key={inv.id} value={inv.id}>
                      {inv.invoice_number ?? inv.id.slice(0, 8)} · {t('Due')}:{' '}
                      {formatMoney(inv.amount_due, inv.currency)}
                    </option>
                  ))}
                </Select>
              </Field>
            ) : (
              <>
                <Field label={t('Vendor Bill')} required>
                  <Select
                    required
                    value={selectedBillId}
                    onChange={(e) => setSelectedBillId(e.target.value)}
                  >
                    <option value="">— {t('Select open vendor bill')} —</option>
                    {openBills.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.bill_number ?? b.id.slice(0, 8)} · {t('Due')}:{' '}
                        {formatMoney(b.amount_due, b.currency)}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label={t('VAT Deposit Amount (Art. 175)')}>
                  <Input
                    className="tabular-nums"
                    placeholder="0.00"
                    value={vatDepositAmount}
                    onChange={(e) => setVatDepositAmount(e.target.value)}
                  />
                </Field>
              </>
            )}

            <div className="flex justify-end gap-2 pt-3 border-t border-border">
              <Button onClick={() => setReconcileTx(null)}>{t('Cancel')}</Button>
              <Button type="submit" variant="primary" disabled={reconcileMutation.isPending}>
                <IconLink size={14} />
                {t('Reconcile')}
              </Button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 3: Expenses & Business Trips (Ezamiyyət / Avans)                       */
/* -------------------------------------------------------------------------- */

function ExpensesTab({
  activeCompanyId,
  permissions,
  canDraft,
  canPost,
}: {
  activeCompanyId: string;
  permissions: string[];
  canDraft: boolean;
  canPost: boolean;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<'all' | 'draft' | 'submitted' | 'approved' | 'settled'>('all');
  const [offset, setOffset] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [viewAdvance, setViewAdvance] = useState<ExpenseAdvanceOut | null>(null);
  const [formError, setFormError] = useState('');

  // Create advance form
  const [employeeName, setEmployeeName] = useState('');
  const [employeePartyId, setEmployeePartyId] = useState('');
  const [advanceType, setAdvanceType] = useState<'advance' | 'business_trip'>('business_trip');
  const [destination, setDestination] = useState('');
  const [isForeign, setIsForeign] = useState(false);
  const [tripDays, setTripDays] = useState('3');
  const [perDiemOverride, setPerDiemOverride] = useState('');
  const [advanceAmount, setAdvanceAmount] = useState('0');
  const [currency, setCurrency] = useState('AZN');
  const [issueDate, setIssueDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [notes, setNotes] = useState('');

  // Add item form (inside detail modal)
  const [itemDate, setItemDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [itemCategory, setItemCategory] = useState<ExpenseCategory>('hotel');
  const [itemDesc, setItemDesc] = useState('');
  const [itemReceiptRef, setItemReceiptRef] = useState('');
  const [itemEqaime, setItemEqaime] = useState('');
  const [itemAmount, setItemAmount] = useState('');
  const [itemDeductible, setItemDeductible] = useState(true);

  const advancesQ = useQuery({
    queryKey: ['expenses', 'advances', activeCompanyId, statusFilter, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/expenses/advances', {
        params: {
          query: {
            company_id: activeCompanyId,
            status: statusFilter === 'all' ? undefined : statusFilter,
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

  const createAdvance = useMutation({
    mutationFn: async () => {
      const parsedDays = Math.max(0, Number.parseInt(tripDays, 10) || 0);
      const { data, error } = await api.POST('/api/v1/expenses/advances', {
        body: {
          company_id: activeCompanyId,
          employee_name: employeeName.trim(),
          employee_party_id: employeePartyId || null,
          advance_type: advanceType,
          destination: advanceType === 'business_trip' ? destination.trim() || null : null,
          is_foreign: advanceType === 'business_trip' ? isForeign : false,
          trip_days: advanceType === 'business_trip' ? parsedDays : 0,
          per_diem_rate:
            advanceType === 'business_trip' && perDiemOverride.trim()
              ? perDiemOverride.trim()
              : null,
          advance_amount: advanceAmount.trim() || '0',
          currency: currency.trim().toUpperCase() || 'AZN',
          issue_date: issueDate,
          notes: notes.trim() || null,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (created) => {
      void qc.invalidateQueries({ queryKey: ['expenses'] });
      setCreateOpen(false);
      setViewAdvance(created);
      toast.success(t('Expense advance created.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const addItem = useMutation({
    mutationFn: async () => {
      if (!viewAdvance) throw new Error('Select an advance.');
      const { data, error } = await api.POST('/api/v1/expenses/advances/{advance_id}/items', {
        params: { path: { advance_id: viewAdvance.id } },
        body: {
          expense_date: itemDate,
          category: itemCategory,
          description: itemDesc.trim(),
          receipt_ref: itemReceiptRef.trim() || null,
          eqaime_number: itemEqaime.trim() || null,
          amount: itemAmount.trim(),
          tax_deductible: itemDeductible,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (updated) => {
      void qc.invalidateQueries({ queryKey: ['expenses'] });
      setViewAdvance(updated);
      setItemDesc('');
      setItemReceiptRef('');
      setItemEqaime('');
      setItemAmount('');
      toast.success(t('Expense item added.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const transitionMutation = useMutation({
    mutationFn: async ({
      id,
      action,
    }: {
      id: string;
      action: 'submit' | 'approve' | 'settle';
    }) => {
      if (action === 'submit') {
        const { data, error } = await api.POST('/api/v1/expenses/advances/{advance_id}/submit', {
          params: { path: { advance_id: id } },
        });
        if (error) throw error;
        return data;
      }
      if (action === 'approve') {
        const { data, error } = await api.POST('/api/v1/expenses/advances/{advance_id}/approve', {
          params: { path: { advance_id: id } },
        });
        if (error) throw error;
        return data;
      }
      const { data, error } = await api.POST('/api/v1/expenses/advances/{advance_id}/settle', {
        params: { path: { advance_id: id } },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (updated) => {
      void qc.invalidateQueries({ queryKey: ['expenses'] });
      if (viewAdvance && viewAdvance.id === updated.id) {
        setViewAdvance(updated);
      }
      toast.success(`${t('Status updated')}: ${updated.status}`);
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  });

  const advances = advancesQ.data?.items ?? [];
  const total = advancesQ.data?.total ?? 0;
  const parties = partiesQ.data ?? [];

  const computedPerDiem = perDiemOverride.trim()
    ? Number(perDiemOverride) || 0
    : previewAzPerDiem(destination, isForeign);
  const parsedDaysPreview = Math.max(0, Number.parseInt(tripDays, 10) || 0);
  const perDiemTotalPreview = computedPerDiem * parsedDaysPreview;

  return (
    <div className="space-y-5">
      <Card>
        <div className="px-5 py-3.5 border-b border-border flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex flex-wrap rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'draft', 'submitted', 'approved', 'settled'] as const).map((key) => (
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
                {t(
                  key === 'all'
                    ? 'All'
                    : key === 'draft'
                      ? 'Draft'
                      : key === 'submitted'
                        ? 'Submitted'
                        : key === 'approved'
                          ? 'Approved'
                          : 'Settled',
                )}
              </button>
            ))}
          </div>

          {canDraft && (
            <Button
              size="sm"
              variant="primary"
              onClick={() => {
                setFormError('');
                setEmployeeName('');
                setEmployeePartyId('');
                setAdvanceType('business_trip');
                setDestination('Baku');
                setIsForeign(false);
                setTripDays('3');
                setPerDiemOverride('');
                setAdvanceAmount('0');
                setCurrency('AZN');
                setIssueDate(new Date().toISOString().slice(0, 10));
                setNotes('');
                setCreateOpen(true);
              }}
            >
              <IconPlus size={14} />
              {t('New Advance / Business Trip')}
            </Button>
          )}
        </div>

        {advancesQ.isError && (
          <QueryError
            error={advancesQ.error}
            onRetry={() => void advancesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {advances.length === 0 && !advancesQ.isLoading && !advancesQ.isError ? (
          <EmptyState
            title={t('No records found')}
            description={t('Create an employee advance or business trip (Ezamiyyət) with automatic AZ per-diem norms.')}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Reference')}</th>
                  <th className="px-4 py-2.5">{t('Employee')}</th>
                  <th className="px-4 py-2.5">{t('Type')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Advance')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Spent')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Balance Due')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {advances.map((adv) => {
                  const statusTone =
                    adv.status === 'settled'
                      ? 'success'
                      : adv.status === 'approved'
                        ? 'primary'
                        : adv.status === 'submitted'
                          ? 'warning'
                          : 'neutral';
                  return (
                    <tr key={adv.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3">
                        <div className="font-mono text-xs font-semibold text-ink">
                          {adv.reference}
                        </div>
                        <div className="text-[11px] text-ink-muted tabular-nums">
                          {adv.issue_date}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-ink font-medium">{adv.employee_name}</td>
                      <td className="px-4 py-3 text-xs text-ink-muted">
                        <div>
                          {adv.advance_type === 'business_trip'
                            ? t('Business Trip')
                            : t('Cash Advance')}
                        </div>
                        {adv.destination && (
                          <div className="text-[11px] text-ink-subtle">
                            {adv.destination} ({adv.trip_days}d)
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={statusTone}>{adv.status}</Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink-muted">
                        {formatMoney(adv.advance_amount, adv.currency)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums font-medium text-ink">
                        {formatMoney(adv.spent_amount, adv.currency)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums font-semibold text-primary">
                        {formatMoney(adv.balance_due, adv.currency)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex gap-1.5">
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setFormError('');
                              setViewAdvance(adv);
                            }}
                            title={t('Items & Details')}
                          >
                            <IconListDetails size={14} />
                            {t('Items')} ({adv.items?.length ?? 0})
                          </Button>
                          {canDraft && adv.status === 'draft' && (
                            <Button
                              size="sm"
                              variant="primary"
                              disabled={transitionMutation.isPending}
                              onClick={() =>
                                transitionMutation.mutate({ id: adv.id, action: 'submit' })
                              }
                            >
                              <IconSend size={13} />
                              {t('Submit')}
                            </Button>
                          )}
                          {canPost && adv.status === 'submitted' && (
                            <Button
                              size="sm"
                              variant="primary"
                              disabled={transitionMutation.isPending}
                              onClick={() =>
                                transitionMutation.mutate({ id: adv.id, action: 'approve' })
                              }
                            >
                              <IconCheck size={13} />
                              {t('Approve')}
                            </Button>
                          )}
                          {canPost && adv.status === 'approved' && (
                            <Button
                              size="sm"
                              variant="primary"
                              disabled={transitionMutation.isPending}
                              onClick={() =>
                                transitionMutation.mutate({ id: adv.id, action: 'settle' })
                              }
                            >
                              <IconCash size={13} />
                              {t('Settle')}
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

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title={t('New Advance / Business Trip')}
        size="lg"
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createAdvance.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label={t('Advance Type')} required>
              <Select
                value={advanceType}
                onChange={(e) => setAdvanceType(e.target.value as 'advance' | 'business_trip')}
              >
                <option value="business_trip">{t('Business Trip (Ezamiyyət)')}</option>
                <option value="advance">{t('Cash Advance (Avans)')}</option>
              </Select>
            </Field>
            <Field label={t('Issue Date')} required>
              <Input
                type="date"
                required
                value={issueDate}
                onChange={(e) => setIssueDate(e.target.value)}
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

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {parties.length > 0 && (
              <Field label={t('Employee Party (optional)')}>
                <Select
                  value={employeePartyId}
                  onChange={(e) => {
                    const id = e.target.value;
                    setEmployeePartyId(id);
                    const found = parties.find((p) => p.id === id);
                    if (found) setEmployeeName(found.name);
                  }}
                >
                  <option value="">— {t('Enter employee name manually')} —</option>
                  {parties.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
            <Field label={t('Employee Name')} required>
              <Input
                required
                placeholder="Elvin Məmmədov"
                value={employeeName}
                onChange={(e) => setEmployeeName(e.target.value)}
              />
            </Field>
          </div>

          {advanceType === 'business_trip' && (
            <div className="rounded-md border border-border bg-surface-subtle/50 p-3.5 space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <Field label={t('Destination')}>
                  <Input
                    placeholder="Baku / Ganja / Istanbul"
                    value={destination}
                    onChange={(e) => setDestination(e.target.value)}
                  />
                </Field>
                <Field label={t('Trip Days')}>
                  <Input
                    type="number"
                    min={0}
                    max={365}
                    className="tabular-nums"
                    value={tripDays}
                    onChange={(e) => setTripDays(e.target.value)}
                  />
                </Field>
                <Field label={t('Per-Diem Rate (auto if blank)')}>
                  <Input
                    className="tabular-nums"
                    placeholder={`${previewAzPerDiem(destination, isForeign).toFixed(2)}`}
                    value={perDiemOverride}
                    onChange={(e) => setPerDiemOverride(e.target.value)}
                  />
                </Field>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <label className="inline-flex items-center gap-2 cursor-pointer text-ink">
                  <input
                    type="checkbox"
                    checked={isForeign}
                    onChange={(e) => setIsForeign(e.target.checked)}
                    className="rounded border-border-strong"
                  />
                  <span>{t('Foreign business trip')}</span>
                </label>
                <span className="text-ink-muted tabular-nums">
                  {t('Auto AZ Per-Diem')}: <strong>{parsedDaysPreview}d × {computedPerDiem.toFixed(2)} = {perDiemTotalPreview.toFixed(2)} {currency.toUpperCase() || 'AZN'}</strong>
                </span>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('Advance Amount Issued')}>
              <Input
                className="tabular-nums"
                value={advanceAmount}
                onChange={(e) => setAdvanceAmount(e.target.value)}
              />
            </Field>
            <Field label={t('Notes')}>
              <Input value={notes} onChange={(e) => setNotes(e.target.value)} />
            </Field>
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setCreateOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createAdvance.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={viewAdvance !== null}
        onClose={() => setViewAdvance(null)}
        title={
          viewAdvance
            ? `${viewAdvance.reference} · ${viewAdvance.employee_name}`
            : t('Expense Details')
        }
        size="xl"
      >
        {viewAdvance && (
          <div className="space-y-4 text-sm">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                <div className="text-[11px] text-ink-muted">{t('Status')}</div>
                <div className="mt-1">
                  <Badge tone={viewAdvance.status === 'settled' ? 'success' : 'primary'}>
                    {viewAdvance.status}
                  </Badge>
                </div>
              </div>
              <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                <div className="text-[11px] text-ink-muted">{t('Advance')}</div>
                <div className="mt-1 font-semibold tabular-nums">
                  {formatMoney(viewAdvance.advance_amount, viewAdvance.currency)}
                </div>
              </div>
              <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                <div className="text-[11px] text-ink-muted">{t('Spent')}</div>
                <div className="mt-1 font-semibold tabular-nums">
                  {formatMoney(viewAdvance.spent_amount, viewAdvance.currency)}
                </div>
              </div>
              <div className="rounded-md border border-border bg-surface-subtle/50 p-3">
                <div className="text-[11px] text-ink-muted">{t('Balance Due')}</div>
                <div className="mt-1 font-semibold tabular-nums text-primary">
                  {formatMoney(viewAdvance.balance_due, viewAdvance.currency)}
                </div>
              </div>
            </div>

            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-muted mb-2">
                {t('Expense Items')}
              </h3>
              {(viewAdvance.items ?? []).length === 0 ? (
                <div className="rounded-md border border-border p-4 text-center text-xs text-ink-muted">
                  {t('No expense items yet.')}
                </div>
              ) : (
                <div className="overflow-x-auto rounded-md border border-border">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="bg-surface-subtle border-b border-border text-ink-muted">
                        <th className="px-3 py-2">{t('Date')}</th>
                        <th className="px-3 py-2">{t('Category')}</th>
                        <th className="px-3 py-2">{t('Description')}</th>
                        <th className="px-3 py-2">{t('Receipt / e-Qaimə')}</th>
                        <th className="px-3 py-2">{t('Deductible')}</th>
                        <th className="px-3 py-2 text-right">{t('Amount')}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {(viewAdvance.items ?? []).map((it) => (
                        <tr key={it.id}>
                          <td className="px-3 py-2 tabular-nums text-ink-muted">
                            {it.expense_date}
                          </td>
                          <td className="px-3 py-2 capitalize">{it.category.replace('_', ' ')}</td>
                          <td className="px-3 py-2 text-ink">{it.description}</td>
                          <td className="px-3 py-2 font-mono text-ink-muted">
                            {[it.receipt_ref, it.eqaime_number].filter(Boolean).join(' · ') || '—'}
                          </td>
                          <td className="px-3 py-2">
                            <Badge tone={it.tax_deductible ? 'success' : 'neutral'}>
                              {it.tax_deductible ? t('Yes') : t('No')}
                            </Badge>
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums font-medium">
                            {formatMoney(it.amount, viewAdvance.currency)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {canDraft && viewAdvance.status === 'draft' && (
              <form
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  setFormError('');
                  addItem.mutate();
                }}
                className="rounded-md border border-border bg-surface-subtle/40 p-3.5 space-y-3"
              >
                <div className="text-xs font-semibold text-ink">{t('Add Expense Item')}</div>
                {formError && <Alert>{formError}</Alert>}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  <Field label={t('Date')} required>
                    <Input
                      type="date"
                      required
                      className="h-8 text-xs"
                      value={itemDate}
                      onChange={(e) => setItemDate(e.target.value)}
                    />
                  </Field>
                  <Field label={t('Category')} required>
                    <Select
                      className="h-8 text-xs"
                      value={itemCategory}
                      onChange={(e) => setItemCategory(e.target.value as ExpenseCategory)}
                    >
                      {EXPENSE_CATEGORIES.map((cat) => (
                        <option key={cat} value={cat}>
                          {cat.replace('_', ' ')}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label={t('Amount')} required>
                    <Input
                      required
                      className="h-8 text-xs tabular-nums"
                      placeholder="0.00"
                      value={itemAmount}
                      onChange={(e) => setItemAmount(e.target.value)}
                    />
                  </Field>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  <Field label={t('Description')} required>
                    <Input
                      required
                      className="h-8 text-xs"
                      value={itemDesc}
                      onChange={(e) => setItemDesc(e.target.value)}
                    />
                  </Field>
                  <Field label={t('Receipt Ref')}>
                    <Input
                      className="h-8 text-xs font-mono"
                      value={itemReceiptRef}
                      onChange={(e) => setItemReceiptRef(e.target.value)}
                    />
                  </Field>
                  <Field label={t('E-qaimə №')}>
                    <Input
                      className="h-8 text-xs font-mono"
                      value={itemEqaime}
                      onChange={(e) => setItemEqaime(e.target.value)}
                    />
                  </Field>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="inline-flex items-center gap-2 text-xs cursor-pointer text-ink">
                    <input
                      type="checkbox"
                      checked={itemDeductible}
                      onChange={(e) => setItemDeductible(e.target.checked)}
                      className="rounded border-border-strong"
                    />
                    <span>{t('Tax deductible expense')}</span>
                  </label>
                  <Button type="submit" size="sm" variant="primary" disabled={addItem.isPending}>
                    <IconPlus size={14} />
                    {t('Add Item')}
                  </Button>
                </div>
              </form>
            )}

            <div className="flex justify-end gap-2 pt-3 border-t border-border">
              <Button onClick={() => setViewAdvance(null)}>{t('Close')}</Button>
              {canDraft && viewAdvance.status === 'draft' && (
                <Button
                  variant="primary"
                  disabled={transitionMutation.isPending}
                  onClick={() =>
                    transitionMutation.mutate({ id: viewAdvance.id, action: 'submit' })
                  }
                >
                  <IconSend size={14} />
                  {t('Submit')}
                </Button>
              )}
              {canPost && viewAdvance.status === 'submitted' && (
                <Button
                  variant="primary"
                  disabled={transitionMutation.isPending}
                  onClick={() =>
                    transitionMutation.mutate({ id: viewAdvance.id, action: 'approve' })
                  }
                >
                  <IconCheck size={14} />
                  {t('Approve')}
                </Button>
              )}
              {canPost && viewAdvance.status === 'approved' && (
                <Button
                  variant="primary"
                  disabled={transitionMutation.isPending}
                  onClick={() =>
                    transitionMutation.mutate({ id: viewAdvance.id, action: 'settle' })
                  }
                >
                  <IconCash size={14} />
                  {t('Settle')}
                </Button>
              )}
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
