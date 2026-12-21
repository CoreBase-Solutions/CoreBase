import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { I18nProvider, az, formatDateForLocale, formatDateTimeForLocale, useT } from '../index';

function LocaleProbe() {
  const { locale, setLocale, t } = useT();
  return (
    <div>
      <span data-testid="locale">{locale}</span>
      <span data-testid="label">{t('Document Vault')}</span>
      <button type="button" onClick={() => setLocale('az')}>
        AZ
      </button>
    </div>
  );
}

describe('i18n completeness and locale sync', () => {
  it('contains Azerbaijani translations for all critical Education, Sales, and Core UI keys', () => {
    const requiredKeys = [
      'Document Vault',
      'Document Readiness',
      'Populate Standard Checklist',
      'Search student name, STU ref, school…',
      'No students yet',
      'School & GPA',
      'Intake & Subject',
      'Exam Scores',
      'No exam scores recorded yet (IELTS, SAT, TOEFL, DİM, YKS).',
      'No courses created yet',
      'No class groups scheduled',
      'Agreed Fee (optional)',
      'Course default',
      'No partner universities yet',
      'Search university or city…',
      'Show All Programs',
      'QS Ranking',
      'Commission %',
      'Annual Tuition',
      'Living / Month',
      'Filter student, university…',
      'No university applications yet',
      'Fit: N/A',
      'Not Run',
      'Delivery Act',
      'Valued',
      'Unvalued',
      'Delivering Party (Supplier)',
      'Receiving Party (Customer)',
      'Product / Service',
      'Quotation',
      'Invoice',
      'Credit Note',
      'Navigation',
      'Retry',
      'Invalid',
      'Checking…',
      'Offline',
      'Degraded',
      'Processing…',
      'Issue Invoice',
      'Void Invoice',
      'Issue Credit Note',
      'Post Vendor Bill',
      'Close Fiscal Period',
      'Post Journal Entry',
      'Reverse Journal Entry',
      'Deactivate User',
      'Revoke Role Assignment',
      'Delete Attachment',
      'Delete Exam Score',
      'Delete Student Document',
      'Archive Price',
      'Reverse Stock Document',
      // Faza 1A keys
      'New Product',
      'Product Type',
      'Storable',
      'Service',
      'Consumable',
      'Valuation Method',
      'Barcode',
      'Inventory Valuation',
      'All warehouses',
      'Total Quantity',
      'Total Value',
      'Valued Positions',
      'Unit Cost',
      'Auto-GL',
      'Auto-GL & Defaults',
      'Auto-Configure from AZ CoA',
      'Auto-Post Enabled',
      'Auto-Post Mode',
      'Default Journal',
      'Cost Centers',
      'Add Cost Center',
      'Close Fiscal Year',
      'Date From',
      'Date To',
      'FX Rate',
      'Auto from CBAR',
      'Debit',
      'Credit',
      'Base Debit',
      'Base Credit',
      'Balanced',
      'Out of balance',
      'Out of Balance',
      'Delete Draft',
      'Delete Draft Entry',
      'View Lines',
      'Account Activity',
    ];

    for (const key of requiredKeys) {
      expect(az[key], `Missing az translation for "${key}"`).toBeTruthy();
    }
  });

  it('syncs document.documentElement.lang when switching locale', () => {
    render(
      <I18nProvider>
        <LocaleProbe />
      </I18nProvider>,
    );

    expect(document.documentElement.lang).toBe('en');
    expect(screen.getByTestId('label')).toHaveTextContent('Document Vault');

    fireEvent.click(screen.getByRole('button', { name: 'AZ' }));

    expect(document.documentElement.lang).toBe('az');
    expect(screen.getByTestId('label')).toHaveTextContent('Sənəd bazası');
  });

  it('formats dates and timestamps cleanly without throwing on invalid input', () => {
    expect(formatDateForLocale('2026-05-15T10:30:00Z', 'en')).not.toBe('—');
    expect(formatDateForLocale('2026-05-15T10:30:00Z', 'az')).not.toBe('—');
    expect(formatDateTimeForLocale('2026-05-15T10:30:00Z', 'az')).not.toBe('—');
    expect(formatDateForLocale(null, 'en')).toBe('—');
    expect(formatDateForLocale('invalid-date', 'en')).toBe('invalid-date');
  });
});
