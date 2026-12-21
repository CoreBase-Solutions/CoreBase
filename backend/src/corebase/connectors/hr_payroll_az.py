"""Azerbaijan 2026-2028 Payroll Run Engine, EMAS Payload, Unified Declaration & Payslip PDF."""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from openpyxl import Workbook
from pydantic import Field, field_serializer, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.db import get_db
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.hooks import emit_hook
from corebase.core.models import Company
from corebase.core.money import MONEY_SCALE, parse_exact_decimal, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.pdf import render_document_pdf
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictInput, StrictOutput
from corebase.localization.az.payroll import (
    az_working_days_in_month,
    build_emas_contract_payload,
    calculate_az_payroll,
    calculate_vacation_pay,
)
from corebase.modules.hr.models import (
    HrEmployee,
    HrPayrollLine,
    HrPayrollRun,
    HrPosition,
    HrTimesheet,
)
from corebase.modules.hr.schemas import EmployeeSector, PayrollLineOut, PayrollRunOut

hr_payroll_az_router = APIRouter(prefix="/api/v1/hr", tags=["hr"])
az_payroll_calc_router = APIRouter(prefix="/api/v1/localization/AZ", tags=["localization"])


class PayrollPreviewIn(StrictInput):
    gross_salary: str
    tax_year: int = Field(default=2026, ge=2026, le=2035)
    sector: EmployeeSector = "private_non_oil"
    is_primary_workplace: bool = True
    tax_exemption_azn: str = "0"
    other_deductions: str = "0"

    @field_validator("gross_salary", "tax_exemption_azn", "other_deductions")
    @classmethod
    def _v_num(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Amounts cannot be negative.")
        return format(dec, "f")


class PayrollPreviewOut(StrictOutput):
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

    @field_serializer(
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
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class PayrollRunCalculateIn(StrictInput):
    company_id: UUID
    year: int = Field(ge=2026, le=2035)
    month: int = Field(ge=1, le=12)
    pay_date: date


class ProductionCalendarOut(StrictOutput):
    year: int
    month: int
    working_days: int
    holidays: list[str]


@az_payroll_calc_router.post("/payroll-preview", response_model=PayrollPreviewOut)
async def az_payroll_preview(
    body: PayrollPreviewIn,
    _actor: Actor = Depends(get_current_actor),
) -> PayrollPreviewOut:
    """Instant effective-dated AZ 2026/2027/2028 payroll tax & net salary calculator."""
    res = calculate_az_payroll(
        gross_salary=parse_exact_decimal(body.gross_salary),
        tax_year=body.tax_year,
        sector=body.sector,
        is_primary_workplace=body.is_primary_workplace,
        tax_exemption_azn=parse_exact_decimal(body.tax_exemption_azn),
        other_deductions=parse_exact_decimal(body.other_deductions),
    )
    return PayrollPreviewOut(
        tax_year=res.tax_year,
        sector=res.sector,
        gross_total=res.gross_total,
        income_tax=res.income_tax,
        dsmf_employee=res.dsmf_employee,
        dsmf_employer=res.dsmf_employer,
        its_employee=res.its_employee,
        its_employer=res.its_employer,
        isi_employee=res.isi_employee,
        isi_employer=res.isi_employer,
        other_deductions=res.other_deductions,
        net_salary=res.net_salary,
        employer_total_cost=res.employer_total_cost,
        rule_snapshot=res.rule_snapshot,
    )


@az_payroll_calc_router.get("/production-calendar", response_model=ProductionCalendarOut)
async def az_production_calendar(
    year: int,
    month: int,
    _actor: Actor = Depends(get_current_actor),
) -> ProductionCalendarOut:
    wd, holidays = az_working_days_in_month(year, month)
    return ProductionCalendarOut(year=year, month=month, working_days=wd, holidays=holidays)


@hr_payroll_az_router.post(
    "/payroll-runs/calculate",
    response_model=PayrollRunOut,
    status_code=status.HTTP_201_CREATED,
)
async def calculate_payroll_run(
    body: PayrollRunCalculateIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PayrollRunOut:
    """Calculate (or recalculate draft) monthly payroll using effective-dated AZ 2026-2028 rules."""
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=body.company_id
    )
    company = await session.get(Company, body.company_id)
    if company is None:
        raise NotFoundError("Company not found.")

    existing = await session.scalar(
        select(HrPayrollRun)
        .where(
            HrPayrollRun.company_id == body.company_id,
            HrPayrollRun.year == body.year,
            HrPayrollRun.month == body.month,
        )
        .with_for_update()
    )
    if existing is not None and existing.status != "draft":
        raise ConflictError(
            f"Payroll run for {body.year}-{body.month:02d} is already '{existing.status}'."
        )

    employees = list(
        (
            await session.scalars(
                select(HrEmployee)
                .where(HrEmployee.company_id == body.company_id, HrEmployee.status == "active")
                .order_by(HrEmployee.full_name.asc())
            )
        ).all()
    )
    if not employees:
        raise ConflictError("No active employees found for payroll calculation.")

    ts_rows = list(
        (
            await session.scalars(
                select(HrTimesheet).where(
                    HrTimesheet.company_id == body.company_id,
                    HrTimesheet.year == body.year,
                    HrTimesheet.month == body.month,
                )
            )
        ).all()
    )
    ts_by_emp = {t.employee_id: t for t in ts_rows}
    norm_days_default, _ = az_working_days_in_month(body.year, body.month)

    if existing is None:
        run_num = await allocate_number(
            session, tenant_id=actor.tenant_id, company_id=body.company_id, doc_type="PAY"
        )
        run = HrPayrollRun(
            tenant_id=actor.tenant_id,
            company_id=body.company_id,
            run_number=run_num,
            year=body.year,
            month=body.month,
            pay_date=body.pay_date,
            currency="AZN",
            status="draft",
            created_by=actor.user_id,
        )
        session.add(run)
        await session.flush()
    else:
        run = existing
        run.pay_date = body.pay_date
        await session.execute(delete(HrPayrollLine).where(HrPayrollLine.run_id == run.id))

    totals = {
        "gross": Decimal("0"),
        "tax": Decimal("0"),
        "dsmf_emp": Decimal("0"),
        "dsmf_er": Decimal("0"),
        "its_emp": Decimal("0"),
        "its_er": Decimal("0"),
        "isi_emp": Decimal("0"),
        "isi_er": Decimal("0"),
        "net": Decimal("0"),
        "er_cost": Decimal("0"),
    }
    created_lines: list[HrPayrollLine] = []

    for emp in employees:
        ts = ts_by_emp.get(emp.id)
        norm = ts.work_days_norm if ts else norm_days_default
        worked = ts.worked_days if ts else norm
        vac_days = ts.vacation_days if ts else 0
        sick_er_days = ts.sick_days_employer if ts else 0
        bonus = ts.bonus_amount if ts else Decimal("0")
        other_ded = ts.deduction_amount if ts else Decimal("0")

        base_gross = quantize_currency(emp.gross_salary * emp.fte, "AZN")
        prorated = quantize_currency((base_gross * Decimal(worked) / Decimal(max(1, norm))), "AZN")
        vac_pay = calculate_vacation_pay(base_gross, vac_days)
        sick_pay = quantize_currency(
            (base_gross * Decimal(sick_er_days) / Decimal(max(1, norm))), "AZN"
        )
        gross_total = quantize_currency(prorated + bonus + vac_pay + sick_pay, "AZN")

        calc = calculate_az_payroll(
            gross_salary=gross_total,
            tax_year=body.year,
            sector=emp.sector,
            is_primary_workplace=(emp.work_place_type == "primary"),
            tax_exemption_azn=emp.tax_exemption_azn,
            other_deductions=other_ded,
        )
        line = HrPayrollLine(
            tenant_id=actor.tenant_id,
            run_id=run.id,
            employee_id=emp.id,
            employee_name=emp.full_name,
            fin_code=emp.fin_code,
            sector=emp.sector,
            base_gross=base_gross,
            prorated_gross=prorated,
            bonus_amount=bonus,
            vacation_pay=vac_pay,
            sick_pay_employer=sick_pay,
            gross_total=calc.gross_total,
            income_tax=calc.income_tax,
            dsmf_employee=calc.dsmf_employee,
            dsmf_employer=calc.dsmf_employer,
            its_employee=calc.its_employee,
            its_employer=calc.its_employer,
            isi_employee=calc.isi_employee,
            isi_employer=calc.isi_employer,
            other_deductions=calc.other_deductions,
            net_salary=calc.net_salary,
            employer_total_cost=calc.employer_total_cost,
            applied_tax_year=calc.tax_year,
            tax_rule_snapshot=calc.rule_snapshot,
        )
        session.add(line)
        created_lines.append(line)

        totals["gross"] += calc.gross_total
        totals["tax"] += calc.income_tax
        totals["dsmf_emp"] += calc.dsmf_employee
        totals["dsmf_er"] += calc.dsmf_employer
        totals["its_emp"] += calc.its_employee
        totals["its_er"] += calc.its_employer
        totals["isi_emp"] += calc.isi_employee
        totals["isi_er"] += calc.isi_employer
        totals["net"] += calc.net_salary
        totals["er_cost"] += calc.employer_total_cost

    run.total_gross = totals["gross"].quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    run.total_income_tax = totals["tax"].quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    run.total_dsmf_emp = totals["dsmf_emp"].quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    run.total_dsmf_er = totals["dsmf_er"].quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    run.total_its_emp = totals["its_emp"].quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    run.total_its_er = totals["its_er"].quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    run.total_isi_emp = totals["isi_emp"].quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    run.total_isi_er = totals["isi_er"].quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    run.total_net = totals["net"].quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
    run.total_employer_cost = totals["er_cost"].quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)

    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="hr.payroll.calculated",
        resource_type="hr_payroll_run",
        resource_id=run.id,
        payload={
            "run_number": run.run_number,
            "period": f"{run.year}-{run.month:02d}",
            "employees": len(created_lines),
            "total_net": format(run.total_net, "f"),
        },
    )
    await session.commit()
    out = PayrollRunOut.model_validate(run)
    out.lines = [PayrollLineOut.model_validate(x) for x in created_lines]
    return out


