"""Invoicing & Payments module — invoices, credit notes, and payment receipts."""

INVOICING_PERMISSIONS: tuple[str, ...] = (
    "invoicing.invoice.read",
    "invoicing.invoice.write",
    "invoicing.payment.write",
)
