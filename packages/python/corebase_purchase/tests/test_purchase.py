"""CoreBase Purchase unit suite — Phase 5 contracts (no database required).

Proves the module-level contracts the way the CRM and Sales unit suites do:
manifest/vocabulary discipline, exact-decimal boundaries (M-1/M-2/M-NEW
discipline applied to Purchase pricing), closed API schemas, and the
event-vocabulary = manifest-declaration machine check.

The real-PostgreSQL gates (RLS, composite-FK attacks, approval end-to-end,
RFQ→PO award concurrency, rollback) live in
tooling/python/pg_test_harness/tests/test_purchase_gates.py per the
established convention (generic suites run without PostgreSQL binaries).
"""

import asyncio
from decimal import Decimal

import pytest
from pydantic import ValidationError

from corebase_purchase import (
    APPROVAL_THRESHOLD,
    PURCHASE_EVENTS,
    PURCHASE_MANIFEST,
    PURCHASE_MODULE_NAME,
    PURCHASE_PERMISSIONS,
    OrderError,
    RFQError,
    po_total_exact,
    po_total_minor,
)
from corebase_purchase.api import OrderCreateBody, RFQCreateBody
from corebase_purchase.events import emit_purchase_event
from corebase_purchase.pricing import PurchasePricingError, validate_purchase_input
from corebase_purchase.rfqs import check_rfq_line


class TestPurchaseManifest:
    def test_module_identity_and_tier(self):
        assert PURCHASE_MODULE_NAME == "corebase.purchase"
        assert PURCHASE_MANIFEST["tier"] == "business-module"
        assert PURCHASE_MANIFEST["manifest_version"] == 2
        assert PURCHASE_MANIFEST["provides"] == {"module": "purchase"}

    def test_permissions_are_namespaced(self):
        keys = [p["key"] for p in PURCHASE_PERMISSIONS]
        assert len(keys) == len(set(keys))
        for key in keys:
            assert key.startswith("corebase.purchase.")
            assert "*" not in key

    def test_event_vocabulary_matches_manifest(self):
        # The emitter's vocabulary IS the manifest declaration (machine check).
        assert PURCHASE_MANIFEST["contributes"]["events"]["emits"] == list(PURCHASE_EVENTS)
        for name in PURCHASE_EVENTS:
            assert name.startswith("purchase.")
            assert name.count(".") >= 2  # module.aggregate.event convention

    def test_no_commercial_monetization_vocabulary(self):
        # §10 boundary: Purchase owns ERP purchase pricing (business data) but
        # must carry NO platform-monetization semantics — how CoreBase itself
        # is sold stays out (ADR-0018 §5).
        text = str(PURCHASE_MANIFEST).lower()
        for banned in ("checkout", "payment", "billing", "subscription", "entitlement"):
            assert banned not in text, banned

    def test_goods_receipt_is_declared_seam_only(self):
        # §30 row 6 (executed numbering) owns Inventory; Purchase declares the
        # handoff EVENT vocabulary without any stock implementation.
        assert "purchase.order.goods-receipt-handoff" in PURCHASE_EVENTS
        assert not any("stock" in e or "warehouse" in e for e in PURCHASE_EVENTS)

    def test_vendor_role_is_data_vocabulary_not_schema(self):
        # ADR-0021: the vendor concept must NOT appear as a Party subtype or
        # a Foundation fork — the manifest describes a module projection.
        assert "Party-role" in PURCHASE_MANIFEST["description"]


class TestExactPriceBoundary:
    """M-1/M-2/M-NEW discipline applied to Purchase pricing (INV-09)."""

    def test_exact_decimal_accepted(self):
        price, qty = validate_purchase_input(Decimal("1234.567891"), Decimal("2.5"))
        assert price == Decimal("1234.567891")
        assert qty == Decimal("2.500000")

    def test_float_rejected(self):
        with pytest.raises(PurchasePricingError):
            validate_purchase_input(10.5, Decimal("1"))  # type: ignore[arg-type]

    def test_bool_rejected(self):
        with pytest.raises(PurchasePricingError):
            validate_purchase_input(True, Decimal("1"))  # type: ignore[arg-type]
        with pytest.raises(PurchasePricingError):
            validate_purchase_input(Decimal("10"), False)  # type: ignore[arg-type]

    def test_zero_and_negative_rejected(self):
        with pytest.raises(PurchasePricingError):
            validate_purchase_input(Decimal("0"), Decimal("1"))
        with pytest.raises(PurchasePricingError):
            validate_purchase_input(Decimal("-1"), Decimal("1"))
        with pytest.raises(PurchasePricingError):
            validate_purchase_input(Decimal("10"), Decimal("0"))

    def test_nan_infinity_rejected(self):
        import decimal

        for hostile in (
            decimal.Decimal("NaN"),
            decimal.Decimal("Infinity"),
            decimal.Decimal("-Infinity"),
        ):
            with pytest.raises(PurchasePricingError):
                validate_purchase_input(hostile, Decimal("1"))

    def test_beyond_six_digit_scale_rejected_not_rounded(self):
        with pytest.raises(PurchasePricingError):
            validate_purchase_input(Decimal("0.0000005"), Decimal("1"))
        with pytest.raises(PurchasePricingError):
            validate_purchase_input(Decimal("10"), Decimal("0.0000005"))

    def test_maximum_valid_magnitude_is_accepted(self):
        checked, _ = validate_purchase_input(Decimal("99999999999999.999999"), Decimal("1"))
        assert checked == Decimal("99999999999999.999999")

    def test_first_overflowing_magnitude_is_rejected(self):
        with pytest.raises(PurchasePricingError, match="14-digit integer"):
            validate_purchase_input(Decimal("100000000000000"), Decimal("1"))

    def test_extreme_exponents_are_controlled_domain_rejections(self):
        """M-NEW: the magnitude gate fires BEFORE any context-sensitive
        quantize, so no raw decimal.InvalidOperation can escape."""
        for hostile in ("1e22", "1E+22", "1e300", "1e9999"):
            with pytest.raises(PurchasePricingError, match="exceeds the 14-digit integer"):
                validate_purchase_input(Decimal(hostile), Decimal("1"))

    def test_host_decimal_context_cannot_distort_validation(self):
        """The persistence contract is the column, not the ambient context."""
        import decimal

        old_prec = decimal.getcontext().prec
        try:
            decimal.getcontext().prec = 5
            checked, _ = validate_purchase_input(Decimal("99999999999999.999999"), Decimal("1"))
            assert checked == Decimal("99999999999999.999999")
        finally:
            decimal.getcontext().prec = old_prec


