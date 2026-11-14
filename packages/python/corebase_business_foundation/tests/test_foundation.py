"""Foundation unit tests — pure-logic proofs (INV-09 discipline, ADR-0021).

The real-PostgreSQL coverage (RLS, composite FKs, numbering concurrency) runs
in ``pg_test_harness``; these tests cover the exactness and validation logic
that must hold BEFORE any database is involved.
"""

from decimal import Decimal

import pytest

from corebase_business_foundation.money_persistence import (
    MONEY_SCALE,
    MoneyPersistenceError,
    amount_to_money,
    money_to_amount,
    quantize_amount,
)
from corebase_business_foundation.numbering import (
    NumberSeriesError,
    render_series_number,
)
from corebase_business_foundation.parties import PartyError
from corebase_business_foundation.units import UnitError, validate_factor
from corebase_contracts import Money


class TestMoneyPersistence:
    def test_round_trip_is_exact(self):
        money = Money(minor_units=12345678, currency="USD")
        amount = money_to_amount(money)
        assert amount == Decimal("12.345678")
        restored = amount_to_money(amount, "USD")
        assert restored == money

    def test_negative_amounts_round_trip(self):
        money = Money(minor_units=-1, currency="EUR")
        amount = money_to_amount(money)
        assert amount == Decimal("-0.000001")
        assert amount_to_money(amount, "EUR") == money

    def test_scale_is_canonical(self):
        assert MONEY_SCALE == 6
        assert money_to_amount(Money(minor_units=0, currency="USD")) == Decimal("0.000000")

    def test_float_amount_is_rejected(self):
        with pytest.raises(MoneyPersistenceError):
            amount_to_money(12.34, "USD")  # type: ignore[arg-type]

    def test_bool_amount_is_rejected(self):
        with pytest.raises(MoneyPersistenceError):
            amount_to_money(True, "USD")  # type: ignore[arg-type]

    def test_beyond_scale_is_rejected_not_silently_rounded(self):
        with pytest.raises(MoneyPersistenceError):
            amount_to_money(Decimal("0.0000005"), "USD")

    def test_quantize_uses_explicit_mode(self):
        assert quantize_amount(Decimal("1.2345675"), "half-up") == Decimal("1.234568")
        assert quantize_amount(Decimal("1.2345675"), "half-down") == Decimal("1.234567")
        assert quantize_amount(Decimal("1.2345675"), "floor") == Decimal("1.234567")
        assert quantize_amount(Decimal("1.2345675"), "ceil") == Decimal("1.234568")

    def test_quantize_rejects_floats(self):
        with pytest.raises(MoneyPersistenceError):
            quantize_amount(1.5, "half-up")  # type: ignore[arg-type]


class TestNumberRendering:
    def test_render_prefix_and_counter(self):
        assert render_series_number(42, prefix="INV") == "INV-00000042"

    def test_render_with_year_scope(self):
        assert render_series_number(7, prefix="INV", year_scope=2026) == "INV-2026-00000007"

    def test_render_without_prefix(self):
        assert render_series_number(1) == "00000001"

    def test_negative_counter_rejected(self):
        with pytest.raises(NumberSeriesError):
            render_series_number(-1)

    def test_width_bounds(self):
        assert render_series_number(5, width=1) == "5"
        with pytest.raises(NumberSeriesError):
            render_series_number(5, width=0)
        with pytest.raises(NumberSeriesError):
            render_series_number(5, width=19)


class TestUnitFactorValidation:
    def test_exact_decimal_factor_accepted(self):
        assert validate_factor(Decimal("0.3048")) == Decimal("0.3048000000")

    def test_float_factor_rejected(self):
        with pytest.raises(UnitError):
            validate_factor(0.3048)  # type: ignore[arg-type]

    def test_bool_factor_rejected(self):
        with pytest.raises(UnitError):
            validate_factor(True)  # type: ignore[arg-type]

    def test_negative_and_zero_rejected(self):
        with pytest.raises(UnitError):
            validate_factor(Decimal("-1"))
        with pytest.raises(UnitError):
            validate_factor(Decimal("0"))

    def test_beyond_ten_digit_scale_rejected(self):
        with pytest.raises(UnitError):
            validate_factor(Decimal("1.00000000001"))


class TestPartyValidation:
    def test_kind_vocabulary_is_closed(self):
        from corebase_business_foundation.parties import _KINDS

        assert set(_KINDS) == {"person", "organization"}

    def test_error_is_value_error(self):
        assert issubclass(PartyError, ValueError)


class TestPackageSurface:
    def test_version_and_exports(self):
        import corebase_business_foundation as f

        assert f.__version__
        for name in (
            "Party",
            "PartyService",
            "NumberingService",
            "UnitService",
            "amount_to_money",
            "money_to_amount",
            "foundation_routers",
        ):
            assert hasattr(f, name), name
