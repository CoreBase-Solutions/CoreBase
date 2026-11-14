import { DraftOrderActions } from '../../draft-order-actions';

export function OrderConfirmation({
  id,
  ...props
}: {
  id: string;
  permissions: string[];
  onReload: () => void;
  expectedVersion: number;
  onEdit: () => void;
}) {
  return (
    <DraftOrderActions
      endpoint={`/sales/orders/${id}`}
      numberingLabel="Sales order"
      cancellationNote="Any source quotation will remain converted."
      {...props}
    />
  );
}
