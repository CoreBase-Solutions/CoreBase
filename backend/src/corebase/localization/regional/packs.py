"""Regional Country Packs: Georgia (GE/GEL), Uzbekistan (UZ/UZS), Kazakhstan (KZ/KZT)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from corebase.localization.protocols import CoAAccountTemplate, TaxRule

_REGIONAL_BASE_COA: tuple[CoAAccountTemplate, ...] = (
    CoAAccountTemplate("1010", "Cash on Hand", "asset"),
    CoAAccountTemplate("1030", "Bank Accounts", "asset"),
    CoAAccountTemplate("1210", "Accounts Receivable", "asset"),
    CoAAccountTemplate("1310", "Inventory", "asset"),
    CoAAccountTemplate("2410", "Property, Plant & Equipment", "asset"),
    CoAAccountTemplate("3110", "Accounts Payable", "liability"),
    CoAAccountTemplate("3310", "Tax & VAT Payable", "liability"),
    CoAAccountTemplate("3350", "Payroll Payable", "liability"),
    CoAAccountTemplate("5010", "Share Capital", "equity"),
    CoAAccountTemplate("5310", "Retained Earnings", "equity"),
    CoAAccountTemplate("6010", "Sales Revenue", "revenue"),
    CoAAccountTemplate("7010", "Cost of Goods Sold", "expense"),
    CoAAccountTemplate("7210", "Administrative Expenses", "expense"),
)


class GeorgiaPack:
    """Georgia (GE / GEL) localization pack — RS.ge e-Waybill & 18% VAT."""

    country_code = "GE"
    default_currency = "GEL"

    def tax_rules(self, as_of: date) -> tuple[TaxRule, ...]:
        rules = (
            TaxRule(
                "GE_VAT_18",
                "Georgia Standard VAT 18%",
                Decimal("18.00"),
                date(2020, 1, 1),
                None,
                "Tax Code of Georgia",
            ),
            TaxRule(
                "GE_VAT_0",
                "Georgia Export VAT 0%",
                Decimal("0.00"),
                date(2020, 1, 1),
                None,
                "Tax Code of Georgia",
            ),
            TaxRule(
                "GE_SMALL_1",
                "Small Business Turnover Tax 1%",
                Decimal("1.00"),
                date(2020, 1, 1),
                None,
                "Tax Code of Georgia",
            ),
            TaxRule(
                "GE_CIT_15",
                "Estonian-model Distributed Profit Tax 15%",
                Decimal("15.00"),
                date(2020, 1, 1),
                None,
                "Tax Code of Georgia",
            ),
        )
        return tuple(
            r
            for r in rules
            if r.effective_from <= as_of and (r.effective_to is None or as_of <= r.effective_to)
        )

    def coa_template(self) -> tuple[CoAAccountTemplate, ...]:
        return _REGIONAL_BASE_COA


class UzbekistanPack:
    """Uzbekistan (UZ / UZS) localization pack — Didox/Soliq e-Invoice & 12% VAT."""

    country_code = "UZ"
    default_currency = "UZS"

    def tax_rules(self, as_of: date) -> tuple[TaxRule, ...]:
        rules = (
            TaxRule(
                "UZ_VAT_12",
                "Uzbekistan Standard VAT 12%",
                Decimal("12.00"),
                date(2023, 1, 1),
                None,
                "Tax Code of Uzbekistan",
            ),
            TaxRule(
                "UZ_TURNOVER_4",
                "Turnover Tax 4%",
                Decimal("4.00"),
                date(2023, 1, 1),
                None,
                "Tax Code of Uzbekistan",
            ),
            TaxRule(
                "UZ_CIT_15",
                "Corporate Profit Tax 15%",
                Decimal("15.00"),
                date(2023, 1, 1),
                None,
                "Tax Code of Uzbekistan",
            ),
        )
        return tuple(
            r
            for r in rules
            if r.effective_from <= as_of and (r.effective_to is None or as_of <= r.effective_to)
        )

    def coa_template(self) -> tuple[CoAAccountTemplate, ...]:
        return _REGIONAL_BASE_COA


class KazakhstanPack:
    """Kazakhstan (KZ / KZT) localization pack — IS ESF / SNT & 12% VAT."""

    country_code = "KZ"
    default_currency = "KZT"

    def tax_rules(self, as_of: date) -> tuple[TaxRule, ...]:
        rules = (
            TaxRule(
                "KZ_VAT_12",
                "Kazakhstan Standard VAT 12%",
                Decimal("12.00"),
                date(2020, 1, 1),
                None,
                "Tax Code of Kazakhstan",
            ),
            TaxRule(
                "KZ_SIMP_3",
                "Simplified Declaration 3%",
                Decimal("3.00"),
                date(2020, 1, 1),
                None,
                "Tax Code of Kazakhstan",
            ),
            TaxRule(
                "KZ_CIT_20",
                "Corporate Income Tax 20%",
                Decimal("20.00"),
                date(2020, 1, 1),
                None,
                "Tax Code of Kazakhstan",
            ),
        )
        return tuple(
            r
            for r in rules
            if r.effective_from <= as_of and (r.effective_to is None or as_of <= r.effective_to)
        )

    def coa_template(self) -> tuple[CoAAccountTemplate, ...]:
        return _REGIONAL_BASE_COA