@hr_payroll_az_router.post("/payroll-runs/{run_id}/approve", response_model=PayrollRunOut)
async def approve_payroll_run(
    run_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PayrollRunOut:
    """Approve a draft payroll run and trigger Auto-GL payroll accrual (721 -> 533/521/522)."""
    run = await session.scalar(
        select(HrPayrollRun).where(HrPayrollRun.id == run_id).with_for_update()
    )
    if run is None:
        raise NotFoundError("Payroll run not found.")
    await PolicyService.require(session, actor, "accounting.entry.post", company_id=run.company_id)
    if run.status != "draft":
        raise ConflictError(f"Payroll run is already '{run.status}'.")

    run.status = "approved"
    run.approved_by = actor.user_id

    lines = list(
        (
            await session.scalars(
                select(HrPayrollLine)
                .where(HrPayrollLine.run_id == run.id)
                .order_by(HrPayrollLine.employee_name.asc())
            )
        ).all()
    )
    total_other_ded = sum((ln.other_deductions for ln in lines), Decimal("0"))
    social_total = (
        run.total_dsmf_emp
        + run.total_dsmf_er
        + run.total_its_emp
        + run.total_its_er
        + run.total_isi_emp
        + run.total_isi_er
    )

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="hr.payroll.approved",
        resource_type="hr_payroll_run",
        resource_id=run.id,
        payload={
            "run_number": run.run_number,
            "total_employer_cost": format(run.total_employer_cost, "f"),
        },
    )
    await session.flush()
    await emit_hook(
        "hr.payroll.approved",
        session,
        actor,
        {
            "company_id": run.company_id,
            "run_id": run.id,
            "run_number": run.run_number,
            "pay_date": run.pay_date,
            "currency": run.currency,
            "total_employer_cost": run.total_employer_cost,
            "total_net_plus_other": run.total_net + total_other_ded,
            "total_income_tax": run.total_income_tax,
            "total_social": social_total,
        },
    )
    await session.commit()
    out = PayrollRunOut.model_validate(run)
    out.lines = [PayrollLineOut.model_validate(x) for x in lines]
    return out


