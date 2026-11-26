import { IconPlus, IconTrash } from '@tabler/icons-react';
import { Button, Input } from './ui';

export interface DraftLine {
  item_code: string;
  description: string;
  unit: string;
  quantity: string;
  unit_price: string;
  tax_rate: string;
}

export function emptyDraftLine(): DraftLine {
  return {
    item_code: '',
    description: '',
    unit: 'EA',
    quantity: '1',
    unit_price: '0.00',
    tax_rate: '18',
  };
}

interface LineItemsEditorProps {
  lines: DraftLine[];
  onChange: (next: DraftLine[]) => void;
}

export function LineItemsEditor({ lines, onChange }: LineItemsEditorProps) {
  function updateField(index: number, field: keyof DraftLine, value: string) {
    onChange(lines.map((ln, idx) => (idx === index ? { ...ln, [field]: value } : ln)));
  }

  function addLine() {
    onChange([...lines, emptyDraftLine()]);
  }

  function removeLine(index: number) {
    if (lines.length <= 1) return;
    onChange(lines.filter((_, idx) => idx !== index));
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-ink">Line items</span>
        <Button size="sm" onClick={addLine}>
          <IconPlus size={14} />
          Add line
        </Button>
      </div>

      <div className="border border-border rounded-md overflow-x-auto">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="bg-surface-subtle border-b border-border text-[11px] uppercase text-ink-muted">
              <th className="px-2 py-2 w-24">Code</th>
              <th className="px-2 py-2">Description *</th>
              <th className="px-2 py-2 w-16">Unit</th>
              <th className="px-2 py-2 w-20">Qty *</th>
              <th className="px-2 py-2 w-24">Price *</th>
              <th className="px-2 py-2 w-16">Tax %</th>
              <th className="px-2 py-2 w-9" />
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {lines.map((ln, idx) => (
              <tr key={idx}>
                <td className="p-1.5">
                  <Input
                    className="h-8 text-xs px-2"
                    placeholder="SKU"
                    value={ln.item_code}
                    onChange={(e) => updateField(idx, 'item_code', e.target.value)}
                  />
                </td>
                <td className="p-1.5">
                  <Input
                    required
                    className="h-8 text-xs px-2"
                    placeholder="Item or service description"
                    value={ln.description}
                    onChange={(e) => updateField(idx, 'description', e.target.value)}
                  />
                </td>
                <td className="p-1.5">
                  <Input
                    required
                    className="h-8 text-xs px-2"
                    value={ln.unit}
                    onChange={(e) => updateField(idx, 'unit', e.target.value)}
                  />
                </td>
                <td className="p-1.5">
                  <Input
                    required
                    className="h-8 text-xs px-2 tabular-nums"
                    value={ln.quantity}
                    onChange={(e) => updateField(idx, 'quantity', e.target.value)}
                  />
                </td>
                <td className="p-1.5">
                  <Input
                    required
                    className="h-8 text-xs px-2 tabular-nums"
                    value={ln.unit_price}
                    onChange={(e) => updateField(idx, 'unit_price', e.target.value)}
                  />
                </td>
                <td className="p-1.5">
                  <Input
                    required
                    className="h-8 text-xs px-2 tabular-nums"
                    value={ln.tax_rate}
                    onChange={(e) => updateField(idx, 'tax_rate', e.target.value)}
                  />
                </td>
                <td className="p-1.5 text-center">
                  <button
                    type="button"
                    disabled={lines.length <= 1}
                    onClick={() => removeLine(idx)}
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
    </div>
  );
}
