"""Azerbaijan (AZ) Country Pack — 2026 effective-dated tax rules & full MMUS/IFRS CoA."""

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
        code="AZ_VAT_REVERSE_18",
        name="Non-Resident Reverse-Charge VAT (ƏDV 18% — VM m. 169)",
        rate_percent=Decimal("18.000000"),
        effective_from=date(2001, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 169",
    ),
    TaxRule(
        code="AZ_SIMPLIFIED_2",
        name="Simplified Tax (Sadələşdirilmiş vergi 2%)",
        rate_percent=Decimal("2.000000"),
        effective_from=date(2019, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 220.1",
    ),
    TaxRule(
        code="AZ_CATERING_CASH_8",
        name="Public Catering Simplified Tax — Cash (8%)",
        rate_percent=Decimal("8.000000"),
        effective_from=date(2026, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 220.1-1 (2026)",
    ),
    TaxRule(
        code="AZ_CATERING_POS_6",
        name="Public Catering Simplified Tax — POS Cashless (6%)",
        rate_percent=Decimal("6.000000"),
        effective_from=date(2026, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 220.1-1 (2026)",
    ),
    TaxRule(
        code="AZ_PROFIT_20",
        name="Corporate Profit Tax (Mənfəət vergisi 20%)",
        rate_percent=Decimal("20.000000"),
        effective_from=date(2010, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 105",
    ),
    TaxRule(
        code="AZ_PROFIT_MICRO_5",
        name="Micro-Enterprise Profit Tax (75% Relief -> Effective 5%)",
        rate_percent=Decimal("5.000000"),
        effective_from=date(2024, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 106.1.20 (≥3 avg employees)",
    ),
    TaxRule(
        code="AZ_WHT_DIVIDEND_5",
        name="Withholding Tax — Dividends (ÖMV 5%)",
        rate_percent=Decimal("5.000000"),
        effective_from=date(2024, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 122",
    ),
    TaxRule(
        code="AZ_WHT_STANDARD_10",
        name="Withholding Tax — Rent / Interest / Royalty / Non-Resident (ÖMV 10%)",
        rate_percent=Decimal("10.000000"),
        effective_from=date(2001, 1, 1),
        citation="Tax Code of the Republic of Azerbaijan, Art. 123–125",
    ),
)

# Full hierarchical Azerbaijan MMUS / IFRS Chart of Accounts (101-901)
_AZ_COA_TEMPLATE: tuple[CoAAccountTemplate, ...] = (
    # 1xx Non-Current Assets (Uzunmüddətli aktivlər)
    CoAAccountTemplate("101", "Intangible Assets (Qeyri-maddi aktivlər)", "asset"),
    CoAAccountTemplate(
        "102", "Accumulated Amortization (Qeyri-maddi aktivlərin amortizasiyası)", "asset"
    ),
    CoAAccountTemplate("111", "Property, Plant & Equipment (Əsas vəsaitlər)", "asset"),
    CoAAccountTemplate("112", "Accumulated Depreciation (Yığılmış amortizasiya)", "asset"),
    CoAAccountTemplate(
        "113", "Capital Expenditure in Progress (Əsas vəsaitlər üzrə kapital qoyuluşları)", "asset"
    ),
    CoAAccountTemplate("151", "Long-Term Investments (Uzunmüddətli investisiyalar)", "asset"),
    CoAAccountTemplate("171", "Long-Term Receivables (Uzunmüddətli debitor borcları)", "asset"),
    CoAAccountTemplate("181", "Deferred Tax Assets (Təxirə salınmış vergi aktivləri)", "asset"),
    # 2xx Current Assets (Short-term assets)
    CoAAccountTemplate("201", "Raw Materials (Xammal və materiallar)", "asset"),
    CoAAccountTemplate("202", "Work in Progress (İstehsalat məsrəfləri)", "asset"),
    CoAAccountTemplate("204", "Finished Goods (Hazır məhsul)", "asset"),
    CoAAccountTemplate("205", "Inventory / Goods (Mallar)", "asset"),
    CoAAccountTemplate("207", "Other Inventories (Digər ehtiyatlar)", "asset"),
    CoAAccountTemplate(
        "211", "Accounts Receivable (Alıcıların və sifarişçilərin borcları)", "asset"
    ),
    CoAAccountTemplate("214", "Doubtful Debt Allowance (Şübhəli borclar üzrə düzəlişlər)", "asset"),
    CoAAccountTemplate(
        "217", "Other Short-Term Receivables (Digər qısamüddətli debitor borcları)", "asset"
    ),
    CoAAccountTemplate("221", "Cash on Hand (Kassa)", "asset"),
    CoAAccountTemplate("222", "Cash in Transit (Yolda olan pul köçürmələri)", "asset"),
    CoAAccountTemplate("223", "Bank Accounts (Bank hesablaşma hesabları)", "asset"),
    CoAAccountTemplate("224", "Deposit Accounts (Tələbli bank depozitləri)", "asset"),
    CoAAccountTemplate("225", "Other Cash Equivalents (Digər pul ekvivalentləri)", "asset"),
    CoAAccountTemplate("226", "VAT Deposit Account (ƏDV Depozit Hesabı)", "asset"),
    CoAAccountTemplate("241", "Input VAT Recoverable (Əvəzləşdirilən ƏDV)", "asset"),
    CoAAccountTemplate("242", "Prepaid Expenses (Gələcək dövrlərin xərcləri)", "asset"),
    CoAAccountTemplate("243", "Advances to Suppliers (Verilmiş avanslar)", "asset"),
    CoAAccountTemplate(
        "244", "Accountable Persons / Advances (Təhtəlhesab şəxslərlə hesablaşmalar)", "asset"
    ),
    CoAAccountTemplate("245", "Prepaid Taxes (Artıq ödənilmiş vergilər)", "asset"),
    # 3xx Equity (Kapital)
    CoAAccountTemplate("301", "Share Capital (Nizamnamə kapitalı)", "equity"),
    CoAAccountTemplate("302", "Unpaid Share Capital (Ödənilməmiş nizamnamə kapitalı)", "equity"),
    CoAAccountTemplate("311", "Share Premium (Emissiya gəliri)", "equity"),
    CoAAccountTemplate("331", "Revaluation Reserve (Yenidənqiymətləndirmə ehtiyatı)", "equity"),
    CoAAccountTemplate("335", "Statutory Reserve (Qanunvericilik üzrə ehtiyat)", "equity"),
    CoAAccountTemplate("341", "Retained Earnings (Bölüşdürülməmiş mənfəət)", "equity"),
    CoAAccountTemplate(
        "343", "Current Period Profit/Loss (Hesabat dövrünün xalis mənfəəti/zərəri)", "equity"
    ),
    CoAAccountTemplate("344", "Declared Dividends (Elan edilmiş dividendlər)", "equity"),
    # 4xx Long-Term Liabilities (Uzunmüddətli öhdəliklər)
    CoAAccountTemplate("401", "Long-Term Bank Loans (Uzunmüddətli bank kreditləri)", "liability"),
    CoAAccountTemplate(
        "406", "Long-Term Lease Liabilities (Uzunmüddətli icarə öhdəlikləri)", "liability"
    ),
    CoAAccountTemplate(
        "421", "Deferred Tax Liabilities (Təxirə salınmış vergi öhdəlikləri)", "liability"
    ),
    # 5xx Short-Term Liabilities (Current liabilities)
    CoAAccountTemplate("501", "Short-Term Bank Loans (Qısamüddətli bank kreditləri)", "liability"),
    CoAAccountTemplate("521", "Tax & VAT Payable (Vergi öhdəlikləri)", "liability"),
    CoAAccountTemplate(
        "522",
        "Social Insurance / DSMF / ITS / ISI Payable (Sosial sığorta öhdəlikləri)",
        "liability",
    ),
    CoAAccountTemplate("523", "Other Mandatory Payments (Digər məcburi ödənişlər)", "liability"),
    CoAAccountTemplate("531", "Accounts Payable (Malsatan və podratçılara borclar)", "liability"),
    CoAAccountTemplate("533", "Payroll Payable (Əməkhaqqı üzrə öhdəliklər)", "liability"),
    CoAAccountTemplate("534", "Dividends Payable (Dividendlər üzrə öhdəliklər)", "liability"),
    CoAAccountTemplate(
        "535", "Short-Term Lease Payable (Qısamüddətli icarə öhdəlikləri)", "liability"
    ),
    CoAAccountTemplate(
        "538", "Other Short-Term Payables (Digər qısamüddətli kreditor borcları)", "liability"
    ),
    CoAAccountTemplate("542", "Deferred Revenue (Gələcək dövrlərin gəlirləri)", "liability"),
    CoAAccountTemplate("543", "Customer Advances (Alınmış avanslar)", "liability"),
    # 6xx Revenue (Gəlirlər)
    CoAAccountTemplate("601", "Sales Revenue (Satış gəliri)", "revenue"),
    CoAAccountTemplate(
        "602", "Sales Returns & Discounts (Satılmış malların qaytarılması və endirimlər)", "revenue"
    ),
    CoAAccountTemplate(
        "611",
        "Other Operating Income & FX Gain (Sair əməliyyat və məzənnə fərqi gəlirləri)",
        "revenue",
    ),
    CoAAccountTemplate("631", "Finance Income (Maliyyə gəlirləri)", "revenue"),
    # 7xx Expenses (Xərclər)
    CoAAccountTemplate("701", "Cost of Sales / COGS (Satışın maya dəyəri)", "expense"),
    CoAAccountTemplate("711", "Commercial / Selling Expenses (Kommersiya xərcləri)", "expense"),
    CoAAccountTemplate("721", "Administrative Expenses (İnzibati xərclər)", "expense"),
    CoAAccountTemplate(
        "731",
        "Other Operating Expenses & FX Loss (Sair əməliyyat və məzənnə fərqi xərcləri)",
        "expense",
    ),
    CoAAccountTemplate("751", "Finance Costs / Interest (Maliyyə xərcləri)", "expense"),
    # 8xx-9xx Summary & Income Tax
    CoAAccountTemplate("801", "Income Summary (Ümumi mənfəət / zərər)", "equity"),
    CoAAccountTemplate(
        "901", "Corporate Profit Tax Expense (Mənfəət vergisi üzrə xərclər)", "expense"
    ),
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
