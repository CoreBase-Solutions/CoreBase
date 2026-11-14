// Decimal strings in, BigInt arithmetic throughout. Inputs match NUMERIC(20,6).
export type DocumentLine = {
  product_code: string;
  unit_of_measure: string;
  quantity: string;
  unit_price: string;
};

export function uppercaseCurrencyInput(value: string): string {
  return value.replace(/[a-z]/g, (letter) => letter.toUpperCase());
}

export function scaled(value: string): bigint {
  const match = /^(\d{1,14})(?:\.(\d{1,6}))?$/.exec(value.trim());
  if (!match) throw new Error('Use a positive number with up to 14 whole and 6 decimal digits.');
  const result = BigInt(match[1]) * 1_000_000n + BigInt((match[2] ?? '').padEnd(6, '0'));
  if (result <= 0n) throw new Error('Enter a number greater than zero.');
  return result;
}

export function decimal(value: bigint, scale = 12): string {
  const digits = value.toString().padStart(scale + 1, '0');
  const fraction = digits.slice(-scale).replace(/0+$/, '');
  return `${digits.slice(0, -scale)}.${fraction.padEnd(2, '0')}`;
}

export function lineTotal(line: DocumentLine): bigint {
  return scaled(line.quantity) * scaled(line.unit_price);
}

export function total(lines: DocumentLine[]): string {
  return decimal(lines.reduce((sum, line) => sum + lineTotal(line), 0n));
}

// Display canonical decimal strings without converting through a JS number.
export function displayDecimal(value: string, minimumFractionDigits = 0, language = 'en'): string {
  const [whole, fraction = ''] = value.split('.');
  const digits = fraction.replace(/0+$/, '').padEnd(minimumFractionDigits, '0');
  const separator = language === 'az' ? ',' : '.';
  return digits ? `${whole}${separator}${digits}` : whole;
}

export function lineErrors(line: DocumentLine): Record<string, string> {
  const errors: Record<string, string> = {};
  if (!line.product_code.trim()) errors.product_code = 'Enter an item.';
  if (!line.unit_of_measure.trim()) errors.unit_of_measure = 'Enter a unit.';
  for (const field of ['quantity', 'unit_price'] as const) {
    try {
      scaled(line[field]);
    } catch (e) {
      errors[field] = (e as Error).message;
    }
  }
  return errors;
}
