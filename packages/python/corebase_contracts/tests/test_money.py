"""Money behavioral + property tests — INV-09 (never floating-point)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from corebase_contracts import (
    Money,
    add_money,
    compare_money,
    money_from_string,
    parse_money,
    subtract_money,
)
from corebase_contracts.money import MoneyError


def minor(units: int, currency: str = "USD") -> Money:
    return Money(minor_units=units, currency=currency)


class TestParsing:
    def test_accepts_integer_minor_units(self):
        assert parse_money({"minor_units": 1234, "currency": "USD"}).minor_units == 1234

    def test_accepts_money_instance_passthrough(self):
        m = Money(minor_units=5, currency="EUR")
        assert parse_money(m) is m

    def test_rejects_float_amounts(self):
        with pytest.raises(MoneyError):
            parse_money({"minor_units": 12.34, "currency": "USD"})

    def test_rejects_bool_amounts(self):
        with pytest.raises(MoneyError):
            parse_money({"minor_units": True, "currency": "USD"})

    def test_rejects_bad_currency(self):
        with pytest.raises(MoneyError):
            parse_money({"minor_units": 1, "currency": "usd"})
        with pytest.raises(MoneyError):
            parse_money({"minor_units": 1, "currency": "USDD"})

    def test_rejects_extra_fields(self):
        with pytest.raises(MoneyError):
            parse_money({"minor_units": 1, "currency": "USD", "note": "x"})  # type: ignore[arg-type]

    def test_string_parses_exact_two_decimals(self):
        assert money_from_string("12.34", "USD").minor_units == 1234
        assert money_from_string("-0.99", "USD").minor_units == -99
        assert money_from_string("0.05", "AZN").minor_units == 5

    def test_string_rejects_wrong_scale(self):
        for bad in ("12.3", "12.345", "12"):
            with pytest.raises(MoneyError):
                money_from_string(bad, "USD")

    def test_string_rejects_nonsense(self):
        with pytest.raises(MoneyError):
            money_from_string("1,234.56", "USD")


class TestArithmetic:
    def test_adds_same_currency(self):
        assert add_money(minor(100), minor(23)).minor_units == 123

    def test_subtracts_same_currency(self):
        assert subtract_money(minor(100), minor(23)).minor_units == 77

    def test_rejects_cross_currency_addition(self):
        with pytest.raises(MoneyError):
            add_money(minor(100, "USD"), minor(100, "EUR"))

    def test_rejects_cross_currency_comparison(self):
        with pytest.raises(MoneyError):
            compare_money(minor(1, "USD"), minor(2, "EUR"))

    def test_compare_orders_values(self):
        assert compare_money(minor(1), minor(2)) == -1
        assert compare_money(minor(2), minor(1)) == 1
        assert compare_money(minor(2), minor(2)) == 0


class TestValueSemantics:
    def test_addition_does_not_mutate_operands(self):
        a, b = minor(10), minor(5)
        add_money(a, b)
        assert a.minor_units == 10 and b.minor_units == 5

    def test_money_is_frozen(self):
        m = minor(1)
        with pytest.raises(ValidationError):
            m.minor_units = 2  # type: ignore[misc]


CURRENCY_STRATEGY = st.sampled_from(["USD", "EUR", "AZN", "JPY"])
AMOUNT_STRATEGY = st.integers(min_value=-(2**62), max_value=2**62)


class TestMoneyProperties:
    """Property tests (§27: property tests for money arithmetic)."""

    @given(AMOUNT_STRATEGY, AMOUNT_STRATEGY, CURRENCY_STRATEGY)
    def test_addition_commutative(self, a: int, b: int, c: str) -> None:
        x, y = Money(minor_units=a, currency=c), Money(minor_units=b, currency=c)
        assert add_money(x, y) == add_money(y, x)

    @given(AMOUNT_STRATEGY, AMOUNT_STRATEGY, CURRENCY_STRATEGY)
    def test_subtract_is_inverse_of_add(self, a: int, b: int, c: str) -> None:
        x, y = Money(minor_units=a, currency=c), Money(minor_units=b, currency=c)
        assert subtract_money(add_money(x, y), y) == x

    @given(AMOUNT_STRATEGY, AMOUNT_STRATEGY, CURRENCY_STRATEGY)
    def test_compare_consistent_with_subtraction_sign(self, a: int, b: int, c: str) -> None:
        x, y = Money(minor_units=a, currency=c), Money(minor_units=b, currency=c)
        diff = subtract_money(x, y).minor_units
        expected = 0 if diff == 0 else (-1 if diff < 0 else 1)
        assert compare_money(x, y) == expected

    @given(AMOUNT_STRATEGY, CURRENCY_STRATEGY)
    def test_no_float_ever_materializes(self, a: int, c: str) -> None:
        m = Money(minor_units=a, currency=c)
        assert isinstance(m.minor_units, int) and not isinstance(m.minor_units, bool)

    @given(AMOUNT_STRATEGY, CURRENCY_STRATEGY)
    def test_serialization_roundtrip(self, a: int, c: str) -> None:
        m = Money(minor_units=a, currency=c)
        assert Money.model_validate_json(m.model_dump_json()) == m
