"""FastAPI router for the Education module (Academy + Study Abroad)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.education import service
from corebase.modules.education.models import (
    Cohort,
    Student,
    StudentDocument,
    StudentScore,
)
from corebase.modules.education.schemas import (
    ApplicationCreate,
    ApplicationOut,
    ApplicationUpdate,
    AttendanceBatchRequest,
    AttendanceOut,
    CohortCreate,
    CohortOut,
    CourseCreate,
    CourseOut,
    EnrollmentCreate,
    EnrollmentOut,
    ProgramCreate,
    ProgramOut,
    StudentCreate,
    StudentDocumentAttach,
    StudentDocumentCreate,
    StudentDocumentOut,
    StudentDocumentVerify,
    StudentOut,
    StudentScoreCreate,
    StudentScoreOut,
    StudentUpdate,
    UniversityCreate,
    UniversityOut,
)

education_router = APIRouter(prefix="/api/v1/education", tags=["education"])


def _student_out(s: Student, scores: list[StudentScore], docs: list[StudentDocument]) -> StudentOut:
    return StudentOut(
        id=s.id,
        company_id=s.company_id,
        party_id=s.party_id,
        reference=s.reference,
        stage=s.stage,
        date_of_birth=s.date_of_birth,
        nationality=s.nationality,
        current_school=s.current_school,
        qualification=s.qualification,
        graduation_year=s.graduation_year,
        gpa=s.gpa,
        gpa_scale=s.gpa_scale,
        target_intake=s.target_intake,
        preferred_subject=s.preferred_subject,
        advisor_name=s.advisor_name,
        notes=s.notes,
        version=s.version,
        created_at=s.created_at,
        scores=[StudentScoreOut.model_validate(sc) for sc in scores],
        documents=[StudentDocumentOut.model_validate(d) for d in docs],
    )


def _cohort_out(c: Cohort, enrolled_count: int) -> CohortOut:
    return CohortOut(
        id=c.id,
        company_id=c.company_id,
        course_id=c.course_id,
        code=c.code,
        name=c.name,
        instructor_name=c.instructor_name,
        room=c.room,
        schedule_text=c.schedule_text,
        start_date=c.start_date,
        end_date=c.end_date,
        capacity=c.capacity,
        status=c.status,
        enrolled_count=enrolled_count,
        created_at=c.created_at,
    )


# ---------------------------------------------------------------------------
# Students
# ---------------------------------------------------------------------------


@education_router.get("/students", response_model=PaginatedResponse[StudentOut])
async def list_students(
    company_id: UUID | None = None,
    stage: str | None = None,
    search: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[StudentOut]:
    rows, total = await service.list_students(
        session,
        actor,
        company_id=company_id,
        stage=stage,
        search=search,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[_student_out(s, sc, d) for s, sc, d in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@education_router.get("/students/{student_id}", response_model=StudentOut)
async def get_student(
    student_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StudentOut:
    s, sc, d = await service.get_student(session, actor, student_id)
    return _student_out(s, sc, d)


@education_router.post("/students", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
async def create_student(
    body: StudentCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StudentOut:
    s, sc, d = await service.create_student(session, actor, body)
    return _student_out(s, sc, d)


@education_router.patch("/students/{student_id}", response_model=StudentOut)
async def update_student(
    student_id: UUID,
    body: StudentUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StudentOut:
    s, sc, d = await service.update_student(session, actor, student_id, body)
    return _student_out(s, sc, d)


@education_router.post(
    "/students/{student_id}/scores",
    response_model=StudentScoreOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_student_score(
    student_id: UUID,
    body: StudentScoreCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StudentScoreOut:
    sc = await service.add_student_score(session, actor, student_id, body)
    return StudentScoreOut.model_validate(sc)


@education_router.delete(
    "/students/{student_id}/scores/{score_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_student_score(
    student_id: UUID,
    score_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    await service.delete_student_score(session, actor, student_id, score_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@education_router.post(
    "/students/{student_id}/documents",
    response_model=StudentDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_student_document(
    student_id: UUID,
    body: StudentDocumentCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StudentDocumentOut:
    doc = await service.add_student_document(session, actor, student_id, body)
    return StudentDocumentOut.model_validate(doc)


@education_router.patch(
    "/students/{student_id}/documents/{doc_id}/verify",
    response_model=StudentDocumentOut,
)
async def verify_student_document(
    student_id: UUID,
    doc_id: UUID,
    body: StudentDocumentVerify,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StudentDocumentOut:
    doc = await service.verify_student_document(session, actor, student_id, doc_id, body)
    return StudentDocumentOut.model_validate(doc)


@education_router.patch(
    "/students/{student_id}/documents/{doc_id}/attach",
    response_model=StudentDocumentOut,
)
async def attach_file_to_student_document(
    student_id: UUID,
    doc_id: UUID,
    body: StudentDocumentAttach,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> StudentDocumentOut:
    doc = await service.attach_file_to_student_document(session, actor, student_id, doc_id, body)
    return StudentDocumentOut.model_validate(doc)


@education_router.delete(
    "/students/{student_id}/documents/{doc_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_student_document(
    student_id: UUID,
    doc_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    await service.delete_student_document(session, actor, student_id, doc_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@education_router.post(
    "/students/{student_id}/documents/populate-checklist",
    response_model=list[StudentDocumentOut],
    status_code=status.HTTP_201_CREATED,
)
async def populate_standard_student_documents(
    student_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[StudentDocumentOut]:
    rows = await service.populate_standard_student_documents(session, actor, student_id)
    return [StudentDocumentOut.model_validate(r) for r in rows]


# ---------------------------------------------------------------------------
# Universities, Programs & Study Abroad Applications
# ---------------------------------------------------------------------------


@education_router.get("/universities", response_model=list[UniversityOut])
async def list_universities(
    country: str | None = None,
    search: str | None = None,
    limit: int = Query(default=200, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[UniversityOut]:
    rows = await service.list_universities(
        session, actor, country=country, search=search, limit=limit, offset=offset
    )
    return [UniversityOut.model_validate(r) for r in rows]


@education_router.post(
    "/universities", response_model=UniversityOut, status_code=status.HTTP_201_CREATED
)
async def create_university(
    body: UniversityCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> UniversityOut:
    uni = await service.create_university(session, actor, body)
    return UniversityOut.model_validate(uni)


@education_router.post(
    "/universities/seed-samples",
    response_model=list[UniversityOut],
    status_code=status.HTTP_201_CREATED,
)
async def seed_sample_universities(
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[UniversityOut]:
    rows = await service.seed_sample_universities(session, actor)
    return [UniversityOut.model_validate(r) for r in rows]


@education_router.get("/programs", response_model=list[ProgramOut])
async def list_programs(
    university_id: UUID | None = None,
    degree_level: str | None = None,
    limit: int = Query(default=200, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[ProgramOut]:
    rows = await service.list_programs(
        session,
        actor,
        university_id=university_id,
        degree_level=degree_level,
        limit=limit,
        offset=offset,
    )
    return [ProgramOut.model_validate(r) for r in rows]


@education_router.post("/programs", response_model=ProgramOut, status_code=status.HTTP_201_CREATED)
async def create_program(
    body: ProgramCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ProgramOut:
    prog = await service.create_program(session, actor, body)
    return ProgramOut.model_validate(prog)


@education_router.get("/applications", response_model=PaginatedResponse[ApplicationOut])
async def list_applications(
    company_id: UUID | None = None,
    state: str | None = None,
    student_id: UUID | None = None,
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ApplicationOut]:
    rows, total = await service.list_applications(
        session,
        actor,
        company_id=company_id,
        state=state,
        student_id=student_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[ApplicationOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@education_router.get("/applications/{application_id}", response_model=ApplicationOut)
async def get_application(
    application_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ApplicationOut:
    app = await service.get_application(session, actor, application_id)
    return ApplicationOut.model_validate(app)


@education_router.post(
    "/applications", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED
)
async def create_application(
    body: ApplicationCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ApplicationOut:
    app = await service.create_application(session, actor, body)
    return ApplicationOut.model_validate(app)


@education_router.patch("/applications/{application_id}", response_model=ApplicationOut)
async def update_application(
    application_id: UUID,
    body: ApplicationUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ApplicationOut:
    app = await service.update_application(session, actor, application_id, body)
    return ApplicationOut.model_validate(app)


@education_router.post(
    "/applications/{application_id}/calculate-fit", response_model=ApplicationOut
)
async def calculate_application_fit(
    application_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ApplicationOut:
    app = await service.calculate_application_fit(session, actor, application_id)
    return ApplicationOut.model_validate(app)


# ---------------------------------------------------------------------------
# Courses, Cohorts, Enrollments & Attendance (Academy)
# ---------------------------------------------------------------------------


@education_router.get("/courses", response_model=list[CourseOut])
async def list_courses(
    company_id: UUID | None = None,
    category: str | None = None,
    search: str | None = None,
    limit: int = Query(default=200, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[CourseOut]:
    rows = await service.list_courses(
        session,
        actor,
        company_id=company_id,
        category=category,
        search=search,
        limit=limit,
        offset=offset,
    )
    return [CourseOut.model_validate(r) for r in rows]


@education_router.post("/courses", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
async def create_course(
    body: CourseCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CourseOut:
    course = await service.create_course(session, actor, body)
    return CourseOut.model_validate(course)


@education_router.get("/cohorts", response_model=list[CohortOut])
async def list_cohorts(
    company_id: UUID | None = None,
    course_id: UUID | None = None,
    status: str | None = None,
    limit: int = Query(default=200, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[CohortOut]:
    rows = await service.list_cohorts(
        session,
        actor,
        company_id=company_id,
        course_id=course_id,
        status=status,
        limit=limit,
        offset=offset,
    )
    return [_cohort_out(c, cnt) for c, cnt in rows]


@education_router.post("/cohorts", response_model=CohortOut, status_code=status.HTTP_201_CREATED)
async def create_cohort(
    body: CohortCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CohortOut:
    c, cnt = await service.create_cohort(session, actor, body)
    return _cohort_out(c, cnt)


@education_router.get("/enrollments", response_model=list[EnrollmentOut])
async def list_enrollments(
    company_id: UUID | None = None,
    cohort_id: UUID | None = None,
    student_id: UUID | None = None,
    limit: int = Query(default=200, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[EnrollmentOut]:
    rows = await service.list_enrollments(
        session,
        actor,
        company_id=company_id,
        cohort_id=cohort_id,
        student_id=student_id,
        limit=limit,
        offset=offset,
    )
    return [EnrollmentOut.model_validate(r) for r in rows]


@education_router.post(
    "/enrollments", response_model=EnrollmentOut, status_code=status.HTTP_201_CREATED
)
async def create_enrollment(
    body: EnrollmentCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> EnrollmentOut:
    enrollment = await service.create_enrollment(session, actor, body)
    return EnrollmentOut.model_validate(enrollment)


@education_router.get("/cohorts/{cohort_id}/attendance", response_model=list[AttendanceOut])
async def list_attendance(
    cohort_id: UUID,
    session_date: date | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[AttendanceOut]:
    rows = await service.list_attendance(
        session,
        actor,
        cohort_id=cohort_id,
        session_date=session_date,
        limit=limit,
        offset=offset,
    )
    return [AttendanceOut.model_validate(r) for r in rows]


@education_router.post(
    "/cohorts/{cohort_id}/attendance",
    response_model=list[AttendanceOut],
    status_code=status.HTTP_201_CREATED,
)
async def record_attendance_batch(
    cohort_id: UUID,
    body: AttendanceBatchRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[AttendanceOut]:
    rows = await service.record_attendance_batch(session, actor, cohort_id, body)
    return [AttendanceOut.model_validate(r) for r in rows]
