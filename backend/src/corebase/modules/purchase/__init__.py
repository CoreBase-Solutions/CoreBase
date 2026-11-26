"""Purchase module — purchase orders, vendor bills, and supplier payments."""

PURCHASE_PERMISSIONS: tuple[str, ...] = (
    "purchase.order.read",
    "purchase.order.write",
    "purchase.bill.read",
    "purchase.bill.write",
    "purchase.payment.write",
)
