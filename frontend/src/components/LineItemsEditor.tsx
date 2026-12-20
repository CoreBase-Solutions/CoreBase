import { IconPlus, IconTrash } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import { useT } from '../i18n';
import {
  addDecimals,
  calcTaxAmount,
  formatMoney,
  mulDecimals,
  toFixedDecimal,
} from './money';
import { Button, Input } from './ui';

let lineUidCounter = 0;

export function nextLineUid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  lineUidCounter += 1;
  return `line-${lineUidCounter}`;
}

export interface DraftLine {
  _uid: string;
  item_code: string;
  description: string;
  unit: string;
  quantity: string;
  unit_price: string;
  tax_rate: string;
}

export function emptyDraftLine(defaultTaxRate = '18'): DraftLine {
  return {
    _uid: nextLineUid(),
    item_code: '',
    description: '',
    unit: 'EA',
    quantity: '1',
    unit_price: '0.00',
    tax_rate: defaultTaxRate,
  };
}

interface LineItemsEditorProps {
  lines: DraftLine[];
  onChange: (next: DraftLine[]) => void;
  permissions?: string[];
  currency?: string;
  partyId?: string;
  defaultTaxRate?: string;
}

export function LineItemsEditor({
  lines,
  onChange,
  permissions = [],
  currency = 'AZN',
  partyId,
  defaultTaxRate = '18',
}: LineItemsEditorProps) {
  const { t } = useT();
  const canProducts = permissions.includes('inventory.product.read');
  const canPrices = permissions.includes('sales.price.read');

  const productsQ = useQuery({
    queryKey: ['inventory', 'products', 'picker'],
    enabled: canProducts,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/inventory/products', {
        params: { query: { limit: 100 } },
      });
      if (error) throw error;
      return data.items;
    },
  });

  const pricesQ = useQuery({
    queryKey: ['sales', 'prices', 'picker'],
    enabled: canPrices,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/sales/prices', {
        params: { query: { limit: 100 } },
      });
      if (error) throw error;
      return data.items;
    },
  });

  const products = productsQ.data ?? [];
  const prices = pricesQ.data ?? [];

  function updateField(uid: string, field: Exclude<keyof DraftLine, '_uid'>, value: string) {
    onChange(lines.map((ln) => (ln._uid === uid ? { ...ln, [field]: value } : ln)));
  }

  function applyProduct(uid: string, sku: string) {
    const prod = products.find((p) => p.sku === sku);
    if (!prod) return;
    const normCur = currency.trim().toUpperCase();
    // Prefer customer-specific price in currency, then general price in currency
    const priceMatch =
      prices.find(
        (pr) =>
          pr.is_active &&
          pr.item_code === prod.sku &&
          pr.currency === normCur &&
          partyId &&
          pr.party_id === partyId,
      ) ??
      prices.find(
        (pr) =>
          pr.is_active &&
          pr.item_code === prod.sku &&
          pr.currency === normCur &&
          !pr.party_id,
      );

    onChange(
      lines.map((ln) =>
        ln._uid === uid
          ? {
              ...ln,
              item_code: prod.sku,
              description: prod.name,
              unit: prod.unit,
              unit_price: priceMatch ? toFixedDecimal(priceMatch.unit_price, 2) : ln.unit_price,
              tax_rate: ln.tax_rate || defaultTaxRate,
            }
          : ln,
      ),
    );
  }

  function addLine() {
    onChange([...lines, emptyDraftLine(defaultTaxRate)]);
  }

  function removeLine(uid: string) {
    if (lines.length <= 1) return;
    onChange(lines.filter((ln) => ln._uid !== uid));
  }

  // Live preview totals using exact scaled integer math (matching server-side Decimal)
  let subtotal = '0.00';
  let taxTotal = '0.00';
  for (const ln of lines) {
    const sub = mulDecimals(ln.quantity, ln.unit_price);
    const lineTax = calcTaxAmount(sub, ln.tax_rate);
    subtotal = addDecimals(subtotal, sub);
    taxTotal = addDecimals(taxTotal, lineTax);
  }
  const grandTotal = addDecimals(subtotal, taxTotal);

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-ink">{t('Lines')}</span>
        <Button size="sm" onClick={addLine}>
          <IconPlus size={14} />
          {t('Add line')}
        </Button>
      </div>

      <div className="border border-border rounded-md overflow-x-auto">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="bg-surface-subtle border-b border-border text-[11px] uppercase text-ink-muted whitespace-nowrap">
              {products.length > 0 && <th className="px-2 py-2 w-36">{t('Product')}</th>}
              <th className="px-2 py-2 w-24">{t('Code')}</th>
              <th className="px-2 py-2 min-w-[180px]">{t('Description')} *</th>
              <th className="px-2 py-2 w-16">{t('Unit')}</th>
              <th className="px-2 py-2 w-20">{t('Quantity')} *</th>
              <th className="px-2 py-2 w-24">{t('Price')} *</th>
              <th className="px-2 py-2 w-20">{t('Tax %')}</th>
              <th className="px-2 py-2 w-9" />
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {lines.map((ln) => (
              <tr key={ln._uid}>
                {products.length > 0 && (
                  <td className="p-1.5">
                    <select
                      aria-label="Pick product"
                      value={products.some((p) => p.sku === ln.item_code) ? ln.item_code : ''}
                      onChange={(e) => applyProduct(ln._uid, e.target.value)}
                      className="w-full h-8 rounded-md border border-border-strong bg-surface px-1.5 text-xs text-ink"
                    >
                      <option value="">{t('Pick product…')}</option>
                      {products.map((p) => (
                        <option key={p.id} value={p.sku}>
                          {p.sku} · {p.name}
                        </option>
                      ))}
                    </select>
                  </td>
                )}
                <td className="p-1.5">
                  <Input
                    className="h-8 text-xs px-2 font-mono"
                    placeholder="SKU"
                    value={ln.item_code}
                    onChange={(e) => updateField(ln._uid, 'item_code', e.target.value)}
                  />
                </td>
                <td className="p-1.5">
                  <Input
                    required
                    className="h-8 text-xs px-2"
                    placeholder="Item or service description"
                    value={ln.description}
                    onChange={(e) => updateField(ln._uid, 'description', e.target.value)}
                  />
                </td>
                <td className="p-1.5">
                  <Input
                    required
                    className="h-8 text-xs px-2"
                    value={ln.unit}
                    onChange={(e) => updateField(ln._uid, 'unit', e.target.value)}
                  />
                </td>
                <td className="p-1.5">
                  <Input
                    required
                    className="h-8 text-xs px-2 tabular-nums"
                    value={ln.quantity}
                    onChange={(e) => updateField(ln._uid, 'quantity', e.target.value)}
                  />
                </td>
                <td className="p-1.5">
                  <Input
                    required
                    className="h-8 text-xs px-2 tabular-nums"
                    value={ln.unit_price}
                    onChange={(e) => updateField(ln._uid, 'unit_price', e.target.value)}
                  />
                </td>
                <td className="p-1.5">
                  <Input
                    required
                    className="h-8 text-xs px-2 tabular-nums"
                    value={ln.tax_rate}
                    onChange={(e) => updateField(ln._uid, 'tax_rate', e.target.value)}
                  />
                </td>
                <td className="p-1.5 text-center">
                  <button
                    type="button"
                    disabled={lines.length <= 1}
                    onClick={() => removeLine(ln._uid)}
                    aria-label="Remove line"
                    className="p-1 text-ink-muted hover:text-danger disabled:opacity-30 cursor-pointer"
                  >
                    <IconTrash size={14} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex justify-end pt-1">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs tabular-nums text-ink-muted">
          <span>
            {t('Subtotal')}:{' '}
            <strong className="text-ink">{formatMoney(toFixedDecimal(subtotal, 2), currency)}</strong>
          </span>
          <span>
            {t('Tax')}:{' '}
            <strong className="text-ink">{formatMoney(toFixedDecimal(taxTotal, 2), currency)}</strong>
          </span>
          <span className="text-sm">
            {t('Total')}:{' '}
            <strong className="text-primary">
              {formatMoney(toFixedDecimal(grandTotal, 2), currency)}
            </strong>
          </span>
        </div>
      </div>
    </div>
  );
}
