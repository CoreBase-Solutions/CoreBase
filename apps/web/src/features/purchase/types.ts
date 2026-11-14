import type { DocumentLine } from '../../money';

export type Supplier = {
  id: string;
  party_id: string;
  org_name: string | null;
  person_name: string | null;
  vendor_code: string | null;
  deactivated_at: string | null;
};
export type PurchaseOrder = {
  id: string;
  rfq_id: string | null;
  vendor_party_id: string;
  company_id: string;
  po_number: string | null;
  status: string;
  currency: string;
  created_at: string;
  confirmed_at: string | null;
  cancelled_at: string | null;
  received_at: string | null;
  receipt_note: string | null;
  draft_version: number;
  lines: DocumentLine[];
};
export const supplierName = (supplier: Supplier) =>
  supplier.org_name ?? supplier.person_name ?? 'Supplier';
export const creationPermissions = [
  'corebase.purchase.order.read',
  'corebase.purchase.order.manage',
  'corebase.purchase.vendor.read',
  'corebase.tenancy.read',
];
