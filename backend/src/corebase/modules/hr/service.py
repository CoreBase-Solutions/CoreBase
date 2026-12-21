"""HR Core services: departments, positions, employees, timesheets & payroll run queries."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company
from corebase.core.money import parse_exact_decimal, quantize_currency
from corebase.core.policy import Actor, PolicyService
from corebase.modules.hr.models import (
    HrDepartment,
    HrEmployee,
    HrPayrollLine,
    HrPayrollRun,
    HrPosition,
    HrTimesheet,
)
from corebase.modules.hr.schemas import (
    DepartmentCreate,
    EmployeeCreate,
    EmployeeUpdate,
    PositionCreate,
    TimesheetUpsert,
)

MAX_PAGE_LIMIT = 100


async def list_departments(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[HrDepartment]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(HrDepartment.company_id.in_(allowed))
    return list(
        (
            await session.scalars(
                select(HrDepartment).where(*filters).order_by(HrDepartment.code.asc())
            )
        ).all()
    )


async def create_department(
    session: AsyncSession, actor: Actor, data: DepartmentCreate
) -> HrDepartment:
    await PolicyService.require(
        session, actor, "accounting.setup.write", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    dept = HrDepartment(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        code=data.code.upper(),
        name=data.name,
    )
    session.add(dept)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Department code '{dept.code}' already exists.") from exc
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="hr.department.created",
        resource_type="hr_department",
        resource_id=dept.id,
        payload={"code": dept.code, "name": dept.name},
    )
    await session.commit()
    return dept


async def list_positions(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[HrPosition]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(HrPosition.company_id.in_(allowed))
    return list(
        (
            await session.scalars(
                select(HrPosition).where(*filters).order_by(HrPosition.code.asc())
            )
        ).all()
    )


async def create_position(session: AsyncSession, actor: Actor, data: PositionCreate) -> HrPosition:
    await PolicyService.require(
        session, actor, "accounting.setup.write", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")
    pos = HrPosition(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        department_id=data.department_id,
        code=data.code.upper(),
        title=data.title,
        fte_units=parse_exact_decimal(data.fte_units).quantize(Decimal("0.01")),
        base_salary=quantize_currency(parse_exact_decimal(data.base_salary), data.currency),
        currency=data.currency,
    )
    session.add(pos)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Position code '{pos.code}' already exists.") from exc
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="hr.position.created",
        resource_type="hr_position",
        resource_id=pos.id,
        payload={"code": pos.code, "title": pos.title, "fte_units": str(pos.fte_units)},
    )
    await session.commit()
    return pos


async def list_employees(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[HrEmployee], int]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(HrEmployee.company_id.in_(allowed))
    if status:
        filters.append(HrEmployee.status == status)
    total = int((await session.scalar(select(func.count(HrEmployee.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(HrEmployee)
                .where(*filters)
                .order_by(HrEmployee.full_name.asc(), HrEmployee.id.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def create_employee(session: AsyncSession, actor: Actor, data: EmployeeCreate) -> HrEmployee:
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")

    emp = HrEmployee(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        department_id=data.department_id,
        position_id=data.position_id,
        employee_code=data.employee_code.upper(),
        full_name=data.full_name,
        fin_code=data.fin_code.upper() if data.fin_code else None,
        id_card_number=data.id_card_number,
        ssn_number=data.ssn_number,
        bank_iban=data.bank_iban.replace(" ", "").upper() if data.bank_iban else None,
        email=data.email,
        phone=data.phone,
        address=data.address,
        sector=data.sector,
        tax_exemption_azn=quantize_currency(parse_exact_decimal(data.tax_exemption_azn), "AZN"),
        fte=parse_exact_decimal(data.fte).quantize(Decimal("0.01")),
        gross_salary=quantize_currency(parse_exact_decimal(data.gross_salary), data.currency),
        currency=data.currency,
        contract_type=data.contract_type,
        work_place_type=data.work_place_type,
        hire_date=data.hire_date,
    )
    session.add(emp)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Employee code '{emp.employee_code}' already exists.") from exc
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="hr.employee.created",
        resource_type="hr_employee",
        resource_id=emp.id,
        payload={"code": emp.employee_code, "full_name": emp.full_name},
    )
    await session.commit()
    return emp


async def update_employee(
    session: AsyncSession, actor: Actor, employee_id: UUID, data: EmployeeUpdate
) -> HrEmployee:
    emp = await session.scalar(
        select(HrEmployee).where(HrEmployee.id == employee_id).with_for_update()
    )
    if emp is None:
        raise NotFoundError("Employee not found.")
    await PolicyService.require(session, actor, "accounting.entry.draft", company_id=emp.company_id)
    if emp.version != data.version:
        raise ConflictError("Employee was modified concurrently; reload and retry.")

    for field in (
        "department_id",
        "position_id",
        "full_name",
        "fin_code",
        "bank_iban",
        "sector",
        "status",
        "termination_date",
    ):
        if field in data.model_fields_set:
            val = getattr(data, field)
            if field in ("full_name", "sector", "status") and val is None:
                continue
            setattr(emp, field, val)
    if "gross_salary" in data.model_fields_set and data.gross_salary is not None:
        emp.gross_salary = quantize_currency(parse_exact_decimal(data.gross_salary), emp.currency)
    if "tax_exemption_azn" in data.model_fields_set and data.tax_exemption_azn is not None:
        emp.tax_exemption_azn = quantize_currency(
            parse_exact_decimal(data.tax_exemption_azn), "AZN"
        )
    if "fte" in data.model_fields_set and data.fte is not None:
        emp.fte = parse_exact_decimal(data.fte).quantize(Decimal("0.01"))
    emp.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="hr.employee.updated",
        resource_type="hr_employee",
        resource_id=emp.id,
        payload={"version": emp.version, "status": emp.status},
    )
    await session.commit()
    return emp


async def list_timesheets(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    year: int | None = None,
    month: int | None = None,
) -> list[HrTimesheet]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(HrTimesheet.company_id.in_(allowed))
    if year is not None:
        filters.append(HrTimesheet.year == year)
    if month is not None:
        filters.append(HrTimesheet.month == month)
    return list(
        (
            await session.scalars(
                select(HrTimesheet)
                .where(*filters)
                .order_by(HrTimesheet.year.desc(), HrTimesheet.month.desc())
            )
        ).all()
    )


async def upsert_timesheet(
    session: AsyncSession, actor: Actor, data: TimesheetUpsert
) -> HrTimesheet:
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=data.company_id
    )
    emp = await session.get(HrEmployee, data.employee_id)
    if emp is None or emp.company_id != data.company_id:
        raise NotFoundError("Employee not found in company.")

    existing = await session.scalar(
        select(HrTimesheet)
        .where(
            HrTimesheet.employee_id == data.employee_id,
            HrTimesheet.year == data.year,
            HrTimesheet.month == data.month,
        )
        .with_for_update()
    )
    if existing is None:
        ts = HrTimesheet(
            tenant_id=actor.tenant_id,
            company_id=data.company_id,
            employee_id=data.employee_id,
            year=data.year,
            month=data.month,
        )
        session.add(ts)
    else:
        ts = existing

    ts.work_days_norm = data.work_days_norm
    ts.worked_days = data.worked_days
    ts.overtime_hours = parse_exact_decimal(data.overtime_hours).quantize(Decimal("0.01"))
    ts.vacation_days = data.vacation_days
    ts.sick_days_employer = data.sick_days_employer
    ts.sick_days_dsmf = data.sick_days_dsmf
    ts.unpaid_leave_days = data.unpaid_leave_days
    ts.bonus_amount = quantize_currency(parse_exact_decimal(data.bonus_amount), emp.currency)
    ts.deduction_amount = quantize_currency(
        parse_exact_decimal(data.deduction_amount), emp.currency
    )
    ts.notes = data.notes

    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="hr.timesheet.upserted",
        resource_type="hr_timesheet",
        resource_id=ts.id,
        payload={"employee_id": str(ts.employee_id), "year": ts.year, "month": ts.month},
    )
    await session.commit()
    return ts


async def list_payroll_runs(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[tuple[HrPayrollRun, list[HrPayrollLine]]]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(HrPayrollRun.company_id.in_(allowed))
    runs = list(
        (
            await session.scalars(
                select(HrPayrollRun)
                .where(*filters)
                .order_by(HrPayrollRun.year.desc(), HrPayrollRun.month.desc())
            )
        ).all()
    )
    if not runs:
        return []
    rids = [r.id for r in runs]
    all_lines = (
        await session.scalars(
            select(HrPayrollLine)
            .where(HrPayrollLine.run_id.in_(rids))
            .order_by(HrPayrollLine.employee_name.asc())
        )
    ).all()
    by_run: dict[UUID, list[HrPayrollLine]] = {rid: [] for rid in rids}
    for ln in all_lines:
        by_run[ln.run_id].append(ln)
    return [(r, by_run[r.id]) for r in runs]
