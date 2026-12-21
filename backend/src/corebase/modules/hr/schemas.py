"""Strict Pydantic schemas for HR Core & Payroll."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

EmployeeSector = Literal["private_non_oil", "state_oil"]
ContractType = Literal["indefinite", "fixed_term"]
WorkPlaceType = Literal["primary", "secondary"]
EmployeeStatus = Literal["active", "on_leave", "terminated"]


class DepartmentCreate(StrictInput):
    company_id: UUID
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)


class DepartmentOut(StrictOutput):
    id: UUID
    company_id: UUID
    code: str
    name: str
    is_active: bool
    created_at: datetime


class PositionCreate(StrictInput):
    company_id: UUID
    department_id: UUID | None = None
    code: str = Field(min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=200)
    fte_units: str = "1.00"
    base_salary: str = "0"
    currency: str = Field(default="AZN", min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("fte_units", "base_salary")
    @classmethod
    def _v_dec(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Value cannot be negative.")
        return format(dec, "f")


class PositionOut(StrictOutput):
    id: UUID
    company_id: UUID
    department_id: UUID | None
    code: str
    title: str
    fte_units: Decimal
    base_salary: Decimal
    currency: str
    is_active: bool
    created_at: datetime

    @field_serializer("fte_units", "base_salary")
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class EmployeeCreate(StrictInput):
    company_id: UUID
    department_id: UUID | None = None
    position_id: UUID | None = None
    employee_code: str = Field(min_length=1, max_length=32)
    full_name: str = Field(min_length=1, max_length=200)
    fin_code: str | None = Field(default=None, max_length=16)
    id_card_number: str | None = Field(default=None, max_length=64)
    ssn_number: str | None = Field(default=None, max_length=64)
    bank_iban: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=64)
    address: str | None = Field(default=None, max_length=300)
    sector: EmployeeSector = "private_non_oil"
    tax_exemption_azn: str = "0"
    fte: str = "1.00"
    gross_salary: str = "0"
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    contract_type: ContractType = "indefinite"
    work_place_type: WorkPlaceType = "primary"
    hire_date: date

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("tax_exemption_azn", "fte", "gross_salary")
    @classmethod
    def _v_dec(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Value cannot be negative.")
        return format(dec, "f")


class EmployeeUpdate(StrictInput):
    version: int = Field(ge=1)
    department_id: UUID | None = None
    position_id: UUID | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    fin_code: str | None = Field(default=None, max_length=16)
    bank_iban: str | None = Field(default=None, max_length=64)
    sector: EmployeeSector | None = None
    tax_exemption_azn: str | None = None
    fte: str | None = None
    gross_salary: str | None = None
    status: EmployeeStatus | None = None
    termination_date: date | None = None


class EmployeeOut(StrictOutput):
    id: UUID
    company_id: UUID
    department_id: UUID | None
    position_id: UUID | None
    employee_code: str
    full_name: str
    fin_code: str | None
    id_card_number: str | None
    ssn_number: str | None
    bank_iban: str | None
    email: str | None
    phone: str | None
    address: str | None
    sector: str
    tax_exemption_azn: Decimal
    fte: Decimal
    gross_salary: Decimal
    currency: str
    contract_type: str
    work_place_type: str
    hire_date: date
    termination_date: date | None
    status: str
    version: int
    created_at: datetime

    @field_serializer("tax_exemption_azn", "fte", "gross_salary")
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class TimesheetUpsert(StrictInput):
    company_id: UUID
    employee_id: UUID
    year: int = Field(ge=2020, le=2100)
    month: int = Field(ge=1, le=12)
    work_days_norm: int = Field(default=22, ge=1, le=31)
    worked_days: int = Field(default=22, ge=0, le=31)
    overtime_hours: str = "0"
    vacation_days: int = Field(default=0, ge=0, le=31)
    sick_days_employer: int = Field(default=0, ge=0, le=14)
    sick_days_dsmf: int = Field(default=0, ge=0, le=31)
    unpaid_leave_days: int = Field(default=0, ge=0, le=31)
    bonus_amount: str = "0"
    deduction_amount: str = "0"
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("overtime_hours", "bonus_amount", "deduction_amount")
    @classmethod
    def _v_non_neg(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Value cannot be negative.")
        return format(dec, "f")


class TimesheetOut(StrictOutput):
    id: UUID
    company_id: UUID
    employee_id: UUID
    year: int
    month: int
    work_days_norm: int
    worked_days: int
    overtime_hours: Decimal
    vacation_days: int
    sick_days_employer: int
    sick_days_dsmf: int
    unpaid_leave_days: int
    bonus_amount: Decimal
    deduction_amount: Decimal
    notes: str | None
    created_at: datetime

    @field_serializer("overtime_hours", "bonus_amount", "deduction_amount")
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class PayrollLineOut(StrictOutput):
    id: UUID
    run_id: UUID
    employee_id: UUID
    employee_name: str
    fin_code: str | None
    sector: str
    base_gross: Decimal
    prorated_gross: Decimal
    bonus_amount: Decimal
    vacation_pay: Decimal
    sick_pay_employer: Decimal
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
    applied_tax_year: int
    tax_rule_snapshot: dict[str, Any] = Field(default_factory=dict)

    @field_serializer(
        "base_gross",
        "prorated_gross",
        "bonus_amount",
        "vacation_pay",
        "sick_pay_employer",
        "gross_total",
        "income_tax",
        "dsmf_employee",
        "dsmf_employer",
        "its_employee",
        "its_employer",
        "isi_employee",
        "isi_employer",
        "other_deductions",
        "net_salary",
        "employer_total_cost",
    )
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class PayrollRunOut(StrictOutput):
    id: UUID
    company_id: UUID
    run_number: str
    year: int
    month: int
    pay_date: date
    currency: str
    status: str
    total_gross: Decimal
    total_income_tax: Decimal
    total_dsmf_emp: Decimal
    total_dsmf_er: Decimal
    total_its_emp: Decimal
    total_its_er: Decimal
    total_isi_emp: Decimal
    total_isi_er: Decimal
    total_net: Decimal
    total_employer_cost: Decimal
    created_by: UUID
    approved_by: UUID | None
    created_at: datetime
    lines: list[PayrollLineOut] = Field(default_factory=list)

    @field_serializer(
        "total_gross",
        "total_income_tax",
        "total_dsmf_emp",
        "total_dsmf_er",
        "total_its_emp",
        "total_its_er",
        "total_isi_emp",
        "total_isi_er",
        "total_net",
        "total_employer_cost",
    )
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")