class TestRFQLineValidation:
    def test_line_check_accepts_strings_and_decimals(self):
        line = check_rfq_line(
            {
                "product_code": "P1",
                "unit_of_measure": "pcs",
                "quantity": "2",
                "unit_price": Decimal("3"),
            }
        )
        assert line["quantity"] == Decimal("2.000000")
        assert line["target_price"] == Decimal("3.000000")

    def test_line_check_allows_missing_target_price(self):
        line = check_rfq_line({"product_code": "P1", "unit_of_measure": "pcs", "quantity": "2"})
        assert line["target_price"] is None
        assert line["quantity"] == Decimal("2.000000")

    def test_line_check_rejects_floats(self):
        with pytest.raises(RFQError):
            check_rfq_line(
                {
                    "product_code": "P1",
                    "unit_of_measure": "pcs",
                    "quantity": 2.5,  # type: ignore[dict-item]
                    "unit_price": Decimal("3"),
                }
            )

    def test_line_check_rejects_oversized_text(self):
        with pytest.raises(RFQError):
            check_rfq_line(
                {
                    "product_code": "P" * 101,
                    "unit_of_measure": "pcs",
                    "quantity": "1",
                    "unit_price": "1",
                }
            )


class TestOrderTotals:
    def test_total_is_exact_integer_minor_units(self):
        total = po_total_minor(
            [
                {"quantity": Decimal("2.5"), "unit_price": Decimal("10.000000")},
                {"quantity": Decimal("3"), "unit_price": Decimal("0.100000")},
            ]
        )
        assert total == 25_000_000 + 300_000

    def test_empty_order_totals_zero(self):
        assert po_total_minor([]) == 0
        assert po_total_exact([]) == Decimal("0")

    def test_fractional_remainder_is_truncated_not_rounded(self):
        total = po_total_minor(
            [{"quantity": Decimal("1.000001"), "unit_price": Decimal("1.000001")}]
        )
        # 1.000001 x 1.000001 = 1.000002000001 -> 1000002 minor units (trunc).
        assert total == 1_000_002

    def test_exact_total_preserves_dust(self):
        lines = [
            {"quantity": Decimal("999999.999999"), "unit_price": Decimal("1.000000")},
            {"quantity": Decimal("1.000001"), "unit_price": Decimal("0.000001")},
        ]
        assert po_total_exact(lines) == Decimal("1000000.000000000001")
        assert po_total_minor(lines) == 1_000_000_000_000


class TestApprovalGovernanceExactTotal:
    """M-P4-1 discipline carried into Purchase: the approval gate compares
    the EXACT authoritative total against the threshold — the per-line
    ROUND_DOWN display total must never hide dust that pushes the exact
    total above the threshold."""

    def test_threshold_constant_derivation(self):
        from corebase_purchase import APPROVAL_THRESHOLD_MINOR

        assert Decimal(APPROVAL_THRESHOLD_MINOR).scaleb(-6) == APPROVAL_THRESHOLD
        assert Decimal("1000000.000000") == APPROVAL_THRESHOLD

    def test_dust_above_threshold_requires_approval(self):
        lines = [
            {"quantity": "999999.999999", "unit_price": "1.000000"},
            {"quantity": "1.000001", "unit_price": "0.000001"},
        ]
        exact = po_total_exact(lines)
        assert exact > APPROVAL_THRESHOLD
        assert po_total_minor(lines) == 1_000_000_000_000  # display hides it

    def test_boundary_exact_threshold_is_not_above(self):
        exact = po_total_exact([{"quantity": "1000000000000", "unit_price": "0.000001"}])
        assert exact == APPROVAL_THRESHOLD
        assert not (exact > APPROVAL_THRESHOLD)  # '>' contract preserved

    def test_boundary_above_by_one_minor_unit_requires_approval(self):
        exact = po_total_exact([{"quantity": "1000000000001", "unit_price": "0.000001"}])
        assert exact > APPROVAL_THRESHOLD


