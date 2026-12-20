const SCALE = 6;
const SCALE_FACTOR = 10n ** BigInt(SCALE);

/**
 * Parse a decimal string/number into an exact scaled BigInt (default 10^6, matching NUMERIC(20,6)).
 * Returns 0n for empty or non-numeric inputs.
 */
export function parseDecimalScaled(
  raw: string | number | null | undefined,
  scale = SCALE,
): bigint {
  if (raw === null || raw === undefined) return 0n;
  const trimmed = String(raw).trim().replace(/,/g, '');
  if (!trimmed) return 0n;
  const match = /^([+-])?(\d+)(?:\.(\d*))?$/.exec(trimmed) ?? /^([+-])?()\.(\d+)$/.exec(trimmed);
  if (!match) return 0n;
  const sign = match[1] === '-' ? -1n : 1n;
  const intPart = match[2] || '0';
  const fracRaw = match[3] || '';
  const factor = 10n ** BigInt(scale);

  if (fracRaw.length <= scale) {
    const fracPadded = fracRaw.padEnd(scale, '0');
    return sign * (BigInt(intPart) * factor + BigInt(fracPadded || '0'));
  }

  // Round half-away-from-zero if input has more fractional digits than scale
  const truncated = fracRaw.slice(0, scale);
  const nextDigit = Number(fracRaw[scale] ?? '0');
  let mag = BigInt(intPart) * factor + BigInt(truncated || '0');
  if (nextDigit >= 5) mag += 1n;
  return sign * mag;
}

/**
 * Format a scaled BigInt back into a plain canonical decimal string (no thousands separators).
 */
export function formatScaledDecimal(
  value: bigint,
  scale = SCALE,
  minDecimals = 2,
): string {
  const negative = value < 0n;
  const mag = negative ? -value : value;
  const factor = 10n ** BigInt(scale);
  const intPart = mag / factor;
  const fracPart = (mag % factor).toString().padStart(scale, '0');
  const trimmedFrac = fracPart.replace(/0+$/, '');
  const finalFrac =
    trimmedFrac.length <= minDecimals ? trimmedFrac.padEnd(minDecimals, '0') : trimmedFrac;
  const sign = negative && mag !== 0n ? '-' : '';
  return finalFrac.length > 0 ? `${sign}${intPart.toString()}.${finalFrac}` : `${sign}${intPart.toString()}`;
}

/**
 * Round a scaled BigInt to a target decimal precision (half-away-from-zero) and return plain string.
 */
export function roundScaledDecimal(
  value: bigint,
  decimals = 2,
  scale = SCALE,
): string {
  if (decimals >= scale) return formatScaledDecimal(value, scale, decimals);
  const shift = 10n ** BigInt(scale - decimals);
  const negative = value < 0n;
  const mag = negative ? -value : value;
  const half = shift / 2n;
  const roundedUnits = (mag + half) / shift;
  const factor = 10n ** BigInt(decimals);
  const intPart = roundedUnits / factor;
  const fracPart = (roundedUnits % factor).toString().padStart(decimals, '0');
  const sign = negative && roundedUnits !== 0n ? '-' : '';
  return decimals > 0 ? `${sign}${intPart.toString()}.${fracPart}` : `${sign}${intPart.toString()}`;
}

/**
 * Exact decimal addition without floating-point drift.
 */
export function addDecimals(
  a: string | number | null | undefined,
  b: string | number | null | undefined,
): string {
  return formatScaledDecimal(parseDecimalScaled(a) + parseDecimalScaled(b));
}

/**
 * Exact decimal subtraction (a - b) without floating-point drift.
 */
export function subDecimals(
  a: string | number | null | undefined,
  b: string | number | null | undefined,
): string {
  return formatScaledDecimal(parseDecimalScaled(a) - parseDecimalScaled(b));
}

/**
 * Exact sum of a list of decimal values without floating-point drift.
 */
export function sumDecimals(values: ReadonlyArray<string | number | null | undefined>): string {
  let total = 0n;
  for (const v of values) {
    total += parseDecimalScaled(v);
  }
  return formatScaledDecimal(total);
}

/**
 * Exact decimal multiplication (a * b), rounded half-away-from-zero at 6 decimal places.
 */
export function mulDecimals(
  a: string | number | null | undefined,
  b: string | number | null | undefined,
): string {
  const prod = parseDecimalScaled(a) * parseDecimalScaled(b);
  const negative = prod < 0n;
  const mag = negative ? -prod : prod;
  const half = SCALE_FACTOR / 2n;
  const scaled = (mag + half) / SCALE_FACTOR;
  return formatScaledDecimal(negative ? -scaled : scaled);
}

/**
 * Compute exact tax amount: (subtotal * taxRatePercent) / 100.
 */
export function calcTaxAmount(
  subtotal: string | number | null | undefined,
  taxRatePercent: string | number | null | undefined,
): string {
  const denom = SCALE_FACTOR * 100n;
  const prod = parseDecimalScaled(subtotal) * parseDecimalScaled(taxRatePercent);
  const negative = prod < 0n;
  const mag = negative ? -prod : prod;
  const half = denom / 2n;
  const scaled = (mag + half) / denom;
  return formatScaledDecimal(negative ? -scaled : scaled);
}

/**
 * Format a decimal string to fixed decimal places without converting through float.
 */
export function toFixedDecimal(
  raw: string | number | null | undefined,
  decimals = 2,
): string {
  return roundScaledDecimal(parseDecimalScaled(raw), decimals);
}

export function isPositiveDecimal(raw: string | number | null | undefined): boolean {
  return parseDecimalScaled(raw) > 0n;
}

export function isZeroDecimal(raw: string | number | null | undefined): boolean {
  return parseDecimalScaled(raw) === 0n;
}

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

/**
 * Group and sum monetary amounts by normalized currency code without ever mixing currencies.
 */
export function sumByCurrency<T>(
  items: ReadonlyArray<T>,
  getAmount: (item: T) => string | number | null | undefined,
  getCurrency: (item: T) => string | null | undefined,
  fallbackCurrency = 'AZN',
): Array<{ currency: string; total: string }> {
  const totals = new Map<string, bigint>();
  for (const item of items) {
    const rawCur = getCurrency(item)?.trim().toUpperCase();
    const cur = rawCur || fallbackCurrency;
    totals.set(cur, (totals.get(cur) ?? 0n) + parseDecimalScaled(getAmount(item)));
  }
  return Array.from(totals.entries()).map(([currency, scaled]) => ({
    currency,
    total: formatScaledDecimal(scaled),
  }));
}
