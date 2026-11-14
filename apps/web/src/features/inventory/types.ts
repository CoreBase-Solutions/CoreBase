export { catalogLabel as label } from '../../inventory-picker';
export type { CatalogItem } from '../../inventory-picker';
export const movementName = {
  receipts: 'receipt',
  shipments: 'shipment',
  transfers: 'transfer',
} as const;
export type MovementKind = keyof typeof movementName;

export type Movement = {
  id: string;
  warehouse_id?: string;
  source_warehouse_id?: string;
  destination_warehouse_id?: string;
  receipt_number?: string;
  shipment_number?: string;
  transfer_number?: string;
  note?: string | null;
  status?: string;
  created_at: string;
  lines: { product_id: string; quantity: string }[];
};
export const permission = (resource: string, action = 'read') =>
  `corebase.inventory.${resource}.${action}`;
export const message = (error: unknown) => {
  const text = error instanceof Error ? error.message : 'Could not complete this request.';
  return /insufficient stock/i.test(text)
    ? 'There is not enough stock for this movement. Check the available quantities.'
    : text;
};
