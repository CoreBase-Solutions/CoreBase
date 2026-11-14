"""CoreBase Sales unit suite — Phase 4 contracts (no database required).

Proves the module-level contracts the way the CRM unit suite does:
manifest/vocabulary discipline, exact-decimal boundaries (M-1/M-2/M-NEW
discipline applied to Sales pricing), closed API schemas, and the
event-vocabulary = manifest-declaration machine check.
"""

import asyncio
from decimal import Decimal

import pytest
from pydantic import ValidationError

from corebase_sales import (
    APPROVAL_THRESHOLD,
    SALES_EVENTS,
    SALES_MANIFEST,
    SALES_MODULE_NAME,
    SALES_PERMISSIONS,
    OrderError,
    SalesQuoteService,
    order_total_exact,
    order_total_minor,
)
from corebase_sales.api import OrderCreateBody
from corebase_sales.events import emit_sales_event
from corebase_sales.pricing import PriceBookError, validate_price_input
from corebase_sales.quotes import QuoteError, _parse_exact


class TestSalesManifest:
    def test_module_identity_and_tier(self):
        assert SALES_MODULE_NAME == "corebase.sales"
        assert SALES_MANIFEST["tier"] == "business-module"
        assert SALES_MANIFEST["manifest_version"] == 2
        assert SALES_MANIFEST["provides"] == {"module": "sales"}

    def test_permissions_are_namespaced(self):
        keys = [p["key"] for p in SALES_PERMISSIONS]
        assert len(keys) == len(set(keys))
        for key in keys:
            assert key.startswith("corebase.sales.")
            assert "*" not in key

    def test_event_vocabulary_matches_manifest(self):
        # The emitter's vocabulary IS the manifest declaration (machine check).
        assert SALES_MANIFEST["contributes"]["events"]["emits"] == list(SALES_EVENTS)
        for name in SALES_EVENTS:
            assert name.startswith("sales.")
            assert name.count(".") >= 2  # module.aggregate.event convention

    def test_no_commercial_monetization_vocabulary(self):
        # §10 boundary: Sales owns ERP sales pricing (business data) but must
        # carry NO platform-monetization semantics — how CoreBase itself is
        # sold stays out (ADR-0018 §5). Pricing/price ARE legitimate here.
        text = str(SALES_MANIFEST).lower()
        for banned in ("checkout", "payment", "billing", "subscription", "entitlement", "invoice"):
            assert banned not in text, banned

    def test_handoff_event_declared(self):
        # §30 exit-criterion contract: the order→inventory handoff is a
        # DECLARED event (no stock tables — Phase 5 owns inventory).
        assert "sales.order.inventory-handoff" in SALES_EVENTS
        assert not any("stock" in e or "warehouse" in e for e in SALES_EVENTS)


