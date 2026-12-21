"""Azerbaijan 2026-2028 Effective-Dated Payroll Engine, Production Calendar & EMAS helpers."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from corebase.core.money import MONEY_SCALE, quantize_currency

ZERO = Decimal("0").quantize(MONEY_SCALE)
HUNDRED = Decimal("100")

# Official fixed public holidays in Azerbaijan (month, day)
AZ_FIXED_HOLIDAYS: set[tuple[int, int]] = {
    (1, 1),
    (1, 2),  # New Year
    (1, 20),  # Martyrs' Day
    (3, 8),  # International Women's Day
    (3, 20),
    (3, 21),
    (3, 22),
    (3, 23),
    (3, 24),  # Novruz
    (5, 9),  # Victory Day over Fascism
    (5, 28),  # Independence Day
    (6, 15),  # National Salvation Day
    (6, 26),  # Armed Forces Day
    (11, 8),  # Victory Day
    (11, 9),  # State Flag Day
    (12, 31),  # World Azerbaijanis Solidarity Day
}


def _q(val: Decimal) -> Decimal:
    return quantize_currency(val, "AZN").quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)


def az_working_days_in_month(year: int, month: int) -> tuple[int, list[str]]:
    """Return (working_days_count, holiday_iso_dates) for Azerbaijan 5-day workweek."""
    _, days_in_month = calendar.monthrange(year, month)
    work_days = 0
    holidays: list[str] = []
    for d in range(1, days_in_month + 1):
        dt = date(year, month, d)
        if (month, d) in AZ_FIXED_HOLIDAYS:
            holidays.append(dt.isoformat())
            continue
        if dt.weekday() < 5:  # Mon-Fri
            work_days += 1
    return max(1, work_days), holidays


def private_non_oil_base_rate(tax_year: int) -> Decimal:
    """Effective-dated AZ private non-oil income tax base bracket (<= 2,500 AZN)."""
    if tax_year >= 2028:
        return Decimal("7")
    if tax_year == 2027:
        return Decimal("5")
    return Decimal("3")


@dataclass(frozen=True, slots=True)
class AzPayrollCalculation:
    tax_year: int
    sector: str
    gross_total: Decimal
    income_tax: Decimal
    dsmf_employee: Decimal
    dsmf_employer: Decimal
    its_employee: Decimal
    its_employer: Decimal
    isi_employee: Decimal
    isi_employer: Decimal
    other_deductions: Decimal
    net_salary: Decimal
    employer_total_cost: Decimal
    rule_snapshot: dict[str, Any]


def calculate_az_payroll(
    *,
    gross_salary: Decimal,
    tax_year: int = 2026,
    sector: str = "private_non_oil",
    is_primary_workplace: bool = True,
    tax_exemption_azn: Decimal = Decimal("0"),
    other_deductions: Decimal = Decimal("0"),
) -> AzPayrollCalculation:
    """Calculate exact AZ payroll taxes & net pay for 2026 (3%), 2027 (5%), 2028+ (7%)."""
    gross = _q(max(Decimal("0"), gross_salary))
    exempt = _q(max(Decimal("0"), tax_exemption_azn))
    ded = _q(max(Decimal("0"), other_deductions))
    std_200 = Decimal("200") if is_primary_workplace else Decimal("0")

    if gross == Decimal("0"):
        return AzPayrollCalculation(
            tax_year=tax_year,
            sector=sector,
            gross_total=ZERO,
            income_tax=ZERO,
            dsmf_employee=ZERO,
            dsmf_employer=ZERO,
            its_employee=ZERO,
            its_employer=ZERO,
            isi_employee=ZERO,
            isi_employer=ZERO,
            other_deductions=ded,
            net_salary=ZERO,
            employer_total_cost=ZERO,
            rule_snapshot={"tax_year": tax_year, "sector": sector},
        )

    # 1. Income Tax (Gelir Vergisi)
    if sector == "state_oil":
        if gross <= Decimal("2500"):
            taxable = max(Decimal("0"), gross - std_200 - exempt)
            income_tax = _q(taxable * Decimal("14") / HUNDRED)
            tax_bracket = "state_oil_14pct"
        else:
            taxable_excess = max(Decimal("0"), gross - Decimal("2500") - exempt)
            income_tax = _q(Decimal("350") + taxable_excess * Decimal("25") / HUNDRED)
            tax_bracket = "state_oil_25pct"
    else:
        base_rate = private_non_oil_base_rate(tax_year)
        base_cap_tax = Decimal("2500") * base_rate / HUNDRED  # 75 (2026), 125 (2027), 175 (2028)
        mid_cap_tax = base_cap_tax + Decimal("550")  # 625 (2026), 675 (2027), 725 (2028)
        if gross <= Decimal("2500"):
            taxable = max(Decimal("0"), gross - std_200 - exempt)
            income_tax = _q(taxable * base_rate / HUNDRED)
            tax_bracket = f"private_non_oil_{tax_year}_{int(base_rate)}pct"
        elif gross <= Decimal("8000"):
            taxable_excess = max(Decimal("0"), gross - Decimal("2500") - exempt)
            income_tax = _q(base_cap_tax + taxable_excess * Decimal("10") / HUNDRED)
            tax_bracket = f"private_non_oil_{tax_year}_10pct"
        else:
            taxable_excess = max(Decimal("0"), gross - Decimal("8000") - exempt)
            income_tax = _q(mid_cap_tax + taxable_excess * Decimal("14") / HUNDRED)
            tax_bracket = f"private_non_oil_{tax_year}_14pct"

    # 2. DSMF (Social Protection Fund)
    if sector == "state_oil":
        dsmf_emp = _q(gross * Decimal("3") / HUNDRED)
        dsmf_er = _q(gross * Decimal("22") / HUNDRED)
    else:
        if gross <= Decimal("200"):
            dsmf_emp = _q(gross * Decimal("3") / HUNDRED)
            dsmf_er = _q(gross * Decimal("22") / HUNDRED)
        elif gross <= Decimal("8000"):
            dsmf_emp = _q(Decimal("6") + (gross - Decimal("200")) * Decimal("10") / HUNDRED)
            dsmf_er = _q(Decimal("44") + (gross - Decimal("200")) * Decimal("15") / HUNDRED)
        else:
            # Above 8,000 AZN -> 21% total marginal (10% employee + 11% employer)
            dsmf_emp = _q(Decimal("786") + (gross - Decimal("8000")) * Decimal("10") / HUNDRED)
            dsmf_er = _q(Decimal("1214") + (gross - Decimal("8000")) * Decimal("11") / HUNDRED)

    # 3. ITS (Mandatory Health Insurance)
    if gross <= Decimal("8000"):
        its_emp = _q(gross * Decimal("2") / HUNDRED)
        its_er = _q(gross * Decimal("2") / HUNDRED)
    else:
        its_emp = _q(Decimal("160") + (gross - Decimal("8000")) * Decimal("0.5") / HUNDRED)
        its_er = _q(Decimal("160") + (gross - Decimal("8000")) * Decimal("0.5") / HUNDRED)

    # 4. ISI (Unemployment Insurance: 0.5% + 0.5%)
    isi_emp = _q(gross * Decimal("0.5") / HUNDRED)
    isi_er = _q(gross * Decimal("0.5") / HUNDRED)

    total_emp_taxes = income_tax + dsmf_emp + its_emp + isi_emp + ded
    net_salary = _q(max(Decimal("0"), gross - total_emp_taxes))
    employer_total_cost = _q(gross + dsmf_er + its_er + isi_er)

    return AzPayrollCalculation(
        tax_year=tax_year,
        sector=sector,
        gross_total=gross,
        income_tax=income_tax,
        dsmf_employee=dsmf_emp,
        dsmf_employer=dsmf_er,
        its_employee=its_emp,
        its_employer=its_er,
        isi_employee=isi_emp,
        isi_employer=isi_er,
        other_deductions=ded,
        net_salary=net_salary,
        employer_total_cost=employer_total_cost,
        rule_snapshot={
            "tax_year": tax_year,
            "sector": sector,
            "income_tax_bracket": tax_bracket,
            "primary_workplace": is_primary_workplace,
            "tax_exemption_azn": format(exempt, "f"),
        },
    )


def calculate_vacation_pay(avg_12m_salary: Decimal, vacation_days: int) -> Decimal:
    """AZ Labor Code Art. 140 vacation pay: average monthly salary / 30.4 * calendar days."""
    if vacation_days <= 0 or avg_12m_salary <= 0:
        return ZERO
    return _q((avg_12m_salary / Decimal("30.4")) * Decimal(vacation_days))


def build_emas_contract_payload(
    *,
    company_voen: str,
    company_name: str,
    employee_code: str,
    full_name: str,
    fin_code: str | None,
    ssn_number: str | None,
    position_title: str,
    sector: str,
    contract_type: str,
    work_place_type: str,
    fte: Decimal,
    gross_salary: Decimal,
    hire_date: date,
) -> dict[str, Any]:
    """Generate field-by-field EMAS (e-Sosial) employment contract notification payload."""
    return {
        "schema_version": "EMAS-AZ-2026.1",
        "employer": {
            "voen": company_voen,
            "name": company_name,
            "dsmf_sector_code": "6.1.1" if sector == "private_non_oil" else "6.1.2",
        },
        "employee": {
            "employee_code": employee_code,
            "full_name": full_name,
            "fin_code": fin_code or "",
            "ssn_number": ssn_number or "",
        },
        "contract": {
            "position_title": position_title,
            "contract_type": "MUDDETSIZ" if contract_type == "indefinite" else "MUDDETLI",
            "work_place_type": "ESAS" if work_place_type == "primary" else "ELAVE",
            "fte_unit": format(fte, "f"),
            "monthly_gross_azn": format(gross_salary, "f"),
            "hire_date": hire_date.isoformat(),
        },
    }
