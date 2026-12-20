import { describe, expect, it } from 'vitest';
import {
  addDecimals,
  calcTaxAmount,
  formatDecimal,
  formatMoney,
  isPositiveDecimal,
  isZeroDecimal,
  mulDecimals,
  subDecimals,
  sumByCurrency,
  sumDecimals,
  toFixedDecimal,
} from '../money';

describe('money exact decimal helpers', () => {
  it('avoids IEEE-754 floating point drift on addition and subtraction', () => {
    expect(addDecimals('0.1', '0.2')).toBe('0.30');
    expect(subDecimals('0.3', '0.1')).toBe('0.20');
    expect(sumDecimals(['0.1', '0.2', '0.3', '1000000000000.05'])).toBe('1000000000000.65');
    expect(subDecimals('1234.56', '1234.560000')).toBe('0.00');
  });

  it('handles negative values and subtraction producing negative difference', () => {
    expect(subDecimals('10.00', '25.50')).toBe('-15.50');
    expect(addDecimals('-5.25', '2.25')).toBe('-3.00');
    expect(formatDecimal('-1234567.89')).toBe('-1,234,567.89');
  });

  it('multiplies and computes tax exactly', () => {
    expect(mulDecimals('3', '19.99')).toBe('59.97');
    expect(mulDecimals('0.1', '0.2')).toBe('0.02');
    expect(calcTaxAmount('100.00', '18')).toBe('18.00');
    expect(calcTaxAmount('59.97', '18')).toBe('10.7946');
    expect(toFixedDecimal('10.7946', 2)).toBe('10.79');
    expect(toFixedDecimal('10.795', 2)).toBe('10.80');
  });

  it('checks sign predicates and formats money safely', () => {
    expect(isZeroDecimal('0.000000')).toBe(true);
    expect(isZeroDecimal('')).toBe(true);
    expect(isZeroDecimal('0.000001')).toBe(false);
    expect(isPositiveDecimal('0.01')).toBe(true);
    expect(isPositiveDecimal('0')).toBe(false);
    expect(isPositiveDecimal('-5')).toBe(false);
    expect(formatMoney('12345.6', 'AZN')).toBe('12,345.60 AZN');
    expect(formatDecimal('12.345600')).toBe('12.3456');
  });

  it('groups and sums amounts separately per currency without mixing currencies', () => {
    const invoices = [
      { amount_due: '100.10', currency: 'AZN' },
      { amount_due: '50.25', currency: 'USD' },
      { amount_due: '200.20', currency: 'azn' },
      { amount_due: '19.75', currency: 'USD' },
      { amount_due: '10.00', currency: 'EUR' },
    ];
    expect(
      sumByCurrency(
        invoices,
        (i) => i.amount_due,
        (i) => i.currency,
      ),
    ).toEqual([
      { currency: 'AZN', total: '300.30' },
      { currency: 'USD', total: '70.00' },
      { currency: 'EUR', total: '10.00' },
    ]);
  });
});
