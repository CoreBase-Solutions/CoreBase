"""Sales module — customer price lists, quotations, and sales orders."""

SALES_PERMISSIONS: tuple[str, ...] = (
    "sales.price.read",
    "sales.price.write",
    "sales.quote.read",
    "sales.quote.write",
    "sales.order.read",
    "sales.order.write",
)
