"""Inventory unit tests — pure-domain proof (no PostgreSQL required).

These tests pin the exact-decimal surface and the manifest contract; the
real-PostgreSQL behavior (RLS, append-only grants, idempotency under races,
threshold atomicity) lives in the pg_test_harness gate suite.
"""

from decimal import Decimal

import pytest

from corebase_inventory.errors import (
    CatalogError,
    DocumentStateError,
    InventoryError,
    StockError,
)
from corebase_inventory.manifest import (
    INVENTORY_EVENTS,
    INVENTORY_MANIFEST,
    INVENTORY_MODULE_NAME,
    INVENTORY_PERMISSIONS,
)
from corebase_inventory.quantities import (
    QuantityError,
    _check_exact_nonnegative,
    _check_exact_positive,
)


class TestExactQuantitySurface:
    def test_exact_decimal_accepted(self):
        assert _check_exact_positive(Decimal("1234.567891"), field="quantity") == Decimal(
            "1234.567891"
        )
        assert _check_exact_nonnegative(Decimal("0"), field="reorder_point") == Decimal("0")
        assert _check_exact_nonnegative(Decimal("-5"), field="reorder_point") == Decimal("-5")

    def test_float_rejected(self):
        with pytest.raises(QuantityError):
            _check_exact_positive(10.5, field="quantity")  # type: ignore[arg-type]

    def test_bool_rejected(self):
        with pytest.raises(QuantityError):
            _check_exact_positive(True, field="quantity")  # type: ignore[arg-type]
        with pytest.raises(QuantityError):
            _check_exact_nonnegative(False, field="reorder_point")  # type: ignore[arg-type]

    def test_nan_and_infinities_rejected(self):
        for hostile in (
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
        ):
            with pytest.raises(QuantityError):
                _check_exact_positive(hostile, field="quantity")
            with pytest.raises(QuantityError):
                _check_exact_nonnegative(hostile, field="reorder_point")

    def test_zero_and_negative_rejected_for_movements(self):
        with pytest.raises(QuantityError):
            _check_exact_positive(Decimal("0"), field="quantity")
        with pytest.raises(QuantityError):
            _check_exact_positive(Decimal("-1"), field="quantity")

    def test_hostile_exponent_and_magnitude_rejected_before_quantize(self):
        # 1e9999 would raise/round under a hostile ambient context; the
        # magnitude gate must fire BEFORE any context-sensitive quantize.
        with pytest.raises(QuantityError):
            _check_exact_positive(Decimal("1e9999"), field="quantity")
        with pytest.raises(QuantityError):
            _check_exact_positive(Decimal("100000000000000"), field="quantity")  # 15 digits
        with pytest.raises(QuantityError):
            _check_exact_nonnegative(Decimal("1e9999"), field="reorder_point")

    def test_maximum_legal_value_accepted(self):
        # 14 integer digits + 6 fractional digits is exactly the capacity.
        maximum = Decimal("99999999999999.999999")
        assert _check_exact_positive(maximum, field="quantity") == maximum

    def test_overscale_rejected(self):
        with pytest.raises(QuantityError):
            _check_exact_positive(Decimal("0.0000005"), field="quantity")

    def test_hostile_ambient_context_cannot_distort(self):
        import decimal

        with decimal.localcontext() as ctx:
            ctx.prec = 2  # hostile: would round 1234.567891 to 1.2E+3
            checked = _check_exact_positive(Decimal("1234.567891"), field="quantity")
        assert checked == Decimal("1234.567891")


class TestManifestContract:
    def test_module_name_and_tier(self):
        assert INVENTORY_MODULE_NAME == "corebase.inventory"
        assert INVENTORY_MANIFEST["tier"] == "business-module"
        assert INVENTORY_MANIFEST["manifest_version"] == 2

    def test_cites_both_numbering_systems(self):
        description = str(INVENTORY_MANIFEST["description"])
        assert "§30 Inventory" in description
        assert "ADR-0022" in description

    def test_permissions_namespaced_and_declared(self):
        keys = [p["key"] for p in INVENTORY_PERMISSIONS]
        assert all(k.startswith("corebase.inventory.") for k in keys)
        assert keys == list(dict.fromkeys(keys))  # no duplicates
        assert [dict(p) for p in INVENTORY_PERMISSIONS] == INVENTORY_MANIFEST["permissions"]

    def test_no_commercial_vocabulary(self):
        text = str(INVENTORY_MANIFEST).lower()
        for banned in ("checkout", "payment", "billing", "subscription", "entitlement"):
            assert banned not in text, banned

    def test_events_are_namespaced_facts(self):
        assert INVENTORY_EVENTS == (
            "inventory.receipt.received",
            "inventory.receipt.cancelled",
            "inventory.shipment.shipped",
            "inventory.shipment.cancelled",
            "inventory.transfer.completed",
            "inventory.stock.low",
            "inventory.stock.counted",
        )
        # The low-stock event is a FACT about committed balances, not an
        # intent/request — the name must not pretend otherwise.
        assert "inventory.stock.low" in INVENTORY_EVENTS
        assert not any("handoff" in e for e in INVENTORY_EVENTS)

    def test_no_country_or_industry_vocabulary(self):
        text = str(INVENTORY_MANIFEST).lower()
        for banned in ("azerbaijan", "azn", "warehouse of the year"):
            assert banned not in text

    def test_error_hierarchy_is_controlled(self):
        # 409/404 mapping relies on this hierarchy: everything user-facing
        # is an InventoryError (a ValueError), never an arbitrary exception.
        assert issubclass(CatalogError, InventoryError)
        assert issubclass(StockError, InventoryError)
        assert issubclass(DocumentStateError, StockError)
        with pytest.raises(ValueError):
            raise StockError("controlled")