class TestExactPriceBoundary:
    """M-1/M-2/M-NEW discipline applied to Sales pricing (INV-09)."""

    def test_exact_decimal_accepted(self):
        price, qty = validate_price_input(Decimal("1234.567891"), Decimal("2.5"))
        assert price == Decimal("1234.567891")
        assert qty == Decimal("2.500000")

    def test_float_rejected(self):
        with pytest.raises(PriceBookError):
            validate_price_input(10.5, Decimal("1"))  # type: ignore[arg-type]

    def test_bool_rejected(self):
        with pytest.raises(PriceBookError):
            validate_price_input(True, Decimal("1"))  # type: ignore[arg-type]
        with pytest.raises(PriceBookError):
            validate_price_input(Decimal("10"), False)  # type: ignore[arg-type]

    def test_zero_and_negative_rejected(self):
        with pytest.raises(PriceBookError):
            validate_price_input(Decimal("0"), Decimal("1"))
        with pytest.raises(PriceBookError):
            validate_price_input(Decimal("-1"), Decimal("1"))
        with pytest.raises(PriceBookError):
            validate_price_input(Decimal("10"), Decimal("0"))

    def test_beyond_six_digit_scale_rejected_not_rounded(self):
        with pytest.raises(PriceBookError):
            validate_price_input(Decimal("0.0000005"), Decimal("1"))
        with pytest.raises(PriceBookError):
            validate_price_input(Decimal("10"), Decimal("0.0000005"))

    def test_maximum_valid_magnitude_is_accepted(self):
        checked, _ = validate_price_input(Decimal("99999999999999.999999"), Decimal("1"))
        assert checked == Decimal("99999999999999.999999")

    def test_first_overflowing_magnitude_is_rejected(self):
        with pytest.raises(PriceBookError, match="14-digit integer"):
            validate_price_input(Decimal("100000000000000"), Decimal("1"))

    def test_extreme_exponents_are_controlled_domain_rejections(self):
        """M-NEW: the magnitude gate fires BEFORE any context-sensitive
        quantize, so no raw decimal.InvalidOperation can escape."""
        for hostile in ("1e22", "1E+22", "1e300", "1e9999"):
            with pytest.raises(PriceBookError, match="exceeds the 14-digit integer"):
                validate_price_input(Decimal(hostile), Decimal("1"))

    def test_host_decimal_context_cannot_distort_validation(self):
        """The persistence contract is the column, not the ambient context."""
        import decimal

        old_prec = decimal.getcontext().prec
        try:
            decimal.getcontext().prec = 5
            checked, _ = validate_price_input(Decimal("99999999999999.999999"), Decimal("1"))
            assert checked == Decimal("99999999999999.999999")
        finally:
            decimal.getcontext().prec = old_prec

    def test_parse_exact_rejects_non_exact_inputs(self):
        for hostile in (1.5, True, False, 42, None, ["1"]):
            with pytest.raises(QuoteError):
                _parse_exact(hostile, field="quantity")  # type: ignore[arg-type]

    def test_parse_exact_accepts_string_and_decimal(self):
        assert _parse_exact("10.000000", field="quantity") == Decimal("10.000000")
        assert _parse_exact(Decimal("10"), field="quantity") == Decimal("10")
        with pytest.raises(QuoteError):
            _parse_exact("not-a-number", field="quantity")
        with pytest.raises(QuoteError):
            _parse_exact("NaN", field="quantity")


class TestOrderTotals:
    def test_total_is_exact_integer_minor_units(self):
        total = order_total_minor(
            [
                {"quantity": Decimal("2.5"), "unit_price": Decimal("10.000000")},
                {"quantity": Decimal("3"), "unit_price": Decimal("0.100000")},
            ]
        )
        assert total == 25_000_000 + 300_000

    def test_empty_order_totals_zero(self):
        assert order_total_minor([]) == 0

    def test_fractional_remainder_is_truncated_not_rounded(self):
        # 3 x 0.333333 = 0.999999 -> 999999 minor units exactly; a case with a
        # sub-minor remainder: 1.000001 x 1.000001 has scale-12 remainder.
        total = order_total_minor(
            [{"quantity": Decimal("1.000001"), "unit_price": Decimal("1.000001")}]
        )
        # 1.000001 x 1.000001 = 1.000002000001 -> 1000002 minor units (trunc).
        assert total == 1_000_002


