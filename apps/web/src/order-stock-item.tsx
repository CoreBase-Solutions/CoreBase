import { useLanguage } from './language';
import { useRef, useState } from 'react';
import { CatalogPicker } from './inventory-picker';
import type { DocumentLine } from './money';

export function OrderStockItem({
  lines,
  onChange,
}: {
  lines: DocumentLine[];
  onChange: (lines: DocumentLine[]) => void;
}) {
  const { t } = useLanguage();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState('');
  const trigger = useRef<HTMLButtonElement>(null);
  const blank = lines.findIndex(
    (line) =>
      line.product_code === '' &&
      line.unit_of_measure === 'each' &&
      line.quantity === '1' &&
      line.unit_price === '',
  );
  const full = blank === -1 && lines.length >= 200;

  function close() {
    setOpen(false);
    setError('');
    trigger.current?.focus();
  }

  return (
    <div>
      <button
        ref={trigger}
        type="button"
        className="secondary"
        aria-expanded={open}
        disabled={full && !open}
        onClick={() => {
          if (open) close();
          else setOpen(true);
        }}
      >
        {open ? t('Close product picker') : t('Add Inventory item')}
      </button>
      {open && (
        <>
          <CatalogPicker
            kind="products"
            fieldLabel="Inventory product"
            value={null}
            onChange={(item) => {
              if (!item || full) return;
              const unit = item.unit_of_measure;
              if (!unit || unit !== unit.trim() || item.code !== item.code.trim()) {
                setError(
                  'This product’s code or stock unit needs to be corrected in Inventory before it can be copied.',
                );
                return;
              }
              const line = {
                product_code: item.code,
                unit_of_measure: unit,
                quantity: '1',
                unit_price: '',
              };
              onChange(
                blank === -1
                  ? [...lines, line]
                  : lines.map((row, index) => (index === blank ? line : row)),
              );
              close();
            }}
          />
          {full && <p>{t('This document already has 200 items.')}</p>}
          {error && <p role="alert">{t(error)}</p>}
        </>
      )}
    </div>
  );
}
