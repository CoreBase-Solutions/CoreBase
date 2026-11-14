import type { SalesLine } from './money';

export type Quote = {
  id: string;
  party_id: string;
  currency: string;
  status: string;
  version: number;
  converted_order_id: string | null;
  created_at: string;
  lines: SalesLine[];
};

export type Order = {
  id: string;
  draft_version: number;
  customer_party_id: string;
  company_id: string;
  quote_id: string | null;
  order_number: string | null;
  confirmed_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  status: string;
  currency: string;
  created_at: string;
  lines: SalesLine[];
};

export type SalesNavigate = (section: string, recordId?: string) => void;
