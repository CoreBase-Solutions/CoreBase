"""Inventory domain errors — one import point for the API error mapper.

Controlled-error doctrine (§6): domain violations map to 404/409 — never a
500; schema violations map to 422 at the API boundary. ``NotFoundError``
subclasses carry the anti-oracle semantics: an absent OR cross-tenant id is
indistinguishable (RLS makes cross-tenant rows invisible).
"""


class InventoryError(ValueError):
    """An inventory request violates the Inventory contract."""


class CatalogError(InventoryError):
    """A warehouse/product/reorder-policy request violates the catalog contract."""


class WarehouseNotFoundError(CatalogError):
    """Referenced warehouse is invisible in this tenant (no cross-tenant oracle)."""


class ProductNotFoundError(CatalogError):
    """Referenced product is invisible in this tenant (no cross-tenant oracle)."""


class StockError(InventoryError):
    """A stock movement violates the ledger/stock contract."""


class DocumentNotFoundError(StockError):
    """Referenced receipt/shipment is invisible in this tenant."""


class DocumentStateError(StockError):
    """The document is not in the state the request requires (409 semantics)."""


class StockLedgerError(StockError):
    """The stock ledger refused the movement (idempotency/integrity backstop)."""


__all__ = [
    "CatalogError",
    "DocumentNotFoundError",
    "DocumentStateError",
    "InventoryError",
    "ProductNotFoundError",
    "StockError",
    "StockLedgerError",
    "WarehouseNotFoundError",
]
