"""Azerbaijan 2026 Tax Code rules: VOEN, 200k VAT monitor, Profit/Micro, WHT, Per-Diem."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from corebase.core.money import MONEY_SCALE, quantize_currency

AZ_VAT_THRESHOLD_AZN = Decimal("200000.00")
AZ_POS_CASHLESS_FACTOR = Decimal("0.5")  # 2026 Tax Code retail/catering POS factor
AZ_CASH_LIMIT_VAT_PAYER = Decimal("30000.00")
AZ_CASH_LIMIT_STANDARD = Decimal("15000.00")

# Legal tax-exempt business trip daily norms (Cabinet of Ministers of Azerbaijan)
AZ_PER_DIEM_BAKU_AZN = Decimal("125.00")
AZ_PER_DIEM_REGIONS_AZN = Decimal("95.00")

WHT_RATES: dict[str, Decimal] = {
    "dividend": Decimal("5.00"),
    "interest": Decimal("10.00"),
    "rent": Decimal("10.00"),
    "royalty": Decimal("10.00"),
    "non_resident_service": Decimal("10.00"),
    "international_freight": Decimal("6.00"),
    "insurance": Decimal("4.00"),
    "low_tax_jurisdiction": Decimal("14.00"),
}


def validate_az_voen(voen: str) -> tuple[bool, str | None, str]:
    """Validate 10-digit Azerbaijan VOEN (ending '1' = legal entity, '2' = individual)."""
    cleaned = voen.strip()
    if len(cleaned) != 10 or not cleaned.isdigit():
        return False, None, "VOEN must be exactly 10 digits."
    if cleaned.endswith("1"):
        return True, "legal", "Valid legal entity VOEN."
    if cleaned.endswith("2"):
        return True, "individual", "Valid individual entrepreneur VOEN."
    return False, None, "VOEN must end with '1' (legal entity) or '2' (individual)."


@dataclass(frozen=True, slots=True)
class VatThresholdStatus:
    rolling_12m_standard_azn: Decimal
    rolling_12m_pos_cashless_azn: Decimal
    effective_turnover_azn: Decimal
    threshold_azn: Decimal
    percent_used: Decimal
    alert_level: str  # safe | warning_80 | critical_90 | exceeded_100


def evaluate_vat_threshold(
    *,
    standard_turnover_azn: Decimal,
    pos_cashless_turnover_azn: Decimal = Decimal("0"),
) -> VatThresholdStatus:
    """2026 AZ 200,000 AZN VAT registration threshold monitor (0.5x POS cashless factor)."""
    std = quantize_currency(max(Decimal("0"), standard_turnover_azn), "AZN")
    pos = quantize_currency(max(Decimal("0"), pos_cashless_turnover_azn), "AZN")
    effective = quantize_currency(std + (pos * AZ_POS_CASHLESS_FACTOR), "AZN")
    pct = (
        (effective * Decimal("100") / AZ_VAT_THRESHOLD_AZN).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if AZ_VAT_THRESHOLD_AZN > 0
        else Decimal("0.00")
    )
    if effective >= AZ_VAT_THRESHOLD_AZN:
        level = "exceeded_100"
    elif pct >= Decimal("90.00"):
        level = "critical_90"
    elif pct >= Decimal("80.00"):
        level = "warning_80"
    else:
        level = "safe"
    return VatThresholdStatus(
        rolling_12m_standard_azn=std,
        rolling_12m_pos_cashless_azn=pos,
        effective_turnover_azn=effective,
        threshold_azn=AZ_VAT_THRESHOLD_AZN.quantize(MONEY_SCALE),
        percent_used=pct,
        alert_level=level,
    )


@dataclass(frozen=True, slots=True)
class ProfitTaxResult:
    accounting_profit: Decimal
    non_deductible_expenses: Decimal
    taxable_profit: Decimal
    statutory_rate_percent: Decimal
    micro_relief_applied: bool
    relief_reason: str
    effective_rate_percent: Decimal
    tax_payable: Decimal


def calculate_profit_tax_2026(
    *,
    gross_revenue: Decimal,
    deductible_expenses: Decimal,
    non_deductible_expenses: Decimal = Decimal("0"),
    is_micro_enterprise: bool = False,
    avg_employees: int = 0,
    has_social_insurance_debt: bool = False,
) -> ProfitTaxResult:
    """AZ Profit Tax (20%) with 2026 Micro 75% relief check (>=3 employees & zero DSMF debt)."""
    acct_profit = quantize_currency(
        gross_revenue - deductible_expenses - non_deductible_expenses, "AZN"
    )
    taxable = max(
        Decimal("0").quantize(MONEY_SCALE),
        quantize_currency(gross_revenue - deductible_expenses, "AZN"),
    )
    statutory = Decimal("20.000000")
    if is_micro_enterprise:
        if avg_employees >= 3 and not has_social_insurance_debt:
            eff_rate = Decimal("5.000000")
            applied = True
            reason = "75% micro-enterprise relief applied (avg_employees >= 3, no DSMF debt)."
        else:
            eff_rate = statutory
            applied = False
            reason = (
                "75% micro-enterprise relief DENIED: requires avg_employees >= 3 "
                "and zero social insurance debt (Tax Code Art. 106.1.20)."
            )
    else:
        eff_rate = statutory
        applied = False
        reason = "Standard corporate profit tax (20%)."

    tax = quantize_currency(taxable * eff_rate / Decimal("100"), "AZN")
    return ProfitTaxResult(
        accounting_profit=acct_profit,
        non_deductible_expenses=quantize_currency(non_deductible_expenses, "AZN"),
        taxable_profit=taxable,
        statutory_rate_percent=statutory,
        micro_relief_applied=applied,
        relief_reason=reason,
        effective_rate_percent=eff_rate,
        tax_payable=tax,
    )


def calculate_wht(
    *,
    gross_amount: Decimal,
    payment_kind: str,
    currency: str = "AZN",
) -> tuple[Decimal, Decimal, Decimal]:
    """Calculate AZ Withholding Tax (OMV): returns (rate_percent, wht_amount, net_payable)."""
    rate = WHT_RATES.get(payment_kind)
    if rate is None:
        raise ValueError(f"Unsupported WHT payment kind '{payment_kind}'.")
    wht = quantize_currency(gross_amount * rate / Decimal("100"), currency)
    net = quantize_currency(gross_amount - wht, currency)
    return rate.quantize(MONEY_SCALE), wht, net
