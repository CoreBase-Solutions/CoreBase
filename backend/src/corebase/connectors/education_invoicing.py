"""Optional Education connectors: 1-click tuition/commission invoicing & Excel workbook export.

Keeps ``education`` and ``invoicing`` 100% independent — the billing router is
mounted only when BOTH modules are enabled, while the Excel export mounts whenever
``education`` is enabled.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from openpyxl import Workbook
from pydantic import Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.connectors.exports import (
    MAX_EXPORT_ROWS,
    _load_parties_if_permitted,
    _write_table,
    _xlsx_response,
)
from corebase.core.db import get_db, set_tenant_context
from corebase.core.errors import NotFoundError, ValidationError
from corebase.core.money import MONEY_SCALE, parse_exact_decimal
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictInput
from corebase.modules.education import service as edu_service
from corebase.modules.education.models import (
    Cohort,
    Course,
    Student,
    StudentDocument,
    StudentScore,
    StudyApplication,
    University,
    UniversityProgram,
)
from corebase.modules.invoicing import service as invoicing_service
from corebase.modules.invoicing.router import _invoice_out
from corebase.modules.invoicing.schemas import InvoiceCreate, InvoiceLineInput, InvoiceOut

education_invoicing_router = APIRouter(prefix="/api/v1/education", tags=["connectors"])
education_exports_router = APIRouter(prefix="/api/v1/exports", tags=["exports"])


class EnrollmentInvoiceRequest(StrictInput):
    installment_number: int | None = Field(default=None, ge=1, le=36)
    amount: str | None = None
    tax_rate: str = "0"

    @field_validator("amount")
    @classmethod
    def _v_amt(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Invoice amount must be positive.")
        return format(dec, "f")

    @field_validator("tax_rate")
    @classmethod
    def _v_tax(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0 or dec > 100:
            raise ValueError("Tax rate must be between 0 and 100.")
        return format(dec, "f")


class ApplicationInvoiceRequest(StrictInput):
    bill_type: Literal["service_fee", "commission"] = "service_fee"
    party_id: UUID | None = None
    tax_rate: str = "0"

    @field_validator("tax_rate")
    @classmethod
    def _v_tax(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0 or dec > 100:
            raise ValueError("Tax rate must be between 0 and 100.")
        return format(dec, "f")


@education_invoicing_router.post(
    "/enrollments/{enrollment_id}/create-invoice",
    response_model=InvoiceOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_invoice_from_enrollment(
    enrollment_id: UUID,
    body: EnrollmentInvoiceRequest | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    req = body or EnrollmentInvoiceRequest()
    enrollment = await edu_service.get_enrollment(session, actor, enrollment_id)
    await PolicyService.require(
        session, actor, "education.course.write", company_id=enrollment.company_id
    )
    await PolicyService.require(
        session, actor, "invoicing.invoice.write", company_id=enrollment.company_id
    )
    student, _, _ = await edu_service.get_student(session, actor, enrollment.student_id)
    cohort = await session.get(Cohort, enrollment.cohort_id)
    if cohort is None:
        raise NotFoundError("Cohort not found.")
    course = await session.get(Course, cohort.course_id)
    if course is None:
        raise NotFoundError("Course not found.")

    if req.amount is not None:
        unit_price = parse_exact_decimal(req.amount).quantize(MONEY_SCALE)
    elif req.installment_number is not None and course.installments_count > 1:
        count = course.installments_count
        if req.installment_number > count:
            raise ValidationError(
                f"Installment {req.installment_number} exceeds course plan ({count} installments)."
            )
        base_inst = (enrollment.agreed_fee / Decimal(count)).quantize(Decimal("0.01"))
        if req.installment_number == count:
            unit_price = (enrollment.agreed_fee - base_inst * Decimal(count - 1)).quantize(
                MONEY_SCALE
            )
        else:
            unit_price = base_inst.quantize(MONEY_SCALE)
    else:
        unit_price = enrollment.agreed_fee

    if unit_price <= 0:
        raise ValidationError("Enrollment tuition amount must be greater than zero to invoice.")

    inst_suffix = (
        f" (Installment {req.installment_number}/{course.installments_count})"
        if req.installment_number is not None
        else ""
    )
    idem_key = (
        f"edu-enr:{enrollment.id}:inst:{req.installment_number}"
        if req.installment_number is not None
        else f"edu-enr:{enrollment.id}"
    )
    payload = InvoiceCreate(
        company_id=enrollment.company_id,
        party_id=student.party_id,
        currency=enrollment.currency,
        due_date=datetime.now(UTC).date() + timedelta(days=7),
        source_ref=f"{student.reference}/{cohort.code}",
        notes=f"Tuition invoice for {course.name} — {cohort.name}{inst_suffix}",
        idempotency_key=idem_key,
        lines=[
            InvoiceLineInput(
                item_code=course.code,
                description=f"{course.name} ({cohort.code}){inst_suffix}",
                unit="course",
                quantity="1",
                unit_price=format(unit_price, "f"),
                tax_rate=req.tax_rate,
            )
        ],
    )
    inv, inv_lines, payments = await invoicing_service.create_invoice(session, actor, payload)
    await set_tenant_context(session, actor.tenant_id)
    await edu_service.mark_enrollment_invoiced(session, actor, enrollment.id, inv.id)
    return _invoice_out(inv, inv_lines, payments)


@education_invoicing_router.post(
    "/applications/{application_id}/create-invoice",
    response_model=InvoiceOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_invoice_from_application(
    application_id: UUID,
    body: ApplicationInvoiceRequest | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> InvoiceOut:
    req = body or ApplicationInvoiceRequest()
    app = await edu_service.get_application(session, actor, application_id)
    await PolicyService.require(session, actor, "education.abroad.write", company_id=app.company_id)
    await PolicyService.require(
        session, actor, "invoicing.invoice.write", company_id=app.company_id
    )
    student, _, _ = await edu_service.get_student(session, actor, app.student_id)
    program = await session.get(UniversityProgram, app.program_id)
    if program is None:
        raise NotFoundError("University program not found.")
    uni = await session.get(University, program.university_id)
    uni_name = uni.name if uni else "Partner University"

    is_commission = req.bill_type == "commission"
    amount = app.commission_amount if is_commission else app.service_fee
    if amount <= 0:
        label = "Commission amount" if is_commission else "Service fee"
        raise ValidationError(f"{label} must be greater than zero to create an invoice.")

    target_party_id = req.party_id or student.party_id
    desc = (
        f"University placement commission — {uni_name} / {program.name} ({student.reference})"
        if is_commission
        else f"Study abroad agency service fee — {uni_name} / {program.name}"
    )
    idem_key = f"edu-app-{'comm' if is_commission else 'svc'}:{app.id}"

    payload = InvoiceCreate(
        company_id=app.company_id,
        party_id=target_party_id,
        currency=app.currency,
        due_date=datetime.now(UTC).date() + timedelta(days=14),
        source_ref=f"{student.reference}/APP",
        notes=desc,
        idempotency_key=idem_key,
        lines=[
            InvoiceLineInput(
                item_code="EDU-COMM" if is_commission else "EDU-SVC",
                description=desc,
                unit="service",
                quantity="1",
                unit_price=format(amount, "f"),
                tax_rate=req.tax_rate,
            )
        ],
    )
    inv, inv_lines, payments = await invoicing_service.create_invoice(session, actor, payload)
    await set_tenant_context(session, actor.tenant_id)
    await edu_service.mark_application_invoiced(
        session, actor, app.id, inv.id, is_commission=is_commission
    )
    return _invoice_out(inv, inv_lines, payments)


@education_exports_router.get("/education.xlsx")
async def export_education_xlsx(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    student_rows: list[tuple[Student, list[StudentScore], list[StudentDocument]]] = []
    offset = 0
    while len(student_rows) < MAX_EXPORT_ROWS:
        batch, total = await edu_service.list_students(session, actor, limit=100, offset=offset)
        if not batch:
            break
        student_rows.extend(batch)
        offset += len(batch)
        if offset >= total:
            break
    student_rows = student_rows[:MAX_EXPORT_ROWS]

    enrollments = await edu_service.list_enrollments(session, actor, limit=MAX_EXPORT_ROWS)

    apps: list[StudyApplication] = []
    offset = 0
    while len(apps) < MAX_EXPORT_ROWS:
        app_batch, app_total = await edu_service.list_applications(
            session, actor, limit=100, offset=offset
        )
        if not app_batch:
            break
        apps.extend(app_batch)
        offset += len(app_batch)
        if offset >= app_total:
            break
    apps = apps[:MAX_EXPORT_ROWS]

    parties = await _load_parties_if_permitted(
        session, actor, {s.party_id for s, _, _ in student_rows}
    )
    courses = {c.id: c for c in (await session.scalars(select(Course))).all()}
    cohorts = {c.id: c for c in (await session.scalars(select(Cohort))).all()}
    universities = {u.id: u for u in (await session.scalars(select(University))).all()}
    programs = {p.id: p for p in (await session.scalars(select(UniversityProgram))).all()}
    students_by_id = {s.id: s for s, _, _ in student_rows}

    wb = Workbook()
    ws_students = wb.active
    assert ws_students is not None
    ws_students.title = "Students"
    _write_table(
        ws_students,
        [
            "Reference",
            "Student Name",
            "Stage",
            "School",
            "GPA",
            "Target Intake",
            "Preferred Subject",
            "Advisor",
            "Scores",
            "Verified Docs",
        ],
        [
            [
                s.reference,
                parties[s.party_id].name if s.party_id in parties else str(s.party_id),
                s.stage,
                s.current_school or "",
                s.gpa,
                s.target_intake or "",
                s.preferred_subject or "",
                s.advisor_name or "",
                len(scores),
                f"{sum(1 for d in docs if d.verified)}/{len(docs)}",
            ]
            for s, scores, docs in student_rows
        ],
        numeric_cols={5},
    )

    ws_enroll = wb.create_sheet("Enrollments")
    enroll_table: list[list[object]] = []
    for enr in enrollments:
        st = students_by_id.get(enr.student_id)
        party_name = (
            parties[st.party_id].name
            if st is not None and st.party_id in parties
            else str(enr.student_id)
        )
        coh = cohorts.get(enr.cohort_id)
        crs = courses.get(coh.course_id) if coh else None
        enroll_table.append(
            [
                st.reference if st else "",
                party_name,
                coh.name if coh else str(enr.cohort_id),
                crs.name if crs else "",
                enr.enrolled_date.isoformat(),
                enr.agreed_fee,
                enr.currency,
                enr.status,
                "Yes" if enr.invoice_id else "No",
            ]
        )
    _write_table(
        ws_enroll,
        [
            "Student Ref",
            "Student Name",
            "Cohort",
            "Course",
            "Enrolled Date",
            "Agreed Fee",
            "Currency",
            "Status",
            "Invoiced",
        ],
        enroll_table,
        numeric_cols={6},
    )

    ws_apps = wb.create_sheet("Applications")
    app_table: list[list[object]] = []
    for app in apps:
        st = students_by_id.get(app.student_id)
        party_name = (
            parties[st.party_id].name
            if st is not None and st.party_id in parties
            else str(app.student_id)
        )
        prog = programs.get(app.program_id)
        uni = universities.get(prog.university_id) if prog else None
        app_table.append(
            [
                st.reference if st else "",
                party_name,
                uni.name if uni else "",
                prog.name if prog else str(app.program_id),
                app.state,
                app.intake or "",
                app.fit_status,
                app.fit_percent,
                app.service_fee,
                app.commission_amount,
                app.currency,
                app.commission_status,
            ]
        )
    _write_table(
        ws_apps,
        [
            "Student Ref",
            "Student Name",
            "University",
            "Program",
            "State",
            "Intake",
            "Fit Status",
            "Fit (%)",
            "Service Fee",
            "Commission",
            "Currency",
            "Commission Status",
        ],
        app_table,
        numeric_cols={8, 9, 10},
    )
    return _xlsx_response(wb, "corebase-education.xlsx")
