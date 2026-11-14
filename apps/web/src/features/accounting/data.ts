import { useEffect, useState } from 'react';
import { api } from '../../api';

export type Account = {
  id: string;
  account_code: string;
  account_name: string;
  account_type: string;
  normal_balance: string;
  currency: string;
  is_active: boolean;
  allow_posting: boolean;
};

export type Journal = {
  id: string;
  journal_code: string;
  journal_name: string;
  journal_type: string;
  is_active: boolean;
};

export type FiscalYear = {
  id: string;
  year_name: string;
  start_date: string;
  end_date: string;
  is_closed: boolean;
};

export type Period = {
  id: string;
  period_name: string;
  start_date: string;
  end_date: string;
  status: 'OPEN' | 'SOFT_LOCKED' | 'HARD_LOCKED';
};

export type Entry = {
  id: string;
  entry_number: string;
  entry_date: string;
  memo: string | null;
  status: 'DRAFT' | 'PENDING_APPROVAL' | 'POSTED' | 'REVERSED';
  created_by_user_id: string;
  total_debit: string;
  total_credit: string;
  reversal_of_entry_id: string | null;
  reversal_reason: string | null;
  lines: {
    id: string;
    account_id: string;
    currency: string;
    debit_amount: string;
    credit_amount: string;
    description: string | null;
  }[];
};

export const accountLabel = (account: Account) =>
  `${account.account_code} — ${account.account_name}`;
export const journalLabel = (journal: Journal) =>
  `${journal.journal_code} — ${journal.journal_name}`;
export const periodLabel = (period: Period) =>
  `${period.period_name} (${period.start_date} to ${period.end_date})`;
export const errorMessage = (error: unknown) =>
  error instanceof Error ? error.message : 'Could not complete this request.';
export const accountingPermission = (resource: string, action = 'read') =>
  `corebase.accounting.${resource}.${action}`;

export function localDate() {
  const date = new Date();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

const pageSize = 25;

export function useAccountingPage<T>(path: string) {
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState<{
    request: string;
    items: T[];
    error: string;
  }>();
  const request = `${path}:${offset}:${version}`;
  useEffect(() => {
    let current = true;
    const separator = path.includes('?') ? '&' : '?';
    api<T[]>(`${path}${separator}limit=${pageSize + 1}&offset=${offset}`)
      .then((items) => {
        if (current) setResult({ request, items, error: '' });
      })
      .catch((error) => {
        if (current) setResult({ request, items: [], error: errorMessage(error) });
      });
    return () => {
      current = false;
    };
  }, [path, request, offset]);
  const page = result?.request === request ? result : undefined;
  return {
    items: page?.items.slice(0, pageSize) ?? [],
    loading: !page,
    error: page?.error ?? '',
    previous: offset > 0 ? () => setOffset(offset - pageSize) : undefined,
    next: page && page.items.length > pageSize ? () => setOffset(offset + pageSize) : undefined,
    reload: () => setVersion((current) => current + 1),
  };
}
