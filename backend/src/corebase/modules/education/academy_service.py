"""Education Academy service: courses, cohorts, enrollments & class attendance."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError, ValidationError
from corebase.core.models import Company
from corebase.core.money import MONEY_SCALE, parse_exact_decimal
from corebase.core.policy import Actor, PolicyService
from corebase.core.query import clamp_pagination, escape_like
from corebase.modules.education.models import Attendance, Cohort, Course, Enrollment, Student
from corebase.modules.education.schemas import (
    AttendanceBatchRequest,
    CohortCreate,
    CourseCreate,
    EnrollmentCreate,
)


def _quantize_req(val: str) -> Decimal:
    return parse_exact_decimal(val).quantize(MONEY_SCALE)


async def list_courses(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    category: str | None = None,
    search: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[Course]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "education.course.read", company_id=company_id
    )
    limit, offset = clamp_pagination(limit, offset, max_limit=200)
    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        filters.append(Course.company_id.in_(allowed_companies))
    if category:
        filters.append(Course.category == category)
    if search and search.strip():
        pat = f"%{escape_like(search.strip())}%"
        filters.append(Course.name.ilike(pat, escape="\\") | Course.code.ilike(pat, escape="\\"))
    return list(
        (
            await session.scalars(
                select(Course)
                .where(*filters)
                .order_by(Course.code.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )


async def create_course(session: AsyncSession, actor: Actor, data: CourseCreate) -> Course:
    await PolicyService.require(
        session, actor, "education.course.write", company_id=data.company_id
    )
    company = await session.get(Company, data.company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    dup = await session.scalar(
        select(Course).where(Course.company_id == data.company_id, Course.code == data.code)
    )
    if dup is not None:
        raise ConflictError(f"Course code '{data.code}' already exists.")

    course = Course(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        code=data.code,
        name=data.name,
        category=data.category,
        duration_weeks=data.duration_weeks,
        tuition_fee=_quantize_req(data.tuition_fee),
        currency=data.currency,
        installments_count=data.installments_count,
        description=data.description,
    )
    session.add(course)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.course.created",
        resource_type="course",
        resource_id=course.id,
        payload={"code": course.code, "name": course.name, "category": course.category},
    )
    await session.commit()
    return course


async def list_cohorts(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    course_id: UUID | None = None,
    status: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[tuple[Cohort, int]]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "education.course.read", company_id=company_id
    )
    limit, offset = clamp_pagination(limit, offset, max_limit=200)
    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        filters.append(Cohort.company_id.in_(allowed_companies))
    if course_id is not None:
        filters.append(Cohort.course_id == course_id)
    if status:
        filters.append(Cohort.status == status)

    cohorts = list(
        (
            await session.scalars(
                select(Cohort)
                .where(*filters)
                .order_by(Cohort.start_date.desc().nulls_last(), Cohort.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    if not cohorts:
        return []

    cohort_ids = [c.id for c in cohorts]
    counts_rows = (
        await session.execute(
            select(Enrollment.cohort_id, func.count(Enrollment.id))
            .where(
                Enrollment.cohort_id.in_(cohort_ids),
                Enrollment.status.in_(("active", "completed")),
            )
            .group_by(Enrollment.cohort_id)
        )
    ).all()
    counts_map = {cid: int(cnt) for cid, cnt in counts_rows}
    return [(c, counts_map.get(c.id, 0)) for c in cohorts]


async def create_cohort(
    session: AsyncSession, actor: Actor, data: CohortCreate
) -> tuple[Cohort, int]:
    await PolicyService.require(
        session, actor, "education.course.write", company_id=data.company_id
    )
    course = await session.get(Course, data.course_id)
    if course is None:
        raise NotFoundError("Course not found.")
    if course.company_id != data.company_id:
        raise ValidationError("Course belongs to a different company.")
    dup = await session.scalar(
        select(Cohort).where(Cohort.company_id == data.company_id, Cohort.code == data.code)
    )
    if dup is not None:
        raise ConflictError(f"Cohort code '{data.code}' already exists.")

    cohort = Cohort(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        course_id=course.id,
        code=data.code,
        name=data.name,
        instructor_name=data.instructor_name,
        room=data.room,
        schedule_text=data.schedule_text,
        start_date=data.start_date,
        end_date=data.end_date,
        capacity=data.capacity,
    )
    session.add(cohort)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.cohort.created",
        resource_type="cohort",
        resource_id=cohort.id,
        payload={"code": cohort.code, "course_id": str(course.id)},
    )
    await session.commit()
    return cohort, 0


async def list_enrollments(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    cohort_id: UUID | None = None,
    student_id: UUID | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[Enrollment]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "education.course.read", company_id=company_id
    )
    limit, offset = clamp_pagination(limit, offset, max_limit=10_000)
    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        filters.append(Enrollment.company_id.in_(allowed_companies))
    if cohort_id is not None:
        filters.append(Enrollment.cohort_id == cohort_id)
    if student_id is not None:
        filters.append(Enrollment.student_id == student_id)
    return list(
        (
            await session.scalars(
                select(Enrollment)
                .where(*filters)
                .order_by(Enrollment.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )


async def get_enrollment(session: AsyncSession, actor: Actor, enrollment_id: UUID) -> Enrollment:
    enrollment = await session.get(Enrollment, enrollment_id)
    if enrollment is None:
        await PolicyService.require(session, actor, "education.course.read")
        raise NotFoundError("Enrollment not found.")
    await PolicyService.require(
        session, actor, "education.course.read", company_id=enrollment.company_id
    )
    return enrollment


async def create_enrollment(
    session: AsyncSession, actor: Actor, data: EnrollmentCreate
) -> Enrollment:
    company_id = await session.scalar(select(Cohort.company_id).where(Cohort.id == data.cohort_id))
    if company_id is None:
        await PolicyService.require(session, actor, "education.course.write")
        raise NotFoundError("Cohort not found.")
    await PolicyService.require(session, actor, "education.course.write", company_id=company_id)

    cohort = await session.scalar(
        select(Cohort).where(Cohort.id == data.cohort_id).with_for_update()
    )
    if cohort is None:
        raise NotFoundError("Cohort not found.")
    student = await session.get(Student, data.student_id)
    if student is None:
        raise NotFoundError("Student not found.")
    if student.company_id != cohort.company_id:
        raise ValidationError("Student belongs to a different company than this cohort.")
    course = await session.get(Course, cohort.course_id)
    if course is None:
        raise NotFoundError("Course not found.")

    dup = await session.scalar(
        select(Enrollment).where(
            Enrollment.cohort_id == cohort.id, Enrollment.student_id == student.id
        )
    )
    if dup is not None:
        raise ConflictError("Student is already enrolled in this cohort.")

    active_count = int(
        (
            await session.scalar(
                select(func.count(Enrollment.id)).where(
                    Enrollment.cohort_id == cohort.id,
                    Enrollment.status.in_(("active", "completed")),
                )
            )
        )
        or 0
    )
    if active_count >= cohort.capacity:
        raise ConflictError("Cohort has reached maximum capacity.")

    fee = _quantize_req(data.agreed_fee) if data.agreed_fee is not None else course.tuition_fee
    enrollment = Enrollment(
        tenant_id=actor.tenant_id,
        company_id=cohort.company_id,
        cohort_id=cohort.id,
        student_id=student.id,
        enrolled_date=data.enrolled_date or datetime.now(UTC).date(),
        agreed_fee=fee,
        currency=course.currency,
        notes=data.notes,
    )
    session.add(enrollment)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.enrollment.created",
        resource_type="student",
        resource_id=student.id,
        payload={
            "enrollment_id": str(enrollment.id),
            "cohort_id": str(cohort.id),
            "agreed_fee": format(fee, "f"),
        },
    )
    await session.commit()
    return enrollment


async def mark_enrollment_invoiced(
    session: AsyncSession, actor: Actor, enrollment_id: UUID, invoice_id: UUID
) -> Enrollment:
    company_id = await session.scalar(
        select(Enrollment.company_id).where(Enrollment.id == enrollment_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "education.course.write")
        raise NotFoundError("Enrollment not found.")
    await PolicyService.require(session, actor, "education.course.write", company_id=company_id)

    enrollment = await session.scalar(
        select(Enrollment).where(Enrollment.id == enrollment_id).with_for_update()
    )
    if enrollment is None:
        raise NotFoundError("Enrollment not found.")
    enrollment.invoice_id = invoice_id
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.enrollment.invoiced",
        resource_type="student",
        resource_id=enrollment.student_id,
        payload={"enrollment_id": str(enrollment.id), "invoice_id": str(invoice_id)},
    )
    await session.commit()
    return enrollment


async def list_attendance(
    session: AsyncSession,
    actor: Actor,
    *,
    cohort_id: UUID,
    session_date: date | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[Attendance]:
    cohort = await session.get(Cohort, cohort_id)
    if cohort is None:
        await PolicyService.require(session, actor, "education.course.read")
        raise NotFoundError("Cohort not found.")
    await PolicyService.require(
        session, actor, "education.course.read", company_id=cohort.company_id
    )
    limit, offset = clamp_pagination(limit, offset, max_limit=500)
    filters: list[ColumnElement[bool]] = [Attendance.cohort_id == cohort_id]
    if session_date is not None:
        filters.append(Attendance.session_date == session_date)
    return list(
        (
            await session.scalars(
                select(Attendance)
                .where(*filters)
                .order_by(Attendance.session_date.desc(), Attendance.created_at.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )


async def record_attendance_batch(
    session: AsyncSession,
    actor: Actor,
    cohort_id: UUID,
    data: AttendanceBatchRequest,
) -> list[Attendance]:
    cohort = await session.get(Cohort, cohort_id)
    if cohort is None:
        await PolicyService.require(session, actor, "education.course.write")
        raise NotFoundError("Cohort not found.")
    await PolicyService.require(
        session, actor, "education.course.write", company_id=cohort.company_id
    )

    enrolled_ids = set(
        (
            await session.scalars(
                select(Enrollment.student_id).where(Enrollment.cohort_id == cohort.id)
            )
        ).all()
    )
    for entry in data.entries:
        if entry.student_id not in enrolled_ids:
            raise NotFoundError("One or more students are not enrolled in this cohort.")

    for entry in data.entries:
        stmt = (
            pg_insert(Attendance)
            .values(
                tenant_id=actor.tenant_id,
                cohort_id=cohort.id,
                student_id=entry.student_id,
                session_date=data.session_date,
                status=entry.status,
                note=entry.note,
            )
            .on_conflict_do_update(
                constraint="uq_edu_attendance_day",
                set_={"status": entry.status, "note": entry.note},
            )
        )
        await session.execute(stmt)

    saved = list(
        (
            await session.scalars(
                select(Attendance)
                .where(
                    Attendance.cohort_id == cohort.id,
                    Attendance.session_date == data.session_date,
                )
                .order_by(Attendance.created_at.asc())
            )
        ).all()
    )

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.attendance.recorded",
        resource_type="cohort",
        resource_id=cohort.id,
        payload={
            "session_date": data.session_date.isoformat(),
            "count": len(data.entries),
        },
    )
    await session.commit()
    return saved
