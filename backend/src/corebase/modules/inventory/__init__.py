"""Inventory module — products, warehouses, append-only stock ledger, counts, and reorder points."""

INVENTORY_PERMISSIONS: tuple[str, ...] = (
    "inventory.product.read",
    "inventory.product.write",
    "inventory.stock.read",
    "inventory.stock.write",
)
