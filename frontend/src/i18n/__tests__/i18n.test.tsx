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
      // Faza 1B keys
      'Post',
      'Issue',
      'Confirm',
      'Verify',
      'Export Excel',
      'Download PDF',
      'Command Palette',
      'Jump to page or module…',
      'No matching pages found.',
      'Navigate',
      'Close',
      'Authenticator code (2FA, optional)',
      'Two-Factor Authentication (TOTP MFA)',
      'Protect your account with a 6-digit authenticator app code on sign in.',
      'Secret Key',
      'Authenticator URI',
      'Copy',
      'Copied to clipboard.',
      'Could not copy to clipboard.',
      'Verification Code (6 digits)',
      'Set up 2FA',
      'Enable 2FA',
      'Disable 2FA',
      'Current 6-digit code',
      'Add the secret to your authenticator app, then enter the 6-digit code.',
      'Two-factor authentication enabled.',
      'Two-factor authentication disabled.',
      'Two-factor authentication is active. Enter a current 6-digit code to disable it.',
      'Active Sessions',
      'Devices currently signed in to your account.',
      'Sign out all devices',
      'Are you sure you want to revoke all active sessions? You will be signed out on this device as well.',
      'Device / User Agent',
      'IP Address',
      'Created',
      'Current',
      'Session revoked.',
      'Signed out from all devices.',
      'Updates your password and revokes other active sessions.',
      'Open AR Receivables',
      'Pending Approvals',
      'Awaiting decision',
      'Overdue',
      // Faza 2 keys
      'Treasury & Cash',
      'AZ 2026 Tax & Reports',
      'Cashbook (Kassa)',
      'Bank-Client',
      'Expenses & Business Trips',
      'Cash Registers',
      'New Cash Register',
      'Cash Vouchers (KMO / KMI)',
      'KMO (Cash-In)',
      'KMI (Cash-Out)',
      'Cashless Law Limit Warning',
      'Bank Accounts',
      'New Bank Account',
      'Import CSV Statement',
      'Reconcile',
      'Ignore',
      'New Advance / Business Trip',
      'Business Trip (Ezamiyyət)',
      'Cash Advance (Avans)',
      'Add Expense Item',
      'Submit',
      'Settle',
      '200,000 AZN VAT Registration Threshold Monitor',
      'Art. 175 VAT Summary (e-Qaimə & Deposit Eligibility)',
      'Download Tax Return XLSX',
      'VOEN Validator',
      'Withholding Tax (ÖMV) Calculator',
      'Profit Tax & 75% Micro-Enterprise Relief Calculator',
      'General Ledger',
      'IAS 7 Cash Flow Statement',
      'Party Reconciliation Act (Akt Sverki)',
      'Export e-Qaimə XML',
      'Import e-Qaimə XML',
      'VAT Deposit Amount (Art. 175)',
      // Faza 3 keys — HR Core & 2026–2028 AZ Payroll
      'HR & Payroll',
      'Employees & Org Structure',
      'Timesheets',
      'Payroll Runs',
      '2026–2028 Payroll Calculator',
      'Departments',
      'New Department',
      'Positions (Staffing Table)',
      'New Position',
      'FTE Units',
      'Base Salary',
      'Employees',
      'New Employee',
      'Edit Employee',
      'Employee Code',
      'FIN Code',
      'SSN Number',
      'Bank IBAN',
      'Private Non-Oil',
      'State / Oil-Gas',
      'Tax Exemption (AZN)',
      'Gross Salary',
      'Contract Type',
      'Workplace Type',
      'Hire Date',
      'ƏMAS JSON',
      'ƏMAS Contract Payload (e-Sosial)',
      'Order PDF',
      'Employment Order PDF',
      'Hire Order',
      'Transfer Order',
      'Termination Order',
      'AZ Production Calendar',
      'Working Days Norm',
      'Public Holidays',
      'Monthly Timesheets',
      'Record Timesheet',
      'Worked Days',
      'Vacation Days',
      'Sick Days (Employer)',
      'Sick Days (DSMF)',
      'Unpaid Leave Days',
      'Calculate Monthly Payroll',
      'Calculate Payroll',
      'Approve Run',
      'Approve Payroll Run',
      'Vahid Bəyannamə XLSX',
      'Bank Registry CSV',
      'Payslip PDF',
      'Income Tax',
      'Net Salary',
      'Employer Cost',
      'AZ 2026–2028 Payroll Tax & Net Salary Calculator',
      'Calculate & Compare',
      '2026 vs 2027 vs 2028 Transition Comparison',
      'Private Non-Oil vs State/Oil-Gas (Selected Year)',
    ];

    for (const key of requiredKeys) {
      expect(az[key], `Missing az translation for "${key}"`).toBeTruthy();
    }

    // Verify exact professional accounting Azerbaijani terminology
    expect(az.Post).toBe('Müxabirləşdir');
    expect(az.Issue).toBe('Rəsmiləşdir');
    expect(az.Confirm).toBe('Təsdiqlə');
    expect(az.Verify).toBe('Yoxla');
    expect(az['Export Excel']).toBe('Excel-ə ixrac et');
    expect(az['Download PDF']).toBe('PDF yüklə');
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
