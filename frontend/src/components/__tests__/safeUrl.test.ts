import { describe, expect, it } from 'vitest';
import { safeUrl } from '../safeUrl';

describe('safeUrl', () => {
  it('allows valid http and https URLs', () => {
    expect(safeUrl('https://polito.it/programs')).toBe('https://polito.it/programs');
    expect(safeUrl('  http://example.edu/admissions?year=2027  ')).toBe(
      'http://example.edu/admissions?year=2027',
    );
  });

  it('blocks XSS protocols and invalid URLs', () => {
    expect(safeUrl('javascript:alert(1)')).toBeNull();
    expect(safeUrl('JAVASCRIPT:alert(document.cookie)')).toBeNull();
    expect(safeUrl('data:text/html,<script>alert(1)</script>')).toBeNull();
    expect(safeUrl('vbscript:msgbox(1)')).toBeNull();
    expect(safeUrl('file:///etc/passwd')).toBeNull();
    expect(safeUrl('not a url')).toBeNull();
    expect(safeUrl('')).toBeNull();
    expect(safeUrl(null)).toBeNull();
    expect(safeUrl(undefined)).toBeNull();
  });
});