class TestExactTotalDecimalContextIndependence:
    """L-P4-1 regression for Purchase: the authoritative total must be
    computed in a LOCAL Decimal context, so a hostile AMBIENT context can
    never round it."""

    DUST_LINES = [
        {"quantity": Decimal("999999.999999"), "unit_price": Decimal("1.000000")},
        {"quantity": Decimal("1.000001"), "unit_price": Decimal("0.000001")},
    ]

    def test_exact_total_under_hostile_ambient_context(self):
        import decimal

        expected = Decimal("1000000.000000000001")
        for prec in (2, 5, 10):
            with decimal.localcontext() as ctx:
                ctx.prec = prec
                got = po_total_exact(self.DUST_LINES)
            assert got == expected, (prec, got)

    def test_exact_total_worst_domain_under_hostile_context(self):
        import decimal

        q = Decimal("99999999999999.999999")
        lines = [{"quantity": q, "unit_price": Decimal("1.000000")}] * 200
        expected = q * 200
        with decimal.localcontext() as ctx:
            ctx.prec = 5
            got = po_total_exact(lines)
        assert got == expected, got

    def test_no_global_decimal_context_mutation(self):
        import decimal

        before = decimal.getcontext().prec
        po_total_exact(self.DUST_LINES)
        assert decimal.getcontext().prec == before


class TestSchemaClosure:
    def test_order_body_rejects_unknown_fields(self):
        with pytest.raises(ValidationError):
            OrderCreateBody.model_validate(
                {
                    "vendor_party_id": "00000000-0000-0000-0000-000000000001",
                    "company_id": "00000000-0000-0000-0000-000000000002",
                    "currency": "USD",
                    "tenant_id": "00000000-0000-0000-0000-000000000003",
                }
            )

    def test_awarded_order_must_not_carry_lines(self):
        with pytest.raises(ValidationError, match="awarded orders"):
            OrderCreateBody.model_validate(
                {
                    "vendor_party_id": "00000000-0000-0000-0000-000000000001",
                    "company_id": "00000000-0000-0000-0000-000000000002",
                    "currency": "USD",
                    "rfq_id": "00000000-0000-0000-0000-000000000004",
                    "lines": [
                        {
                            "product_code": "P1",
                            "unit_of_measure": "pcs",
                            "quantity": "1",
                            "unit_price": "1",
                        }
                    ],
                }
            )

    def test_standalone_order_requires_lines(self):
        with pytest.raises(ValidationError, match="standalone orders require lines"):
            OrderCreateBody.model_validate(
                {
                    "vendor_party_id": "00000000-0000-0000-0000-000000000001",
                    "company_id": "00000000-0000-0000-0000-000000000002",
                    "currency": "USD",
                }
            )

    def test_non_decimal_line_amounts_rejected_at_schema_boundary(self):
        with pytest.raises(ValidationError):
            OrderCreateBody.model_validate(
                {
                    "vendor_party_id": "00000000-0000-0000-0000-000000000001",
                    "company_id": "00000000-0000-0000-0000-000000000002",
                    "currency": "USD",
                    "lines": [
                        {
                            "product_code": "P1",
                            "unit_of_measure": "pcs",
                            "quantity": "1e99999",
                            "unit_price": "1",
                        }
                    ],
                }
            )

    def test_rfq_body_rejects_unknown_fields(self):
        with pytest.raises(ValidationError):
            RFQCreateBody.model_validate(
                {
                    "vendor_party_id": "00000000-0000-0000-0000-000000000001",
                    "currency": "USD",
                    "status": "awarded",  # injection attempt — closed schema
                }
            )


class TestEventVocabularyEnforcement:
    def test_unknown_event_name_raises(self):
        from uuid import uuid4

        from corebase_platform import Actor

        class _FakeSession:
            pass

        async def _call() -> None:
            await emit_purchase_event(
                _FakeSession(),  # type: ignore[arg-type]
                name="purchase.order.defrauded",
                tenant_id=uuid4(),
                actor=Actor(type="user", id="u"),
                payload={},
            )

        with pytest.raises(ValueError, match="unknown Purchase event"):
            asyncio.run(_call())


class TestErrorTaxonomy:
    def test_error_hierarchy(self):
        from corebase_purchase import (
            OrderNotFoundError,
            OrderStateError,
            RFQNotFoundError,
            RFQStateError,
            VendorError,
        )

        assert issubclass(OrderStateError, OrderError)
        assert issubclass(OrderNotFoundError, OrderError)
        assert issubclass(RFQStateError, RFQError)
        assert issubclass(RFQNotFoundError, RFQError)
        assert issubclass(OrderError, ValueError)
        assert issubclass(RFQError, ValueError)
        assert issubclass(VendorError, ValueError)
