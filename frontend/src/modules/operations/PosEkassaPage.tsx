import {
  IconCashRegister,
  IconExternalLink,
  IconLock,
  IconPlus,
  IconQrcode,
  IconTrash,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import {
  addDecimals,
  calcTaxAmount,
  formatMoney,
  mulDecimals,
  parseDecimalScaled,
  subDecimals,
  sumDecimals,
  toFixedDecimal,
} from '../../components/money';
import { safeUrl } from '../../components/safeUrl';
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
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

type PosShiftOut = components['schemas']['PosShiftOut'];
type PosReceiptOut = components['schemas']['PosReceiptOut'];
type EkassaDriver = components['schemas']['PosShiftOpenIn']['ekassa_driver'];

const EKASSA_DRIVERS: Array<{ value: EkassaDriver; label: string }> = [
  { value: 'mock_nka', label: 'Mock NKA (Sandbox)' },
  { value: 'omnitech', label: 'Omnitech NKA' },
  { value: 'azsmart', label: 'AzSmart NKA' },
  { value: 'nba', label: 'NBA Technologies NKA' },
  { value: 'sunmi', label: 'Sunmi Fiscal NKA' },
];

interface DraftLine {
  id: number;
  name: string;
  barcode: string;
  quantity: string;
  unit_price: string;
  vat_rate: string;
}

export function PosEkassaPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t, formatDateTime } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const canDraft = permissions.includes('accounting.entry.draft');

  // Modals & filters
  const [openShiftModal, setOpenShiftModal] = useState(false);
  const [closingShift, setClosingShift] = useState<PosShiftOut | null>(null);
  const [selectedShiftFilter, setSelectedShiftFilter] = useState('');
  const [formError, setFormError] = useState('');
  const [lastReceipt, setLastReceipt] = useState<PosReceiptOut | null>(null);

  // Open Shift form
  const [terminalCode, setTerminalCode] = useState('POS-01');
  const [ekassaDriver, setEkassaDriver] = useState<EkassaDriver>('mock_nka');
  const [openingCash, setOpeningCash] = useState('100.00');

  // Close Shift form
  const [closingCash, setClosingCash] = useState('');

  // Quick Checkout state
  const [receiptType, setReceiptType] = useState<'sale' | 'refund'>('sale');
  const [currency, setCurrency] = useState('AZN');
  const [cashAmount, setCashAmount] = useState('');
  const [cardAmount, setCardAmount] = useState('');
  const [checkoutError, setCheckoutError] = useState('');
  const [nextLineId, setNextLineId] = useState(2);
  const [lines, setLines] = useState<DraftLine[]>([
    { id: 1, name: '', barcode: '', quantity: '1', unit_price: '', vat_rate: '18' },
  ]);

  const shiftsQ = useQuery({
    queryKey: ['pos', 'shifts', activeCompanyId],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/pos/shifts', {
        params: { query: { company_id: activeCompanyId! } },
      });
      if (error) throw error;
      return data;
    },
  });

  const receiptsQ = useQuery({
    queryKey: ['pos', 'receipts', activeCompanyId, selectedShiftFilter],
    enabled: Boolean(activeCompanyId),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/pos/receipts', {
        params: {
          query: {
            company_id: activeCompanyId!,
            shift_id: selectedShiftFilter || undefined,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const openShift = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/pos/shifts/open', {
        body: {
          company_id: activeCompanyId!,
          terminal_code: terminalCode.trim().toUpperCase() || 'POS-01',
          ekassa_driver: ekassaDriver,
          opening_cash: openingCash.trim() || '0',
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      setOpenShiftModal(false);
      void qc.invalidateQueries({ queryKey: ['pos'] });
      toast.success(t('POS shift opened.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const closeShift = useMutation({
    mutationFn: async () => {
      if (!closingShift) throw new Error('No shift selected.');
      const { data, error } = await api.POST('/api/v1/pos/shifts/{shift_id}/close', {
        params: { path: { shift_id: closingShift.id } },
        body: { closing_cash: closingCash.trim() || '0' },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      setClosingShift(null);
      void qc.invalidateQueries({ queryKey: ['pos'] });
      toast.success(t('POS shift closed (Z-Report finalized).'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const createReceipt = useMutation({
    mutationFn: async (shiftId: string) => {
      const validLines = lines.filter((l) => l.name.trim() && l.unit_price.trim());
      if (validLines.length === 0) {
        throw new Error(t('Add at least one item with a name and unit price.'));
      }
      const { data, error } = await api.POST('/api/v1/pos/receipts', {
        body: {
          shift_id: shiftId,
          receipt_type: receiptType,
          cash_amount: cashAmount.trim() || '0',
          card_amount: cardAmount.trim() || '0',
          currency: currency.trim().toUpperCase() || 'AZN',
          items: validLines.map((l) => ({
            name: l.name.trim(),
            barcode: l.barcode.trim() || null,
            quantity: l.quantity.trim() || '1',
            unit_price: l.unit_price.trim(),
            vat_rate: l.vat_rate.trim() || '0',
          })),
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (created) => {
      setCheckoutError('');
      setLastReceipt(created);
      setLines([{ id: nextLineId, name: '', barcode: '', quantity: '1', unit_price: '', vat_rate: '18' }]);
      setNextLineId((n) => n + 1);
      setCashAmount('');
      setCardAmount('');
      void qc.invalidateQueries({ queryKey: ['pos'] });
      toast.success(t('Fiscal POS receipt issued.'));
    },
    onError: (err) => {
      const msg = extractErrorMessage(err);
      setCheckoutError(msg);
      toast.error(msg);
    },
  });

  if (!activeCompanyId) {
    return (
      <div className="space-y-5">
        <PageHeader pretitle={t('POS / E-Kassa')} title={t('POS & NKA E-Kassa')} />
        <Card>
          <EmptyState
            title={t('No company selected')}
            description={t(
              'Select a legal company from the top bar to open POS shifts and issue fiscal NKA receipts.',
            )}
          />
        </Card>
      </div>
    );
  }

  const shifts = shiftsQ.data ?? [];
  const activeShift = shifts.find((s) => s.status === 'open') ?? null;
  const receipts = receiptsQ.data ?? [];

  // Exact decimal totals for checkout basket
  const lineSubtotals = lines.map((l) => mulDecimals(l.quantity || '0', l.unit_price || '0'));
  const basketTotal = toFixedDecimal(sumDecimals(lineSubtotals), 2);
  const basketVat = toFixedDecimal(
    sumDecimals(
      lines.map((l, idx) => {
        const rate = parseDecimalScaled(l.vat_rate || '0');
        if (rate <= 0n) return '0';
        return calcTaxAmount(lineSubtotals[idx], l.vat_rate || '0');
      }),
    ),
    2,
  );
  const tenderedTotal = toFixedDecimal(addDecimals(cashAmount || '0', cardAmount || '0'), 2);
  const paymentDelta = subDecimals(tenderedTotal, basketTotal);

  const expectedDrawerCash = activeShift
    ? toFixedDecimal(
        subDecimals(
          addDecimals(activeShift.opening_cash, activeShift.total_cash_sales),
          activeShift.total_refunds,
        ),
        2,
      )
    : '0.00';

  function updateLine(id: number, patch: Partial<DraftLine>) {
    setLines((prev) => prev.map((l) => (l.id === id ? { ...l, ...patch } : l)));
  }

  function addLine() {
    setLines((prev) => [
      ...prev,
      { id: nextLineId, name: '', barcode: '', quantity: '1', unit_price: '', vat_rate: '18' },
    ]);
    setNextLineId((n) => n + 1);
  }

  function removeLine(id: number) {
    setLines((prev) => (prev.length > 1 ? prev.filter((l) => l.id !== id) : prev));
  }

  const lastReceiptSafeQr = safeUrl(lastReceipt?.fiscal_qr_url);

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('POS / E-Kassa')}
        title={t('POS & NKA E-Kassa')}
        actions={
          canDraft &&
          !activeShift && (
            <Button
              variant="primary"
              onClick={() => {
                setFormError('');
                setTerminalCode('POS-01');
                setEkassaDriver('mock_nka');
                setOpeningCash('100.00');
                setOpenShiftModal(true);
              }}
            >
              <IconCashRegister size={15} />
              {t('Open POS Shift')}
            </Button>
          )
        }
      />

      {/* Active Shift X-Report Card */}
      <Card>
        <CardHeader
          title={
            activeShift
              ? `${t('Active Shift')} · ${activeShift.shift_number} (${activeShift.terminal_code})`
              : t('No Open POS Shift')
          }
          subtitle={
            activeShift
              ? `${t('NKA Driver')}: ${activeShift.ekassa_driver} · ${t('Opened')}: ${formatDateTime(activeShift.opened_at)}`
              : t('Open a POS shift with your NKA E-Kassa driver to start ringing up fiscal receipts.')
          }
          action={
            activeShift ? (
              <div className="flex items-center gap-2">
                <Badge tone="success">{t('Open')}</Badge>
                {canDraft && (
                  <Button
                    size="sm"
                    variant="danger"
                    onClick={() => {
                      setFormError('');
                      setClosingCash(expectedDrawerCash);
                      setClosingShift(activeShift);
                    }}
                  >
                    <IconLock size={14} />
                    {t('Close Shift (Z-Report)')}
                  </Button>
                )}
              </div>
            ) : (
              canDraft && (
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => {
                    setFormError('');
                    setOpenShiftModal(true);
                  }}
                >
                  <IconPlus size={14} />
                  {t('Open POS Shift')}
                </Button>
              )
            )
          }
        />

        {activeShift && (
          <div className="p-4 grid grid-cols-2 sm:grid-cols-5 gap-3 bg-surface-subtle/40">
            <div>
              <div className="text-[11px] text-ink-muted">{t('Opening Cash')}</div>
              <div className="text-sm font-semibold tabular-nums text-ink mt-0.5">
                {formatMoney(activeShift.opening_cash, 'AZN')}
              </div>
            </div>
            <div>
              <div className="text-[11px] text-ink-muted">{t('Cash Sales (X)')}</div>
              <div className="text-sm font-semibold tabular-nums text-success mt-0.5">
                {formatMoney(activeShift.total_cash_sales, 'AZN')}
              </div>
            </div>
            <div>
              <div className="text-[11px] text-ink-muted">{t('Card Sales (X)')}</div>
              <div className="text-sm font-semibold tabular-nums text-primary mt-0.5">
                {formatMoney(activeShift.total_card_sales, 'AZN')}
              </div>
            </div>
            <div>
              <div className="text-[11px] text-ink-muted">{t('Refunds')}</div>
              <div className="text-sm font-semibold tabular-nums text-danger mt-0.5">
                {formatMoney(activeShift.total_refunds, 'AZN')}
              </div>
            </div>
            <div>
              <div className="text-[11px] text-ink-muted">{t('Expected Drawer Cash')}</div>
              <div className="text-sm font-semibold tabular-nums text-ink mt-0.5">
                {formatMoney(expectedDrawerCash, 'AZN')}
              </div>
            </div>
          </div>
        )}
      </Card>

      {/* Last Issued Fiscal Receipt Banner */}
      {lastReceipt && (
        <Alert tone="success">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-1 text-xs">
              <div className="font-semibold flex items-center gap-2">
                <IconQrcode size={16} />
                <span>
                  {t('Fiscal Receipt Issued')}: <span className="font-mono">{lastReceipt.receipt_number}</span>
                </span>
                <Badge tone={lastReceipt.receipt_type === 'refund' ? 'warning' : 'success'}>
                  {lastReceipt.receipt_type === 'refund' ? t('Refund') : t('Sale')}
                </Badge>
              </div>
              <div>
                {t('NKA Fiscal Document ID')}:{' '}
                <code className="font-mono font-semibold bg-surface/70 px-1.5 py-0.5 rounded">
                  {lastReceipt.fiscal_document_id || '—'}
                </code>{' '}
                · {t('Total')}:{' '}
                <span className="font-semibold tabular-nums">
                  {formatMoney(lastReceipt.total_amount, lastReceipt.currency)}
                </span>{' '}
                ({t('Cash')}: {formatMoney(lastReceipt.cash_amount, lastReceipt.currency)},{' '}
                {t('Card')}: {formatMoney(lastReceipt.card_amount, lastReceipt.currency)})
              </div>
              {lastReceiptSafeQr && (
                <div>
                  <a
                    href={lastReceiptSafeQr}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 font-medium underline hover:opacity-80"
                  >
                    <IconExternalLink size={13} />
                    {t('Verify on monitoring.e-kassa.gov.az')}
                  </a>
                </div>
              )}
            </div>
            <Button size="sm" variant="secondary" onClick={() => setLastReceipt(null)}>
              {t('Dismiss')}
            </Button>
          </div>
        </Alert>
      )}

      {/* Quick POS Checkout */}
      {activeShift && canDraft && (
        <Card>
          <CardHeader
            title={t('Quick POS Checkout')}
            subtitle={t('Issue NKA-fiscalized sales or refunds with split Cash + Card payment.')}
            action={
              <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
                <button
                  type="button"
                  onClick={() => setReceiptType('sale')}
                  className={`px-3 h-8 font-medium cursor-pointer ${
                    receiptType === 'sale'
                      ? 'bg-primary text-white'
                      : 'bg-surface text-ink-muted hover:text-ink'
                  }`}
                >
                  {t('Sale')}
                </button>
                <button
                  type="button"
                  onClick={() => setReceiptType('refund')}
                  className={`px-3 h-8 font-medium cursor-pointer ${
                    receiptType === 'refund'
                      ? 'bg-danger text-white'
                      : 'bg-surface text-ink-muted hover:text-ink'
                  }`}
                >
                  {t('Refund')}
                </button>
              </div>
            }
          />
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              setCheckoutError('');
              createReceipt.mutate(activeShift.id);
            }}
            className="p-5 space-y-4"
          >
            {checkoutError && <Alert>{checkoutError}</Alert>}

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-ink">{t('Receipt Line Items')}</span>
                <Button size="sm" onClick={addLine}>
                  <IconPlus size={14} />
                  {t('Add Line')}
                </Button>
              </div>
              <div className="overflow-x-auto border border-border rounded-md">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                      <th className="px-3 py-2">{t('Item Name')}</th>
                      <th className="px-2 py-2 w-32">{t('Barcode')}</th>
                      <th className="px-2 py-2 w-24">{t('Qty')}</th>
                      <th className="px-2 py-2 w-28">{t('Unit Price')}</th>
                      <th className="px-2 py-2 w-24">{t('VAT %')}</th>
                      <th className="px-3 py-2 w-28 text-right">{t('Line Total')}</th>
                      <th className="px-2 py-2 w-10" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border text-sm">
                    {lines.map((line, idx) => (
                      <tr key={line.id}>
                        <td className="p-2">
                          <Input
                            required
                            placeholder={t('Product or service name')}
                            value={line.name}
                            onChange={(e) => updateLine(line.id, { name: e.target.value })}
                          />
                        </td>
                        <td className="p-2">
                          <Input
                            placeholder="47600001"
                            value={line.barcode}
                            onChange={(e) => updateLine(line.id, { barcode: e.target.value })}
                          />
                        </td>
                        <td className="p-2">
                          <Input
                            required
                            className="tabular-nums"
                            value={line.quantity}
                            onChange={(e) => updateLine(line.id, { quantity: e.target.value })}
                          />
                        </td>
                        <td className="p-2">
                          <Input
                            required
                            className="tabular-nums"
                            placeholder="0.00"
                            value={line.unit_price}
                            onChange={(e) => updateLine(line.id, { unit_price: e.target.value })}
                          />
                        </td>
                        <td className="p-2">
                          <Input
                            className="tabular-nums"
                            value={line.vat_rate}
                            onChange={(e) => updateLine(line.id, { vat_rate: e.target.value })}
                          />
                        </td>
                        <td className="px-3 py-2 text-right font-medium tabular-nums text-ink">
                          {formatMoney(toFixedDecimal(lineSubtotals[idx], 2), currency)}
                        </td>
                        <td className="p-2 text-right">
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={lines.length === 1}
                            onClick={() => removeLine(line.id)}
                            title={t('Remove')}
                          >
                            <IconTrash size={14} />
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Split Cash + Card Payment */}
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end pt-2 border-t border-border">
              <Field label={t('Cash Amount')}>
                <Input
                  className="tabular-nums"
                  placeholder="0.00"
                  value={cashAmount}
                  onChange={(e) => setCashAmount(e.target.value)}
                />
              </Field>
              <Field label={t('Card Amount')}>
                <Input
                  className="tabular-nums"
                  placeholder="0.00"
                  value={cardAmount}
                  onChange={(e) => setCardAmount(e.target.value)}
                />
              </Field>
              <Field label={t('Currency')}>
                <Input
                  maxLength={3}
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                />
              </Field>
              <div className="flex flex-wrap gap-1.5">
                <Button
                  size="sm"
                  onClick={() => {
                    setCashAmount(basketTotal);
                    setCardAmount('0.00');
                  }}
                >
                  {t('Full Cash')}
                </Button>
                <Button
                  size="sm"
                  onClick={() => {
                    setCashAmount('0.00');
                    setCardAmount(basketTotal);
                  }}
                >
                  {t('Full Card')}
                </Button>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-border">
              <div className="text-xs space-x-4 text-ink-muted tabular-nums">
                <span>
                  {t('Basket Total')}:{' '}
                  <strong className="text-sm text-ink">{formatMoney(basketTotal, currency)}</strong>
                </span>
                <span>
                  {t('Est. VAT')}: <strong>{formatMoney(basketVat, currency)}</strong>
                </span>
                <span>
                  {t('Tendered')}:{' '}
                  <strong
                    className={
                      parseDecimalScaled(paymentDelta) === 0n ? 'text-success' : 'text-warning'
                    }
                  >
                    {formatMoney(tenderedTotal, currency)}
                  </strong>
                </span>
              </div>
              <Button
                type="submit"
                variant={receiptType === 'refund' ? 'danger' : 'primary'}
                disabled={createReceipt.isPending}
              >
                <IconQrcode size={15} />
                {receiptType === 'refund'
                  ? t('Issue Fiscal Refund')
                  : t('Issue Fiscal Receipt (NKA)')}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Shifts History (X/Z-Reports) */}
      <Card>
        <CardHeader
          title={t('POS Shifts & X/Z-Reports')}
          subtitle={t('Click a shift row to filter its fiscal receipts below.')}
          action={
            selectedShiftFilter && (
              <Button size="sm" variant="ghost" onClick={() => setSelectedShiftFilter('')}>
                {t('All Shifts')}
              </Button>
            )
          }
        />
        {shiftsQ.isError && (
          <QueryError
            error={shiftsQ.error}
            onRetry={() => void shiftsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {shifts.length === 0 && !shiftsQ.isLoading && !shiftsQ.isError ? (
          <EmptyState
            title={t('No POS shifts yet')}
            description={t('Open a shift above to begin fiscal checkout.')}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Shift #')}</th>
                  <th className="px-4 py-2.5">{t('Terminal / NKA')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Cash Sales')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Card Sales')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Refunds')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Opening / Closing')}</th>
                  <th className="px-5 py-2.5">{t('Status')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {shifts.map((s) => {
                  const isSelected = selectedShiftFilter === s.id;
                  return (
                    <tr
                      key={s.id}
                      onClick={() => setSelectedShiftFilter(isSelected ? '' : s.id)}
                      className={`cursor-pointer ${
                        isSelected ? 'bg-primary-soft/50' : 'hover:bg-surface-subtle/60'
                      }`}
                    >
                      <td className="px-5 py-3">
                        <div className="font-mono text-xs font-semibold text-primary">
                          {s.shift_number}
                        </div>
                        <div className="text-[11px] text-ink-muted tabular-nums">
                          {formatDateTime(s.opened_at)}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <div className="font-medium text-ink">{s.terminal_code}</div>
                        <Badge tone="neutral">{s.ekassa_driver}</Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-success">
                        {formatMoney(s.total_cash_sales, 'AZN')}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-primary">
                        {formatMoney(s.total_card_sales, 'AZN')}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-danger">
                        {formatMoney(s.total_refunds, 'AZN')}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-xs text-ink-muted">
                        <div>{formatMoney(s.opening_cash, 'AZN')}</div>
                        <div>{s.closing_cash ? formatMoney(s.closing_cash, 'AZN') : '—'}</div>
                      </td>
                      <td className="px-5 py-3">
                        <Badge tone={s.status === 'open' ? 'success' : 'neutral'}>
                          {s.status === 'open' ? t('Open') : t('Closed')}
                        </Badge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Fiscal Receipts History */}
      <Card>
        <CardHeader
          title={t('Fiscal Receipts')}
          subtitle={t('NKA E-Kassa receipts with Fiscal Document IDs and QR verification links.')}
        />
        {receiptsQ.isError && (
          <QueryError
            error={receiptsQ.error}
            onRetry={() => void receiptsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {receipts.length === 0 && !receiptsQ.isLoading && !receiptsQ.isError ? (
          <EmptyState title={t('No fiscal receipts yet')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Receipt #')}</th>
                  <th className="px-4 py-2.5">{t('Type')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Cash')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Card')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Total / VAT')}</th>
                  <th className="px-4 py-2.5">{t('NKA Fiscal Document ID')}</th>
                  <th className="px-5 py-2.5 text-right">{t('E-Kassa QR')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {receipts.map((r) => {
                  const qrHref = safeUrl(r.fiscal_qr_url);
                  return (
                    <tr key={r.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3">
                        <div className="font-mono text-xs font-semibold text-ink">
                          {r.receipt_number}
                        </div>
                        <div className="text-[11px] text-ink-muted tabular-nums">
                          {formatDateTime(r.created_at)}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={r.receipt_type === 'refund' ? 'warning' : 'success'}>
                          {r.receipt_type === 'refund' ? t('Refund') : t('Sale')}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-xs text-ink">
                        {formatMoney(r.cash_amount, r.currency)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-xs text-ink">
                        {formatMoney(r.card_amount, r.currency)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums">
                        <div className="font-semibold text-ink">
                          {formatMoney(r.total_amount, r.currency)}
                        </div>
                        <div className="text-[11px] text-ink-muted">
                          {t('VAT')}: {formatMoney(r.vat_amount, r.currency)}
                        </div>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-ink-muted">
                        {r.fiscal_document_id || '—'}
                      </td>
                      <td className="px-5 py-3 text-right">
                        {qrHref ? (
                          <a
                            href={qrHref}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 h-7 px-2.5 rounded-md border border-border bg-surface text-xs font-medium text-primary hover:bg-surface-subtle transition-colors"
                          >
                            <IconQrcode size={14} />
                            {t('Verify QR')}
                            <IconExternalLink size={12} />
                          </a>
                        ) : (
                          <span className="text-xs text-ink-subtle">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Open Shift Modal */}
      <Modal
        open={openShiftModal}
        onClose={() => setOpenShiftModal(false)}
        title={t('Open POS Shift')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            openShift.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <Field label={t('Terminal Code')} required>
            <Input
              required
              placeholder="POS-01"
              value={terminalCode}
              onChange={(e) => setTerminalCode(e.target.value)}
            />
          </Field>
          <Field label={t('NKA E-Kassa Driver')} required>
            <Select
              value={ekassaDriver}
              onChange={(e) => setEkassaDriver(e.target.value as EkassaDriver)}
            >
              {EKASSA_DRIVERS.map((d) => (
                <option key={d.value} value={d.value}>
                  {d.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t('Opening Cash (AZN)')} required>
            <Input
              required
              className="tabular-nums"
              value={openingCash}
              onChange={(e) => setOpeningCash(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setOpenShiftModal(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={openShift.isPending}>
              {t('Open Shift')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Close Shift (Z-Report) Modal */}
      <Modal
        open={closingShift !== null}
        onClose={() => setClosingShift(null)}
        title={t('Close POS Shift (Z-Report)')}
      >
        {closingShift && (
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              setFormError('');
              closeShift.mutate();
            }}
            className="space-y-4"
          >
            {formError && <Alert>{formError}</Alert>}
            <div className="rounded-md border border-border bg-surface-subtle p-3.5 space-y-2 text-xs">
              <div className="font-semibold text-ink">
                {closingShift.shift_number} · {closingShift.terminal_code} ({closingShift.ekassa_driver})
              </div>
              <div className="grid grid-cols-2 gap-2 tabular-nums">
                <div>
                  <span className="text-ink-muted">{t('Opening Cash')}:</span>{' '}
                  <strong>{formatMoney(closingShift.opening_cash, 'AZN')}</strong>
                </div>
                <div>
                  <span className="text-ink-muted">{t('Cash Sales')}:</span>{' '}
                  <strong className="text-success">
                    {formatMoney(closingShift.total_cash_sales, 'AZN')}
                  </strong>
                </div>
                <div>
                  <span className="text-ink-muted">{t('Card Sales')}:</span>{' '}
                  <strong className="text-primary">
                    {formatMoney(closingShift.total_card_sales, 'AZN')}
                  </strong>
                </div>
                <div>
                  <span className="text-ink-muted">{t('Refunds')}:</span>{' '}
                  <strong className="text-danger">
                    {formatMoney(closingShift.total_refunds, 'AZN')}
                  </strong>
                </div>
              </div>
            </div>
            <Field label={t('Counted Closing Cash (AZN)')} required>
              <Input
                required
                className="tabular-nums"
                value={closingCash}
                onChange={(e) => setClosingCash(e.target.value)}
              />
            </Field>
            <div className="flex justify-end gap-2 pt-3 border-t border-border">
              <Button onClick={() => setClosingShift(null)}>{t('Cancel')}</Button>
              <Button type="submit" variant="danger" disabled={closeShift.isPending}>
                <IconLock size={14} />
                {t('Finalize Z-Report & Close')}
              </Button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}
