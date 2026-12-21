"""HR Core FastAPI routes (departments, positions, employees, timesheets, payroll runs)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.hr import service
from corebase.modules.hr.schemas import (
    DepartmentCreate,
    DepartmentOut,
    EmployeeCreate,
    EmployeeOut,
    EmployeeUpdate,
    PayrollLineOut,
    PayrollRunOut,
    PositionCreate,
    PositionOut,
    TimesheetOut,
    TimesheetUpsert,
)

hr_router = APIRouter(prefix="/api/v1/hr", tags=["hr"])


@hr_router.get("/departments", response_model=list[DepartmentOut])
async def departments_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[DepartmentOut]:
    rows = await service.list_departments(session, actor, company_id=company_id)
    return [DepartmentOut.model_validate(r) for r in rows]


@hr_router.post("/departments", response_model=DepartmentOut, status_code=status.HTTP_201_CREATED)
async def departments_create(
    body: DepartmentCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> DepartmentOut:
    return DepartmentOut.model_validate(await service.create_department(session, actor, body))


@hr_router.get("/positions", response_model=list[PositionOut])
async def positions_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[PositionOut]:
    rows = await service.list_positions(session, actor, company_id=company_id)
    return [PositionOut.model_validate(r) for r in rows]


@hr_router.post("/positions", response_model=PositionOut, status_code=status.HTTP_201_CREATED)
async def positions_create(
    body: PositionCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PositionOut:
    return PositionOut.model_validate(await service.create_position(session, actor, body))


@hr_router.get("/employees", response_model=PaginatedResponse[EmployeeOut])
async def employees_list(
    company_id: UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[EmployeeOut]:
    rows, total = await service.list_employees(
        session, actor, company_id=company_id, status=status_filter, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[EmployeeOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@hr_router.post("/employees", response_model=EmployeeOut, status_code=status.HTTP_201_CREATED)
async def employees_create(
    body: EmployeeCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> EmployeeOut:
    return EmployeeOut.model_validate(await service.create_employee(session, actor, body))


@hr_router.patch("/employees/{employee_id}", response_model=EmployeeOut)
async def employees_update(
    employee_id: UUID,
    body: EmployeeUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> EmployeeOut:
    return EmployeeOut.model_validate(
        await service.update_employee(session, actor, employee_id, body)
    )


@hr_router.get("/timesheets", response_model=list[TimesheetOut])
async def timesheets_list(
    company_id: UUID | None = None,
    year: int | None = None,
    month: int | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[TimesheetOut]:
    rows = await service.list_timesheets(
        session, actor, company_id=company_id, year=year, month=month
    )
    return [TimesheetOut.model_validate(r) for r in rows]


@hr_router.put("/timesheets", response_model=TimesheetOut)
async def timesheets_upsert(
    body: TimesheetUpsert,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> TimesheetOut:
    return TimesheetOut.model_validate(await service.upsert_timesheet(session, actor, body))


@hr_router.get("/payroll-runs", response_model=list[PayrollRunOut])
async def payroll_runs_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[PayrollRunOut]:
    pairs = await service.list_payroll_runs(session, actor, company_id=company_id)
    out: list[PayrollRunOut] = []
    for run, lines in pairs:
        item = PayrollRunOut.model_validate(run)
        item.lines = [PayrollLineOut.model_validate(ln) for ln in lines]
        out.append(item)
    return out