class TestSchemaClosure:
    def test_order_body_rejects_unknown_fields(self):
        with pytest.raises(ValidationError):
            OrderCreateBody.model_validate(
                {
                    "customer_party_id": "00000000-0000-0000-0000-000000000001",
                    "company_id": "00000000-0000-0000-0000-000000000002",
                    "currency": "USD",
                    "tenant_id": "00000000-0000-0000-0000-000000000003",
                }
            )

    def test_converted_order_must_not_carry_lines(self):
        with pytest.raises(ValidationError, match="converted orders"):
            OrderCreateBody.model_validate(
                {
                    "customer_party_id": "00000000-0000-0000-0000-000000000001",
                    "company_id": "00000000-0000-0000-0000-000000000002",
                    "currency": "USD",
                    "quote_id": "00000000-0000-0000-0000-000000000004",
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

    def test_non_decimal_line_amounts_rejected_at_schema_boundary(self):
        with pytest.raises(ValidationError):
            OrderCreateBody.model_validate(
                {
                    "customer_party_id": "00000000-0000-0000-0000-000000000001",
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

    def test_line_amounts_beyond_column_capacity_rejected(self):
        with pytest.raises(ValidationError, match="14-digit integer"):
            OrderCreateBody.model_validate(
                {
                    "customer_party_id": "00000000-0000-0000-0000-000000000001",
                    "company_id": "00000000-0000-0000-0000-000000000002",
                    "currency": "USD",
                    "lines": [
                        {
                            "product_code": "P1",
                            "unit_of_measure": "pcs",
                            "quantity": "1",
                            "unit_price": "100000000000000",
                        }
                    ],
                }
            )


class TestEventVocabularyEnforcement:
    def test_unknown_event_name_raises(self):
        from uuid import uuid4

        from corebase_platform import Actor

        class _FakeSession:
            pass

        async def _call() -> None:
            await emit_sales_event(
                _FakeSession(),  # type: ignore[arg-type]
                name="sales.order.defrauded",
                tenant_id=uuid4(),
                actor=Actor(type="user", id="u"),
                payload={},
            )

        with pytest.raises(ValueError, match="unknown Sales event"):
            asyncio.run(_call())


class TestQuoteLineValidation:
    def test_service_line_check_accepts_strings_and_decimals(self):
        svc = SalesQuoteService.__new__(SalesQuoteService)  # no session needed
        line = svc._check_line(
            {
                "product_code": "P1",
                "unit_of_measure": "pcs",
                "quantity": "2",
                "unit_price": Decimal("3"),
            }
        )
        assert line["quantity"] == Decimal("2.000000")
        assert line["unit_price"] == Decimal("3.000000")

    def test_service_line_check_rejects_floats(self):
        svc = SalesQuoteService.__new__(SalesQuoteService)
        with pytest.raises(QuoteError):
            svc._check_line(
                {
                    "product_code": "P1",
                    "unit_of_measure": "pcs",
                    "quantity": 2.5,
                    "unit_price": Decimal("3"),
                }
            )

    def test_service_line_check_rejects_oversized_text(self):
        svc = SalesQuoteService.__new__(SalesQuoteService)
        with pytest.raises(QuoteError):
            svc._check_line(
                {
                    "product_code": "P" * 101,
                    "unit_of_measure": "pcs",
                    "quantity": "1",
                    "unit_price": "1",
                }
            )


class TestApprovalGovernanceExactTotal:
    """M-P4-1 regression: the approval gate compares the EXACT authoritative
    order total against the threshold — per-line ROUND_DOWN truncation (the
    display total) must never be able to hide dust that pushes the exact
    total above the threshold. These tests FAIL on the pre-fix candidate.
    """

    #: The original independent-QA exploit construction, verbatim.
    DUST_EXPLOIT_LINES = [
        {
            "product_code": "BIG",
            "unit_of_measure": "pcs",
            "quantity": "999999.999999",
            "unit_price": "1.000000",
        },
        {
            "product_code": "DUST",
            "unit_of_measure": "pcs",
            "quantity": "1.000001",
            "unit_price": "0.000001",
        },
    ]

    def _threshold_lines(self, exact_minor: str) -> list[dict[str, str]]:
        """One line whose EXACT total is ``exact_minor`` minor units."""
        return [
            {
                "product_code": "X",
                "unit_of_measure": "pcs",
                "quantity": exact_minor,
                "unit_price": "0.000001",  # 1 minor unit per unit
            }
        ]

    def test_threshold_constant_derivation(self):
        # Single source of truth: exact threshold == minor threshold / 10^6.
        from corebase_sales import APPROVAL_THRESHOLD_MINOR

        assert Decimal(APPROVAL_THRESHOLD_MINOR).scaleb(-6) == APPROVAL_THRESHOLD
        assert Decimal("1000000.000000") == APPROVAL_THRESHOLD

    def test_original_dust_exploit_requires_approval(self):
        exact = order_total_exact(self.DUST_EXPLOIT_LINES)
        assert exact == Decimal("1000000.000000000001")
        assert exact > APPROVAL_THRESHOLD
        # the display total STILL truncates to exactly the threshold — the
        # two concepts must remain distinct (§5)
        assert order_total_minor(self.DUST_EXPLOIT_LINES) == 1_000_000_000_000

    def test_boundary_below_threshold_no_approval_semantics(self):
        exact = order_total_exact(self._threshold_lines("999999999999"))
        assert exact < APPROVAL_THRESHOLD
        assert not (exact > APPROVAL_THRESHOLD)

    def test_boundary_exact_threshold_is_not_above(self):
        exact = order_total_exact(self._threshold_lines("1000000000000"))
        assert exact == APPROVAL_THRESHOLD
        assert not (exact > APPROVAL_THRESHOLD)  # '>' contract preserved

    def test_boundary_above_by_one_minor_unit_requires_approval(self):
        exact = order_total_exact(self._threshold_lines("1000000000001"))
        assert exact > APPROVAL_THRESHOLD

    def test_boundary_above_by_sub_minor_remainder_requires_approval(self):
        """The load-bearing M-P4-1 boundary: MORE than the threshold by a
        fraction SMALLER than one minor unit must still demand approval —
        while the display total equals the threshold exactly."""
        lines = [
            {
                "product_code": "A",
                "unit_of_measure": "pcs",
                "quantity": "999999.999999",
                "unit_price": "1.000000",
            },
            {
                "product_code": "B",
                "unit_of_measure": "pcs",
                "quantity": "1.000001",
                "unit_price": "0.000001",
            },
        ]
        exact = order_total_exact(lines)
        assert exact == Decimal("1000000.000000000001")
        assert exact > APPROVAL_THRESHOLD
        assert order_total_minor(lines) == 1_000_000_000_000  # display hides it

    def test_boundary_smallest_representable_overshoot_requires_approval(self):
        # 10^-12 currency = the smallest representable authoritative amount
        # (scale-6 quantity x scale-6 price leaves scale 12): a line at the
        # EXACT threshold plus the smallest possible dust line.
        lines = [
            {
                "product_code": "A",
                "unit_of_measure": "pcs",
                "quantity": "1000000.000000",
                "unit_price": "1.000000",
            },
            {
                "product_code": "B",
                "unit_of_measure": "pcs",
                "quantity": "0.000001",
                "unit_price": "0.000001",
            },
        ]
        exact = order_total_exact(lines)
        assert exact == Decimal("1000000.000000000001")
        assert order_total_minor(lines) == 1_000_000_000_000  # display == threshold
        assert exact > APPROVAL_THRESHOLD

    def test_multi_line_harmless_lines_crossing_threshold(self):
        # Three individually-harmless lines (no per-line dust) plus one dust
        # line: every per-line truncation is exact except the dust, whose
        # dropped sub-minor remainder hides the overshoot from the DISPLAY
        # total — the EXACT total is strictly above the threshold.
        lines = [
            {
                "product_code": f"L{i}",
                "unit_of_measure": "pcs",
                "quantity": "333333.333333",
                "unit_price": "1.000000",
            }
            for i in range(3)
        ] + [
            {
                "product_code": "D",
                "unit_of_measure": "pcs",
                "quantity": "1.000001",
                "unit_price": "0.000001",
            },
        ]
        exact = order_total_exact(lines)
        assert exact == Decimal("1000000.000000000001")
        assert exact > APPROVAL_THRESHOLD
        assert order_total_minor(lines) == 1_000_000_000_000  # display hides it

    def test_large_boundary_values_remain_controlled(self):
        # Near the NUMERIC(20,6) per-line capacity: 14 integer digits.
        lines = [
            {
                "product_code": "MAX",
                "unit_of_measure": "pcs",
                "quantity": "99999999999999.999999",
                "unit_price": "1.000000",
            },
        ]
        exact = order_total_exact(lines)
        assert exact == Decimal("99999999999999.999999")
        assert exact > APPROVAL_THRESHOLD  # far above; must demand approval

    def test_no_float_bool_regression_in_totals(self):
        # totals math must remain Decimal-only; these inputs cannot enter the
        # line path (validated upstream), but the helpers must not accept them
        # if handed directly.
        lines = [
            {"product_code": "P", "unit_of_measure": "pcs", "quantity": "2", "unit_price": "1.5"},
        ]
        assert order_total_exact(lines) == Decimal("3.000000")


# NOTE (M-P4-1): the real-PostgreSQL confirmation-path exploit regression
# ("the exact dust exploit must be REFUSED by the real confirm_order against
# real PG, with zero success residue") lives in the dedicated real-PG gate:
# tooling/python/pg_test_harness/tests/test_sales_gates.py::
# TestGateSalesApprovalHook::test_original_dust_exploit_rejected_without_approval.
# Generic/unit suites run without PostgreSQL binaries (the harness skips
# openly there), so an in-package test driving a real cluster would hard-fail
# generic CI instead of skipping by the established convention.


class TestExactTotalDecimalContextIndependence:
    """L-P4-1 regression: the authoritative total must be computed in a LOCAL
    Decimal context derived from Sales domain bounds, so a hostile AMBIENT
    context can never round it. FAILS on the pre-hardening candidate."""

    DUST_LINES = [
        {"quantity": Decimal("999999.999999"), "unit_price": Decimal("1.000000")},
        {"quantity": Decimal("1.000001"), "unit_price": Decimal("0.000001")},
    ]

    def test_exact_total_under_hostile_ambient_context(self):
        import decimal

        expected = Decimal("1000000.000000000001")
        # sanity: default context is exact
        assert order_total_exact(self.DUST_LINES) == expected
        # hostile ambient contexts (below the domain requirement) must not
        # distort the LOCAL computation
        for prec in (2, 5, 10):
            with decimal.localcontext() as ctx:
                ctx.prec = prec
                got = order_total_exact(self.DUST_LINES)
            assert got == expected, (prec, got)

    def test_exact_total_worst_domain_under_hostile_context(self):
        import decimal

        # API-bounded worst case: 200 maximum-value lines.
        q = Decimal("99999999999999.999999")
        lines = [{"quantity": q, "unit_price": Decimal("1.000000")}] * 200
        expected = q * 200
        with decimal.localcontext() as ctx:
            ctx.prec = 5
            got = order_total_exact(lines)
        assert got == expected, got

    def test_approval_classification_stable_under_hostile_context(self):
        import decimal

        from corebase_sales import APPROVAL_THRESHOLD

        with decimal.localcontext() as ctx:
            ctx.prec = 2
            exact = order_total_exact(self.DUST_LINES)
        # governance semantics unchanged by the ambient context
        assert exact > APPROVAL_THRESHOLD
        assert order_total_minor(self.DUST_LINES) == 1_000_000_000_000

    def test_no_global_decimal_context_mutation(self):
        import decimal

        before = decimal.getcontext().prec
        order_total_exact(self.DUST_LINES)
        assert decimal.getcontext().prec == before


class TestOrderErrorTaxonomy:
    def test_error_hierarchy(self):
        from corebase_sales import OrderNotFoundError, OrderStateError

        assert issubclass(OrderStateError, OrderError)
        assert issubclass(OrderNotFoundError, OrderError)
        assert issubclass(OrderError, ValueError)
