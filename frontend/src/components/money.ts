/**
 * Format an exact decimal string for display without losing non-zero precision.
 * Never converts monetary values through floating-point arithmetic.
 */
export function formatDecimal(raw: string | number | null | undefined): string {
  if (raw === null || raw === undefined) return '0.00';
  const str = String(raw).trim();
  if (!str) return '0.00';
  const negative = str.startsWith('-');
  const unsigned = negative ? str.slice(1) : str;
  const [intPartRaw, fracPartRaw = ''] = unsigned.split('.');
  const intPart = intPartRaw.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  const trimmedFrac = fracPartRaw.replace(/0+$/, '');
  const fracPart = trimmedFrac.length <= 2 ? trimmedFrac.padEnd(2, '0') : trimmedFrac;
  return `${negative ? '-' : ''}${intPart}.${fracPart}`;
}

export function formatMoney(raw: string | number | null | undefined, currency: string): string {
  return `${formatDecimal(raw)} ${currency}`;
}
