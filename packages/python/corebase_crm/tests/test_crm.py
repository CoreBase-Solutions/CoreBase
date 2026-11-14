"""CRM unit tests — pure-logic proofs (no database required).

The real-PostgreSQL coverage (module lifecycle, RLS, composite FKs, API
authorization matrices, outbox delivery, concurrency) runs in
``pg_test_harness``; these tests pin the contracts that must hold BEFORE any
database is involved.
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from corebase_crm import (
    CRM_EVENTS,
    CRM_MANIFEST,
    CRM_MODULE_NAME,
    CrmActivityError,
    CrmDealError,
    CrmLeadError,
)
from corebase_crm.api import DealCreateBody
from corebase_crm.deals import _check_expected_value, _parse_expected_value, resolve_expected_value
from corebase_crm.manifest import CRM_PERMISSIONS
from corebase_manifest import validate_manifest


class TestCrmManifest:
    def test_manifest_is_valid_against_the_registry_contract(self):
        result = validate_manifest(CRM_MANIFEST)
        assert result.valid, [i.code for i in result.issues]
        assert result.manifest is not None
        assert result.manifest.name == CRM_MODULE_NAME
        assert result.manifest.tier == "business-module"

    def test_module_tier_may_not_be_required_upward(self):
        # ADR-0007/0019 direction: a business module must never be a
        # dependency of a lower tier. (The CRM manifest itself declares no
        # requirements — assert the direction stays machine-checked.)
        from corebase_manifest import is_tier_dependency_allowed

        assert is_tier_dependency_allowed("business-module", "business-foundation")
        assert not is_tier_dependency_allowed("business-foundation", "business-module")
        assert not is_tier_dependency_allowed("platform-core", "business-module")

    def test_every_declared_event_matches_the_emitter_vocabulary(self):
        manifest_events = set(CRM_MANIFEST["contributes"]["events"]["emits"])
        assert manifest_events == set(CRM_EVENTS)

    def test_permission_keys_are_namespaced_to_the_module(self):
        for perm in CRM_PERMISSIONS:
            assert perm["key"].startswith("corebase.crm.")

    def test_no_pricing_vocabulary_in_crm_manifest(self):
        # §6 boundary: pricing belongs to Sales (§30 Phase 4 row), never CRM.
        text = str(CRM_MANIFEST).lower()
        for banned in ("price", "pricing", "discount", "checkout", "payment", "billing"):
            assert banned not in text, banned


class TestDealExactValueBoundary:
    def test_exact_decimal_accepted_and_quantized(self):
        pair = _check_expected_value(Decimal("1234.567891"), "usd")
        assert pair is not None
        assert pair[0] == Decimal("1234.567891")
        assert pair[1] == "USD"

    def test_float_rejected(self):
        with pytest.raises(CrmDealError):
            _check_expected_value(1234.56, "USD")  # type: ignore[arg-type]

    def test_bool_rejected(self):
        with pytest.raises(CrmDealError):
            _check_expected_value(True, "USD")  # type: ignore[arg-type]

    def test_zero_and_negative_rejected(self):
        with pytest.raises(CrmDealError):
            _check_expected_value(Decimal("0"), "USD")
        with pytest.raises(CrmDealError):
            _check_expected_value(Decimal("-1"), "USD")

    def test_beyond_six_digit_scale_rejected_not_rounded(self):
        with pytest.raises(CrmDealError):
            _check_expected_value(Decimal("0.0000005"), "USD")

    def test_currency_required_alongside_value(self):
        with pytest.raises(CrmDealError):
            _check_expected_value(Decimal("10"), None)
        with pytest.raises(CrmDealError):
            _check_expected_value(None, "USD")

    def test_currency_must_be_alpha3(self):
        with pytest.raises(CrmDealError):
            _check_expected_value(Decimal("10"), "US")
        with pytest.raises(CrmDealError):
            _check_expected_value(Decimal("10"), "us1")

    def test_decimal_string_parsing_is_exact(self):
        assert _parse_expected_value("1234.567891") == Decimal("1234.567891")
        with pytest.raises(CrmDealError):
            _parse_expected_value("not-a-number")
        with pytest.raises(CrmDealError):
            _parse_expected_value("NaN")

    def test_none_pair_is_legal(self):
        assert _check_expected_value(None, None) is None

    def test_parser_type_contract_rejects_non_exact_inputs(self):
        """M-NEW defense in depth: the canonical parser must enforce the SAME
        type contract as ``_check_expected_value`` — Decimal(bool|float) would
        otherwise silently accept non-exact input the invariant must reject
        (pre-fix, ``resolve_expected_value(1.5, 'USD')`` returned a pair).
        These cases FAIL on the pre-remediation candidate."""
        for hostile in (1.5, True, False, 42):
            with pytest.raises(CrmDealError):
                resolve_expected_value(hostile, "USD")  # type: ignore[arg-type]

    def test_whitespace_padded_numeric_string_is_semantically_valid(self):
        # I-NEW (informational): the Decimal constructor strips surrounding
        # whitespace; the VALUE ' 10 ' is the same value as '10' and is
        # accepted — notation is not validated, value is.
        assert resolve_expected_value(" 10 ", "USD") == (Decimal("10.000000"), "USD")


class TestDealMagnitudeBoundary:
    """M-1 regression: the persistence column NUMERIC(20,6) is authoritative
    for capacity — 14 integer digits max. A value whose integer magnitude
    cannot fit the column is rejected at the domain boundary, BEFORE
    PostgreSQL could raise NumericValueOutOfRange (which used to surface as
    an unhandled 500). These tests FAIL on the pre-remediation candidate.

    Zero/negative/float/bool/scale rules are pinned by
    ``TestDealExactValueBoundary`` above and remain in force unchanged.
    """

    def test_maximum_valid_magnitude_is_accepted(self):
        # 14 integer digits + 6 fractional digits: the exact column capacity.
        pair = _check_expected_value(Decimal("99999999999999.999999"), "USD")
        assert pair == (Decimal("99999999999999.999999"), "USD")

    def test_first_overflowing_magnitude_is_rejected(self):
        # 10**14 — passes sign/scale rules but cannot fit the column.
        with pytest.raises(CrmDealError):
            _check_expected_value(Decimal("100000000000000"), "USD")

    def test_exponent_form_of_overflow_is_rejected(self):
        with pytest.raises(CrmDealError):
            _check_expected_value(Decimal("1e14"), "USD")

    def test_twenty_integer_digits_rejected(self):
        with pytest.raises(CrmDealError):
            _check_expected_value(Decimal("99999999999999999999"), "USD")

    def test_max_plus_smallest_increment_rejected(self):
        with pytest.raises(CrmDealError):
            _check_expected_value(Decimal("99999999999999.999999") + Decimal("0.000001"), "USD")

    def test_extreme_exponent_magnitude_is_controlled_domain_rejection(self):
        """M-NEW regression: very-large-exponent values whose QUANTIZED form
        exceeds the Decimal context precision ("1e22", "1e300") used to make
        ``quantize()`` raise a raw ``decimal.InvalidOperation`` — an
        ArithmeticError outside the parse guard — which escaped as an
        unhandled 500. The magnitude gate must fire FIRST, as the canonical
        ``CrmDealError``. FAILS on the pre-remediation candidate."""
        for hostile in ("1e22", "1E+22", "1e28", "1e29", "1e100", "1e300", "1e9999"):
            with pytest.raises(CrmDealError, match="exceeds the 14-digit integer"):
                _check_expected_value(Decimal(hostile), "USD")

    def test_extreme_exponent_rejected_through_canonical_resolver(self):
        """M-NEW through the exact user-facing path (string edge -> parse ->
        check): no ``decimal.InvalidOperation`` may escape."""
        for hostile in ("1e22", "1e300"):
            with pytest.raises(CrmDealError, match="exceeds the 14-digit integer"):
                resolve_expected_value(hostile, "USD")

    def test_magnitude_gate_is_independent_of_ambient_context_precision(self):
        """The persistence contract is NUMERIC(20,6), not the ambient Decimal
        context: with a hostile process-wide precision of 1 the legal boundary
        value must STILL validate and the extreme exponent must STILL be
        rejected by the magnitude gate (never by a context accident)."""
        from decimal import localcontext

        with localcontext() as ctx:
            ctx.prec = 1
            assert resolve_expected_value("99999999999999.999999", "USD") == (
                Decimal("99999999999999.999999"),
                "USD",
            )
            with pytest.raises(CrmDealError, match="exceeds the 14-digit integer"):
                resolve_expected_value("1e22", "USD")
            # Sub-unit magnitudes keep a negative adjusted() and must not trip
            # the magnitude gate; the scale rule remains the rejection reason.
            with pytest.raises(CrmDealError, match="money scale"):
                resolve_expected_value("1e-7", "USD")


class TestValueCurrencyPairingInvariant:
    """M-2 regression: ``expected_value IS NULL IFF currency IS NULL`` is the
    ONE canonical invariant, enforced by ``resolve_expected_value`` — the
    function both the service and the API schema apply. Currency-only used to
    be silently dropped to a 201 with ``currency: null``; it must now be
    rejected. These tests FAIL on the pre-remediation candidate."""

    def test_neither_supplied_is_valid(self):
        assert resolve_expected_value(None, None) is None

    def test_valid_pair_is_accepted_and_normalized(self):
        assert resolve_expected_value("4200.5", "usd") == (Decimal("4200.5"), "USD")

    def test_value_only_rejected(self):
        with pytest.raises(CrmDealError):
            resolve_expected_value("10", None)

    def test_currency_only_rejected(self):
        with pytest.raises(CrmDealError):
            resolve_expected_value(None, "USD")

    def test_invalid_currency_with_valid_value_rejected(self):
        with pytest.raises(CrmDealError):
            resolve_expected_value("10", "US1")

    def test_overflow_pair_rejected(self):
        with pytest.raises(CrmDealError):
            resolve_expected_value("100000000000000", "USD")

    def test_extreme_exponent_pair_rejected_not_crashed(self):
        """M-NEW regression on the M-2 pairing path: the canonical resolver
        must raise the canonical error — never ``decimal.InvalidOperation``.
        FAILS on the pre-remediation candidate."""
        with pytest.raises(CrmDealError, match="exceeds the 14-digit integer"):
            resolve_expected_value("1e300", "USD")


class TestDealCreateBodyInvariant:
    """M-1/M-2 at the API edge: DealCreateBody applies the SAME canonical
    function in a model validator, so an unrepresentable magnitude or an
    unpaired field is a 422 validation failure — never a database error and
    never silent normalization."""

    def test_currency_only_is_rejected_at_schema(self):
        with pytest.raises(ValidationError):
            DealCreateBody(title="T", party_id=uuid4(), currency="USD")

    def test_value_only_is_rejected_at_schema(self):
        with pytest.raises(ValidationError):
            DealCreateBody(title="T", party_id=uuid4(), expected_value="10")

    def test_overflow_is_rejected_at_schema(self):
        with pytest.raises(ValidationError):
            DealCreateBody(
                title="T", party_id=uuid4(), expected_value="100000000000000", currency="USD"
            )

    def test_extreme_exponent_is_rejected_at_schema_never_crashes(self):
        """M-NEW at the API edge: "1e22"/"1e300" must be a 422-class
        validation failure. Pre-fix, the raw ``decimal.InvalidOperation``
        propagated through the model validator (a non-ValueError escapes
        pydantic unwrapping), producing a hostile 500. FAILS pre-fix."""
        for hostile in ("1e22", "1e300"):
            with pytest.raises(ValidationError):
                DealCreateBody(title="T", party_id=uuid4(), expected_value=hostile, currency="USD")

    def test_neither_is_accepted(self):
        body = DealCreateBody(title="T", party_id=uuid4())
        assert body.expected_value is None
        assert body.currency is None

    def test_valid_pair_is_accepted(self):
        body = DealCreateBody(title="T", party_id=uuid4(), expected_value="12.5", currency="EUR")
        assert body.expected_value == "12.5"
        assert body.currency == "EUR"


class TestLeadLifecycleContracts:
    def test_lead_errors_are_value_errors(self):
        assert issubclass(CrmLeadError, ValueError)

    def test_lead_state_error_is_domain_error(self):
        from corebase_crm import CrmLeadStateError

        assert issubclass(CrmLeadStateError, CrmLeadError)

    def test_unknown_crm_event_rejected_by_emitter_contract(self):
        # The emitter vocabulary is closed; typos must fail fast, not create
        # rogue event names in the outbox.
        from corebase_crm.events import CRM_EVENTS as DECLARED

        assert "crm.deal.won" in DECLARED
        assert "crm.deal.closed" not in DECLARED


class TestActivitySubjectBounds:
    def test_subject_vocabulary_is_bounded_to_crm(self):
        # ADR-0020 §5: the polymorphic pattern stays bounded — no open
        # subject types, ever. Validation happens before any I/O.
        from corebase_crm.activities import validate_subject_type

        assert validate_subject_type("deal") == "deal"
        assert validate_subject_type("contact") == "contact"
        assert validate_subject_type("lead") == "lead"
        with pytest.raises(CrmActivityError):
            validate_subject_type("hospital_patient")
        with pytest.raises(CrmActivityError):
            validate_subject_type("")