@hr_payroll_az_router.get("/payroll-runs/{run_id}/unified-declaration.xlsx")
async def export_unified_declaration_xlsx(
    run_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Export Azerbaijan Vahid Beyanname (Income Tax + DSMF + ITS + ISI) working workbook."""
    run = await session.get(HrPayrollRun, run_id)
    if run is None:
        raise NotFoundError("Payroll run not found.")
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=run.company_id)
    company = await session.get(Company, run.company_id)
    lines = list(
        (
            await session.scalars(
                select(HrPayrollLine)
                .where(HrPayrollLine.run_id == run.id)
                .order_by(HrPayrollLine.employee_name.asc())
            )
        ).all()
    )

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Vahid_Beyanname"
    ws.append(["Azerbaijan Unified Payroll Declaration (Vahid Beyanname)"])
    ws.append(
        [
            "Company",
            company.name if company else "",
            "VOEN",
            (company.tax_id or "") if company else "",
            "Period",
            f"{run.year}-{run.month:02d}",
        ]
    )
    ws.append([])
    ws.append(
        [
            "Employee",
            "FIN",
            "Sector",
            "Gross (AZN)",
            "Income Tax",
            "DSMF Emp",
            "DSMF Er",
            "ITS Emp",
            "ITS Er",
            "ISI Emp",
            "ISI Er",
            "Net Salary",
            "Employer Total Cost",
        ]
    )
    for ln in lines:
        ws.append(
            [
                ln.employee_name,
                ln.fin_code or "",
                ln.sector,
                float(ln.gross_total),
                float(ln.income_tax),
                float(ln.dsmf_employee),
                float(ln.dsmf_employer),
                float(ln.its_employee),
                float(ln.its_employer),
                float(ln.isi_employee),
                float(ln.isi_employer),
                float(ln.net_salary),
                float(ln.employer_total_cost),
            ]
        )
    buf = io.BytesIO()
    wb.save(buf)
    fname = f"vahid-beyanname-{run.year}-{run.month:02d}.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@hr_payroll_az_router.get("/payroll-runs/{run_id}/bank-registry.csv")
async def export_bank_salary_registry_csv(
    run_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Export bulk salary payment registry CSV for Kapital / PASHA / ABB Bank-Client."""
    run = await session.get(HrPayrollRun, run_id)
    if run is None:
        raise NotFoundError("Payroll run not found.")
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=run.company_id)
    lines = list(
        (
            await session.scalars(
                select(HrPayrollLine)
                .where(HrPayrollLine.run_id == run.id)
                .order_by(HrPayrollLine.employee_name.asc())
            )
        ).all()
    )
    emp_ids = [ln.employee_id for ln in lines]
    emps = {
        e.id: e
        for e in (await session.scalars(select(HrEmployee).where(HrEmployee.id.in_(emp_ids)))).all()
    }

    sio = io.StringIO()
    writer = csv.writer(sio, delimiter=";")
    writer.writerow(["FullName", "FIN", "IBAN", "Amount", "Currency", "Purpose"])
    for ln in lines:
        emp = emps.get(ln.employee_id)
        writer.writerow(
            [
                ln.employee_name,
                ln.fin_code or "",
                (emp.bank_iban or "") if emp else "",
                f"{ln.net_salary:.2f}",
                run.currency,
                f"Salary {run.year}-{run.month:02d} ({run.run_number})",
            ]
        )
    fname = f"salary-registry-{run.year}-{run.month:02d}.csv"
    return Response(
        content=sio.getvalue().encode(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@hr_payroll_az_router.get("/payroll-lines/{line_id}/payslip.pdf")
async def export_employee_payslip_pdf(
    line_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Render official individual employee Payslip (Hesablasma Vereqesi) PDF."""
    ln = await session.get(HrPayrollLine, line_id)
    if ln is None:
        raise NotFoundError("Payroll line not found.")
    run = await session.get(HrPayrollRun, ln.run_id)
    if run is None:
        raise NotFoundError("Payroll run not found.")
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=run.company_id)
    company = await session.get(Company, run.company_id)

    co_name = company.name if company else ""
    pdf = render_document_pdf(
        title="PAYSLIP / HESABLASMA VEREQESI",
        subtitle=f"{co_name} | Period {run.year}-{run.month:02d} ({run.run_number})",
        meta_pairs=[
            ("Employee", ln.employee_name),
            ("FIN Code", ln.fin_code or "-"),
            ("Tax Year / Sector", f"{ln.applied_tax_year} / {ln.sector}"),
            ("Pay Date", run.pay_date.isoformat()),
            ("Gross Earnings", f"{ln.gross_total:.2f} {run.currency}"),
            ("Income Tax (Gelir Vergisi)", f"-{ln.income_tax:.2f} {run.currency}"),
            ("DSMF (Employee)", f"-{ln.dsmf_employee:.2f} {run.currency}"),
            ("ITS (Employee)", f"-{ln.its_employee:.2f} {run.currency}"),
            ("ISI (Employee)", f"-{ln.isi_employee:.2f} {run.currency}"),
            ("Other Deductions", f"-{ln.other_deductions:.2f} {run.currency}"),
            ("NET PAYABLE", f"{ln.net_salary:.2f} {run.currency}"),
        ],
        footer="Generated by CoreBase ERP AZ Payroll Engine",
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="payslip-{run.year}-{run.month:02d}.pdf"'
        },
    )


@hr_payroll_az_router.get("/employees/{employee_id}/emas-payload")
async def get_employee_emas_payload(
    employee_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return EMAS (e-Sosial) ready employment contract notification JSON."""
    emp = await session.get(HrEmployee, employee_id)
    if emp is None:
        raise NotFoundError("Employee not found.")
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=emp.company_id)
    company = await session.get(Company, emp.company_id)
    pos = await session.get(HrPosition, emp.position_id) if emp.position_id else None
    return build_emas_contract_payload(
        company_voen=(company.tax_id or "") if company else "",
        company_name=(company.name or "") if company else "",
        employee_code=emp.employee_code,
        full_name=emp.full_name,
        fin_code=emp.fin_code,
        ssn_number=emp.ssn_number,
        position_title=pos.title if pos else "Staff",
        sector=emp.sector,
        contract_type=emp.contract_type,
        work_place_type=emp.work_place_type,
        fte=emp.fte,
        gross_salary=emp.gross_salary,
        hire_date=emp.hire_date,
    )


@hr_payroll_az_router.get("/employees/{employee_id}/order.pdf")
async def get_employee_order_pdf(
    employee_id: UUID,
    order_kind: str = "hire",
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Render official Azerbaijan HR Employment Order (Hire / Transfer / Termination) PDF."""
    emp = await session.get(HrEmployee, employee_id)
    if emp is None:
        raise NotFoundError("Employee not found.")
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=emp.company_id)
    company = await session.get(Company, emp.company_id)
    pos = await session.get(HrPosition, emp.position_id) if emp.position_id else None
    title_map = {
        "hire": "EMPLOYMENT ORDER (ISE QEBUL EMRI)",
        "transfer": "TRANSFER ORDER (BASQA ISE KECIRME EMRI)",
        "termination": "TERMINATION ORDER (EMEK MUQAVILESINE XITAM EMRI)",
    }
    co_name = company.name if company else ""
    co_voen = (company.tax_id or "-") if company else "-"
    pdf = render_document_pdf(
        title=title_map.get(order_kind, "HR ORDER (KADR EMRI)"),
        subtitle=f"{co_name} (VOEN: {co_voen})",
        meta_pairs=[
            ("Employee Code", emp.employee_code),
            ("Full Name", emp.full_name),
            ("FIN / ID Card", f"{emp.fin_code or '-'} / {emp.id_card_number or '-'}"),
            ("Position / FTE", f"{pos.title if pos else '-'} ({emp.fte} FTE)"),
            ("Contract / Workplace", f"{emp.contract_type} / {emp.work_place_type}"),
            ("Monthly Gross Salary", f"{emp.gross_salary:.2f} {emp.currency}"),
            ("Hire Date", emp.hire_date.isoformat()),
            ("Termination Date", emp.termination_date.isoformat() if emp.termination_date else "-"),
        ],
        footer="Director Signature & Company Stamp — CoreBase ERP",
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="order-{order_kind}-{emp.employee_code}.pdf"'
        },
    )
