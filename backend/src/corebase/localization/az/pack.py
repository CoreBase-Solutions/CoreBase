"""Azerbaijan (AZ) Country Pack — effective-dated tax rules & IFRS-aligned AZ CoA.

See docs/localization/az/SOURCES.md for verified statutory references.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from corebase.localization.protocols import CoAAccountTemplate, TaxRule

_AZ_TAX_RULES: tuple[TaxRule, ...] = (
    TaxRule(
        code="AZ_VAT_18",
        name="Standard VAT (ƏDV 18%)",
        rate_percent=Decimal("18.000000"),
        effective_from=date(2001, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 173",
    ),
    TaxRule(
        code="AZ_VAT_0",
        name="Zero-Rated VAT (0% Export)",
        rate_percent=Decimal("0.000000"),
        effective_from=date(2001, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 165",
    ),
    TaxRule(
        code="AZ_VAT_EXEMPT",
        name="VAT-Exempt Supply",
        rate_percent=Decimal("0.000000"),
        effective_from=date(2001, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 164",
    ),
    TaxRule(
        code="AZ_SIMPLIFIED_2",
        name="Simplified Tax (Sadələşdirilmiş vergi 2%)",
        rate_percent=Decimal("2.000000"),
        effective_from=date(2019, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 220.1",
    ),
)

_AZ_COA_TEMPLATE: tuple[CoAAccountTemplate, ...] = (
    CoAAccountTemplate("205", "Inventory (Mallar)", "asset"),
    CoAAccountTemplate("211", "Accounts Receivable (Alıcıların borcları)", "asset"),
    CoAAccountTemplate("221", "Cash on Hand (Kassa)", "asset"),
    CoAAccountTemplate("223", "Bank Accounts (Bank hesablaşma hesabları)", "asset"),
    CoAAccountTemplate("241", "Input VAT Recoverable (Əvəzləşdirilən ƏDV)", "asset"),
    CoAAccountTemplate("301", "Share Capital (Nizamnamə kapitalı)", "equity"),
    CoAAccountTemplate("341", "Retained Earnings (Bölüşdürülməmiş mənfəət)", "equity"),
    CoAAccountTemplate("521", "Tax & VAT Payable (Vergi öhdəlikləri)", "liability"),
    CoAAccountTemplate("531", "Accounts Payable (Malsatanlara borclar)", "liability"),
    CoAAccountTemplate("601", "Sales Revenue (Satış gəliri)", "revenue"),
    CoAAccountTemplate("701", "Cost of Sales (Satışın maya dəyəri)", "expense"),
    CoAAccountTemplate("721", "Administrative Expenses (İnzibati xərclər)", "expense"),
)


class AzerbaijanPack:
    country_code: str = "AZ"
    default_currency: str = "AZN"

    def tax_rules(self, as_of: date) -> tuple[TaxRule, ...]:
        return tuple(
            r
            for r in _AZ_TAX_RULES
            if r.effective_from <= as_of and (r.effective_to is None or as_of <= r.effective_to)
        )

    def coa_template(self) -> tuple[CoAAccountTemplate, ...]:
        return _AZ_COA_TEMPLATE
