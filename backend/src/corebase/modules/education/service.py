"""Education domain services: Academy (courses/cohorts/attendance) & Study Abroad."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company, Party
from corebase.core.money import MONEY_SCALE, parse_exact_decimal
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.modules.education.models import (
    Attendance,
    Cohort,
    Course,
    Enrollment,
    Student,
    StudentDocument,
    StudentScore,
    StudyApplication,
    University,
    UniversityProgram,
)
from corebase.modules.education.schemas import (
    ApplicationCreate,
    ApplicationUpdate,
    AttendanceBatchRequest,
    CohortCreate,
    CourseCreate,
    EnrollmentCreate,
    ProgramCreate,
    StudentCreate,
    StudentDocumentAttach,
    StudentDocumentCreate,
    StudentDocumentVerify,
    StudentScoreCreate,
    StudentUpdate,
    UniversityCreate,
)

MAX_PAGE_LIMIT = 100
_TWO_DP = Decimal("0.01")


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _quantize_opt(val: str | None) -> Decimal | None:
    if val is None:
        return None
    return parse_exact_decimal(val).quantize(MONEY_SCALE)


def _quantize_req(val: str) -> Decimal:
    return parse_exact_decimal(val).quantize(MONEY_SCALE)


# ---------------------------------------------------------------------------
# Students, Exam Scores, and Document Checklist
# ---------------------------------------------------------------------------


async def _load_student_children(
    session: AsyncSession, student_ids: list[UUID]
) -> tuple[dict[UUID, list[StudentScore]], dict[UUID, list[StudentDocument]]]:
    if not student_ids:
        return {}, {}
    scores = list(
        (
            await session.scalars(
                select(StudentScore)
                .where(StudentScore.student_id.in_(student_ids))
                .order_by(
                    StudentScore.exam_date.desc().nulls_last(), StudentScore.created_at.desc()
                )
            )
        ).all()
    )
    docs = list(
        (
            await session.scalars(
                select(StudentDocument)
                .where(StudentDocument.student_id.in_(student_ids))
                .order_by(StudentDocument.created_at.desc())
            )
        ).all()
    )
    scores_map: dict[UUID, list[StudentScore]] = {sid: [] for sid in student_ids}
    for s in scores:
        scores_map.setdefault(s.student_id, []).append(s)
    docs_map: dict[UUID, list[StudentDocument]] = {sid: [] for sid in student_ids}
    for d in docs:
        docs_map.setdefault(d.student_id, []).append(d)
    return scores_map, docs_map


async def list_students(
    session: AsyncSession,
    actor: Actor,
    *,
    stage: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[Student, list[StudentScore], list[StudentDocument]]], int]:
    await PolicyService.require(session, actor, "education.student.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters: list[ColumnElement[bool]] = []
    if stage:
        filters.append(Student.stage == stage)
    if search and search.strip():
        pat = f"%{_escape_like(search.strip())}%"
        matching_parties = select(Party.id).where(Party.name.ilike(pat, escape="\\"))
        filters.append(
            Student.reference.ilike(pat, escape="\\")
            | Student.current_school.ilike(pat, escape="\\")
            | Student.preferred_subject.ilike(pat, escape="\\")
            | Student.party_id.in_(matching_parties)
        )

    total = int((await session.scalar(select(func.count(Student.id)).where(*filters))) or 0)
    students = list(
        (
            await session.scalars(
                select(Student)
                .where(*filters)
                .order_by(Student.created_at.desc(), Student.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    scores_map, docs_map = await _load_student_children(session, [s.id for s in students])
    return [(s, scores_map.get(s.id, []), docs_map.get(s.id, [])) for s in students], total


async def get_student(
    session: AsyncSession, actor: Actor, student_id: UUID
) -> tuple[Student, list[StudentScore], list[StudentDocument]]:
    await PolicyService.require(session, actor, "education.student.read")
    student = await session.get(Student, student_id)
    if student is None:
        raise NotFoundError("Student not found.")
    scores_map, docs_map = await _load_student_children(session, [student.id])
    return student, scores_map.get(student.id, []), docs_map.get(student.id, [])


async def create_student(
    session: AsyncSession, actor: Actor, data: StudentCreate
) -> tuple[Student, list[StudentScore], list[StudentDocument]]:
    await PolicyService.require(
        session, actor, "education.student.write", company_id=data.company_id
    )
    company = await session.get(Company, data.company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    party = await session.get(Party, data.party_id)
    if party is None or not party.is_active:
        raise NotFoundError("Active party not found.")

    existing = await session.scalar(select(Student).where(Student.party_id == data.party_id))
    if existing is not None:
        raise ConflictError("This contact already has a student profile.")

    ref = await allocate_number(
        session,
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        doc_type="STU",
        default_prefix="STU",
    )
    student = Student(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        party_id=data.party_id,
        reference=ref,
        stage=data.stage,
        date_of_birth=data.date_of_birth,
        nationality=data.nationality,
        current_school=data.current_school,
        qualification=data.qualification,
        graduation_year=data.graduation_year,
        gpa=_quantize_opt(data.gpa),
        gpa_scale=data.gpa_scale,
        target_intake=data.target_intake,
        preferred_subject=data.preferred_subject,
        advisor_name=data.advisor_name,
        notes=data.notes,
    )
    session.add(student)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.student.created",
        resource_type="student",
        resource_id=student.id,
        payload={"reference": ref, "party_id": str(data.party_id), "stage": student.stage},
    )
    await session.commit()
    return student, [], []


async def update_student(
    session: AsyncSession, actor: Actor, student_id: UUID, data: StudentUpdate
) -> tuple[Student, list[StudentScore], list[StudentDocument]]:
    await PolicyService.require(session, actor, "education.student.write")
    student = await session.scalar(
        select(Student).where(Student.id == student_id).with_for_update()
    )
    if student is None:
        raise NotFoundError("Student not found.")
    if student.version != data.version:
        raise ConflictError("Student was modified concurrently; reload and retry.")

    changes: dict[str, Any] = {}
    for field in (
        "stage",
        "current_school",
        "qualification",
        "graduation_year",
        "gpa_scale",
        "target_intake",
        "preferred_subject",
        "advisor_name",
        "notes",
    ):
        val = getattr(data, field)
        if val is not None:
            setattr(student, field, val)
            changes[field] = val
    if data.gpa is not None:
        student.gpa = _quantize_opt(data.gpa)
        changes["gpa"] = data.gpa

    student.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.student.updated",
        resource_type="student",
        resource_id=student.id,
        payload=changes,
    )
    scores_map, docs_map = await _load_student_children(session, [student.id])
    await session.commit()
    return student, scores_map.get(student.id, []), docs_map.get(student.id, [])


async def add_student_score(
    session: AsyncSession, actor: Actor, student_id: UUID, data: StudentScoreCreate
) -> StudentScore:
    await PolicyService.require(session, actor, "education.student.write")
    student = await session.get(Student, student_id)
    if student is None:
        raise NotFoundError("Student not found.")

    score = StudentScore(
        tenant_id=actor.tenant_id,
        student_id=student.id,
        exam_type=data.exam_type,
        score=_quantize_req(data.score),
        max_score=_quantize_opt(data.max_score),
        reading=_quantize_opt(data.reading),
        listening=_quantize_opt(data.listening),
        writing=_quantize_opt(data.writing),
        speaking=_quantize_opt(data.speaking),
        math=_quantize_opt(data.math),
        exam_date=data.exam_date,
        valid_until=data.valid_until,
        certificate_number=data.certificate_number,
        notes=data.notes,
    )
    session.add(score)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.student.score_added",
        resource_type="student",
        resource_id=student.id,
        payload={"exam_type": score.exam_type, "score": format(score.score, "f")},
    )
    await session.commit()
    return score


async def delete_student_score(
    session: AsyncSession, actor: Actor, student_id: UUID, score_id: UUID
) -> None:
    await PolicyService.require(session, actor, "education.student.write")
    score = await session.scalar(
        select(StudentScore).where(
            StudentScore.id == score_id, StudentScore.student_id == student_id
        )
    )
    if score is None:
        raise NotFoundError("Student exam score not found.")
    exam_type = score.exam_type
    await session.delete(score)
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.student.score_deleted",
        resource_type="student",
        resource_id=student_id,
        payload={"score_id": str(score_id), "exam_type": exam_type},
    )
    await session.commit()


async def add_student_document(
    session: AsyncSession, actor: Actor, student_id: UUID, data: StudentDocumentCreate
) -> StudentDocument:
    await PolicyService.require(session, actor, "education.student.write")
    student = await session.get(Student, student_id)
    if student is None:
        raise NotFoundError("Student not found.")

    doc = StudentDocument(
        tenant_id=actor.tenant_id,
        student_id=student.id,
        document_type=data.document_type,
        title=data.title,
        issue_date=data.issue_date,
        expiry_date=data.expiry_date,
        attachment_id=data.attachment_id,
        notes=data.notes,
    )
    session.add(doc)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.student.document_added",
        resource_type="student",
        resource_id=student.id,
        payload={"document_type": doc.document_type, "title": doc.title},
    )
    await session.commit()
    return doc


async def verify_student_document(
    session: AsyncSession,
    actor: Actor,
    student_id: UUID,
    doc_id: UUID,
    data: StudentDocumentVerify,
) -> StudentDocument:
    await PolicyService.require(session, actor, "education.student.write")
    doc = await session.scalar(
        select(StudentDocument)
        .where(StudentDocument.id == doc_id, StudentDocument.student_id == student_id)
        .with_for_update()
    )
    if doc is None:
        raise NotFoundError("Student document not found.")

    doc.verified = data.verified
    doc.verified_by = actor.user_id if data.verified else None
    doc.verified_at = datetime.now(UTC) if data.verified else None

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.student.document_verified",
        resource_type="student",
        resource_id=student_id,
        payload={"document_id": str(doc.id), "title": doc.title, "verified": doc.verified},
    )
    await session.commit()
    return doc


_STANDARD_ABROAD_DOCS: tuple[tuple[str, str], ...] = (
    ("passport", "International Passport"),
    ("transcript", "Academic Transcript"),
    ("diploma", "High School / University Diploma"),
    ("language", "Language Certificate (IELTS / TOEFL)"),
    ("cv", "Curriculum Vitae (CV)"),
    ("motivation", "Motivation Letter (SOP)"),
    ("recommendation", "Recommendation Letters"),
    ("financial", "Bank / Financial Statement"),
)


async def attach_file_to_student_document(
    session: AsyncSession,
    actor: Actor,
    student_id: UUID,
    doc_id: UUID,
    data: StudentDocumentAttach,
) -> StudentDocument:
    await PolicyService.require(session, actor, "education.student.write")
    doc = await session.scalar(
        select(StudentDocument)
        .where(StudentDocument.id == doc_id, StudentDocument.student_id == student_id)
        .with_for_update()
    )
    if doc is None:
        raise NotFoundError("Student document not found.")

    doc.attachment_id = data.attachment_id
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.student.document_file_linked",
        resource_type="student",
        resource_id=student_id,
        payload={
            "document_id": str(doc.id),
            "title": doc.title,
            "attachment_id": str(data.attachment_id) if data.attachment_id else None,
        },
    )
    await session.commit()
    return doc


async def delete_student_document(
    session: AsyncSession, actor: Actor, student_id: UUID, doc_id: UUID
) -> None:
    await PolicyService.require(session, actor, "education.student.write")
    doc = await session.scalar(
        select(StudentDocument).where(
            StudentDocument.id == doc_id, StudentDocument.student_id == student_id
        )
    )
    if doc is None:
        raise NotFoundError("Student document not found.")
    title = doc.title
    await session.delete(doc)
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.student.document_deleted",
        resource_type="student",
        resource_id=student_id,
        payload={"document_id": str(doc_id), "title": title},
    )
    await session.commit()


async def populate_standard_student_documents(
    session: AsyncSession, actor: Actor, student_id: UUID
) -> list[StudentDocument]:
    """Idempotently populate the standard Study Abroad application document checklist."""
    await PolicyService.require(session, actor, "education.student.write")
    student = await session.get(Student, student_id)
    if student is None:
        raise NotFoundError("Student not found.")

    existing = list(
        (
            await session.scalars(
                select(StudentDocument).where(StudentDocument.student_id == student.id)
            )
        ).all()
    )
    existing_types = {d.document_type for d in existing}
    added = 0
    for doc_type, title in _STANDARD_ABROAD_DOCS:
        if doc_type not in existing_types:
            session.add(
                StudentDocument(
                    tenant_id=actor.tenant_id,
                    student_id=student.id,
                    document_type=doc_type,
                    title=title,
                )
            )
            added += 1

    await session.flush()
    all_docs = list(
        (
            await session.scalars(
                select(StudentDocument)
                .where(StudentDocument.student_id == student.id)
                .order_by(StudentDocument.created_at.asc())
            )
        ).all()
    )
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.student.checklist_populated",
        resource_type="student",
        resource_id=student.id,
        payload={"added_count": added},
    )
    await session.commit()
    return all_docs


# ---------------------------------------------------------------------------
# Partner Universities & Programs (Study Abroad)
# ---------------------------------------------------------------------------

_SAMPLE_UNIVERSITIES: list[dict[str, Any]] = [
    {
        "name": "University of Twente",
        "country": "Netherlands",
        "city": "Enschede",
        "website": "https://www.utwente.nl",
        "ranking_system": "QS World University Rankings",
        "ranking_year": 2027,
        "ranking_position": 244,
        "commission_rate_percent": "10",
        "programs": [
            {
                "name": "BSc Technical Computer Science",
                "degree_level": "bachelor",
                "study_language": "English",
                "academic_year": "2026/2027",
                "tuition_min": "13500",
                "tuition_max": "14500",
                "currency": "EUR",
                "living_month_min": "950",
                "living_month_max": "1250",
                "admission_criteria": (
                    "VWO-equivalent secondary diploma with strong Mathematics; IELTS 6.0 "
                    "(min 5.5 per section) or TOEFL iBT 80."
                ),
                "source_url": "https://www.utwente.nl/en/education/bachelor/programmes/technical-computer-science/",
                "requirements_json": [
                    {
                        "exam_type": "ielts",
                        "minimum_score": "6.0",
                        "minimum_section_score": "5.5",
                        "alternative_group": "english",
                    },
                    {
                        "exam_type": "toefl",
                        "minimum_score": "80",
                        "minimum_section_score": "18",
                        "alternative_group": "english",
                    },
                ],
            },
        ],
    },
    {
        "name": "Universidad Autonoma de Madrid (UAM)",
        "country": "Spain",
        "city": "Madrid",
        "website": "https://www.uam.es",
        "ranking_system": "QS World University Rankings",
        "ranking_year": 2027,
        "ranking_position": 215,
        "commission_rate_percent": "8",
        "programs": [
            {
                "name": "Bachelor in International Business & Economics",
                "degree_level": "bachelor",
                "study_language": "English / Spanish",
                "academic_year": "2026/2027",
                "tuition_min": "1800",
                "tuition_max": "6800",
                "currency": "EUR",
                "living_month_min": "900",
                "living_month_max": "1300",
                "admission_criteria": (
                    "Homologated high-school diploma + UNEDasiss / GPA >= 75/100; IELTS 6.0."
                ),
                "source_url": "https://www.uam.es/uam/en/inicio",
                "requirements_json": [
                    {
                        "exam_type": "gpa_100",
                        "minimum_score": "75",
                        "minimum_section_score": None,
                        "alternative_group": None,
                    },
                    {
                        "exam_type": "ielts",
                        "minimum_score": "6.0",
                        "minimum_section_score": "5.5",
                        "alternative_group": None,
                    },
                ],
            },
        ],
    },
    {
        "name": "University of Lisbon (Instituto Superior Tecnico)",
        "country": "Portugal",
        "city": "Lisbon",
        "website": "https://tecnico.ulisboa.pt",
        "ranking_system": "QS World University Rankings",
        "ranking_year": 2027,
        "ranking_position": 260,
        "commission_rate_percent": "10",
        "programs": [
            {
                "name": "BSc Computer Science & Engineering",
                "degree_level": "bachelor",
                "study_language": "English / Portuguese",
                "academic_year": "2026/2027",
                "tuition_min": "7000",
                "tuition_max": "7000",
                "currency": "EUR",
                "living_month_min": "850",
                "living_month_max": "1150",
                "admission_criteria": (
                    "International student statute: strong Mathematics "
                    "(SAT >= 1200 with Math >= 600) and IELTS >= 6.0."
                ),
                "source_url": "https://tecnico.ulisboa.pt/en/",
                "requirements_json": [
                    {
                        "exam_type": "sat",
                        "minimum_score": "1200",
                        "minimum_section_score": "600",
                        "alternative_group": None,
                    },
                    {
                        "exam_type": "ielts",
                        "minimum_score": "6.0",
                        "minimum_section_score": "5.5",
                        "alternative_group": None,
                    },
                ],
            },
        ],
    },
    {
        "name": "Politecnico di Torino",
        "country": "Italy",
        "city": "Turin",
        "website": "https://www.polito.it",
        "ranking_system": "QS World University Rankings",
        "ranking_year": 2027,
        "ranking_position": 241,
        "commission_rate_percent": "12",
        "programs": [
            {
                "name": "BSc Computer Engineering (English Track)",
                "degree_level": "bachelor",
                "study_language": "English",
                "academic_year": "2026/2027",
                "tuition_min": "156",
                "tuition_max": "3900",
                "currency": "EUR",
                "living_month_min": "750",
                "living_month_max": "1050",
                "admission_criteria": (
                    "12 years schooling + PoliTO TIL-I >= 52 OR SAT >= 1040 (min 520 Reading & "
                    "520 Math); IELTS >= 5.5."
                ),
                "source_url": "https://www.polito.it/en/education/bachelor-s-degree-programmes",
                "requirements_json": [
                    {
                        "exam_type": "sat",
                        "minimum_score": "1040",
                        "minimum_section_score": "520",
                        "alternative_group": "polito_entry",
                    },
                    {
                        "exam_type": "til_i",
                        "minimum_score": "52",
                        "minimum_section_score": None,
                        "alternative_group": "polito_entry",
                    },
                    {
                        "exam_type": "ielts",
                        "minimum_score": "5.5",
                        "minimum_section_score": "5.0",
                        "alternative_group": None,
                    },
                ],
            },
        ],
    },
]


async def list_universities(
    session: AsyncSession,
    actor: Actor,
    *,
    country: str | None = None,
    search: str | None = None,
) -> list[University]:
    await PolicyService.require(session, actor, "education.abroad.read")
    filters: list[ColumnElement[bool]] = []
    if country and country.strip():
        filters.append(University.country.ilike(f"%{_escape_like(country.strip())}%", escape="\\"))
    if search and search.strip():
        pat = f"%{_escape_like(search.strip())}%"
        filters.append(
            University.name.ilike(pat, escape="\\") | University.city.ilike(pat, escape="\\")
        )
    return list(
        (
            await session.scalars(
                select(University)
                .where(*filters)
                .order_by(University.ranking_position.asc().nulls_last(), University.name.asc())
            )
        ).all()
    )


async def create_university(
    session: AsyncSession, actor: Actor, data: UniversityCreate
) -> University:
    await PolicyService.require(session, actor, "education.abroad.write")
    existing = await session.scalar(select(University).where(University.name == data.name))
    if existing is not None:
        raise ConflictError(f"University '{data.name}' already exists.")

    uni = University(
        tenant_id=actor.tenant_id,
        name=data.name,
        country=data.country,
        city=data.city,
        website=data.website,
        ranking_system=data.ranking_system,
        ranking_year=data.ranking_year,
        ranking_position=data.ranking_position,
        commission_rate_percent=_quantize_req(data.commission_rate_percent),
    )
    session.add(uni)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.university.created",
        resource_type="university",
        resource_id=uni.id,
        payload={"name": uni.name, "country": uni.country},
    )
    await session.commit()
    return uni


async def seed_sample_universities(session: AsyncSession, actor: Actor) -> list[University]:
    """Opt-in idempotent seeding of sample EU partner universities and programs."""
    await PolicyService.require(session, actor, "education.abroad.write")
    created_unis = 0
    created_progs = 0

    for item in _SAMPLE_UNIVERSITIES:
        uni = await session.scalar(select(University).where(University.name == item["name"]))
        if uni is None:
            uni = University(
                tenant_id=actor.tenant_id,
                name=item["name"],
                country=item["country"],
                city=item["city"],
                website=item["website"],
                ranking_system=item["ranking_system"],
                ranking_year=item["ranking_year"],
                ranking_position=item["ranking_position"],
                commission_rate_percent=_quantize_req(item["commission_rate_percent"]),
            )
            session.add(uni)
            await session.flush()
            created_unis += 1

        for pdata in item["programs"]:
            existing_prog = await session.scalar(
                select(UniversityProgram).where(
                    UniversityProgram.university_id == uni.id,
                    UniversityProgram.name == pdata["name"],
                )
            )
            if existing_prog is None:
                prog = UniversityProgram(
                    tenant_id=actor.tenant_id,
                    university_id=uni.id,
                    name=pdata["name"],
                    degree_level=pdata["degree_level"],
                    study_language=pdata["study_language"],
                    academic_year=pdata["academic_year"],
                    tuition_min=_quantize_req(pdata["tuition_min"]),
                    tuition_max=_quantize_req(pdata["tuition_max"]),
                    currency=pdata["currency"],
                    living_month_min=_quantize_req(pdata["living_month_min"]),
                    living_month_max=_quantize_req(pdata["living_month_max"]),
                    admission_criteria=pdata["admission_criteria"],
                    source_url=pdata["source_url"],
                    requirements_json=pdata["requirements_json"],
                )
                session.add(prog)
                created_progs += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.universities.seeded",
        resource_type="university",
        resource_id=actor.tenant_id,
        payload={"universities_created": created_unis, "programs_created": created_progs},
    )
    all_unis = list(
        (
            await session.scalars(
                select(University).order_by(
                    University.ranking_position.asc().nulls_last(), University.name.asc()
                )
            )
        ).all()
    )
    await session.commit()
    return all_unis


async def list_programs(
    session: AsyncSession,
    actor: Actor,
    *,
    university_id: UUID | None = None,
    degree_level: str | None = None,
) -> list[UniversityProgram]:
    await PolicyService.require(session, actor, "education.abroad.read")
    filters: list[ColumnElement[bool]] = []
    if university_id is not None:
        filters.append(UniversityProgram.university_id == university_id)
    if degree_level:
        filters.append(UniversityProgram.degree_level == degree_level)
    return list(
        (
            await session.scalars(
                select(UniversityProgram).where(*filters).order_by(UniversityProgram.name.asc())
            )
        ).all()
    )


async def create_program(
    session: AsyncSession, actor: Actor, data: ProgramCreate
) -> UniversityProgram:
    await PolicyService.require(session, actor, "education.abroad.write")
    uni = await session.get(University, data.university_id)
    if uni is None:
        raise NotFoundError("University not found.")

    reqs_json: list[dict[str, Any]] = [
        {
            "exam_type": r.exam_type,
            "minimum_score": r.minimum_score,
            "minimum_section_score": r.minimum_section_score,
            "alternative_group": r.alternative_group,
        }
        for r in data.requirements
    ]
    prog = UniversityProgram(
        tenant_id=actor.tenant_id,
        university_id=uni.id,
        name=data.name,
        degree_level=data.degree_level,
        study_language=data.study_language,
        academic_year=data.academic_year,
        tuition_min=_quantize_req(data.tuition_min),
        tuition_max=_quantize_req(data.tuition_max),
        currency=data.currency,
        living_month_min=_quantize_req(data.living_month_min),
        living_month_max=_quantize_req(data.living_month_max),
        admission_criteria=data.admission_criteria,
        source_url=data.source_url,
        requirements_json=reqs_json,
    )
    session.add(prog)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.program.created",
        resource_type="program",
        resource_id=prog.id,
        payload={"university_id": str(uni.id), "name": prog.name},
    )
    await session.commit()
    return prog


# ---------------------------------------------------------------------------
# Study Abroad Applications & Transparent Profile Fit Calculator
# ---------------------------------------------------------------------------


async def list_applications(
    session: AsyncSession,
    actor: Actor,
    *,
    state: str | None = None,
    student_id: UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[StudyApplication], int]:
    await PolicyService.require(session, actor, "education.abroad.read")
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)

    filters: list[ColumnElement[bool]] = []
    if state:
        filters.append(StudyApplication.state == state)
    if student_id is not None:
        filters.append(StudyApplication.student_id == student_id)

    total = int(
        (await session.scalar(select(func.count(StudyApplication.id)).where(*filters))) or 0
    )
    rows = list(
        (
            await session.scalars(
                select(StudyApplication)
                .where(*filters)
                .order_by(StudyApplication.created_at.desc(), StudyApplication.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def get_application(
    session: AsyncSession, actor: Actor, application_id: UUID
) -> StudyApplication:
    await PolicyService.require(session, actor, "education.abroad.read")
    app = await session.get(StudyApplication, application_id)
    if app is None:
        raise NotFoundError("Study application not found.")
    return app


async def create_application(
    session: AsyncSession, actor: Actor, data: ApplicationCreate
) -> StudyApplication:
    await PolicyService.require(
        session, actor, "education.abroad.write", company_id=data.company_id
    )
    company = await session.get(Company, data.company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    student = await session.get(Student, data.student_id)
    if student is None:
        raise NotFoundError("Student not found.")
    program = await session.get(UniversityProgram, data.program_id)
    if program is None:
        raise NotFoundError("University program not found.")

    app = StudyApplication(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        student_id=student.id,
        program_id=program.id,
        intake=data.intake or student.target_intake,
        deadline=data.deadline,
        service_fee=_quantize_req(data.service_fee),
        commission_amount=_quantize_req(data.commission_amount),
        currency=data.currency,
        notes=data.notes,
    )
    session.add(app)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.application.created",
        resource_type="application",
        resource_id=app.id,
        payload={
            "student_id": str(student.id),
            "program_id": str(program.id),
            "state": app.state,
        },
    )
    await session.commit()
    return app


async def update_application(
    session: AsyncSession, actor: Actor, application_id: UUID, data: ApplicationUpdate
) -> StudyApplication:
    await PolicyService.require(session, actor, "education.abroad.write")
    app = await session.scalar(
        select(StudyApplication).where(StudyApplication.id == application_id).with_for_update()
    )
    if app is None:
        raise NotFoundError("Study application not found.")
    if app.version != data.version:
        raise ConflictError("Application was modified concurrently; reload and retry.")

    changes: dict[str, Any] = {}
    if data.state is not None:
        app.state = data.state
        changes["state"] = data.state
    if data.manual_requirements_confirmed is not None:
        app.manual_requirements_confirmed = data.manual_requirements_confirmed
        changes["manual_requirements_confirmed"] = data.manual_requirements_confirmed
    if data.commission_status is not None:
        app.commission_status = data.commission_status
        changes["commission_status"] = data.commission_status
    if data.service_fee is not None:
        app.service_fee = _quantize_req(data.service_fee)
        changes["service_fee"] = data.service_fee
    if data.commission_amount is not None:
        app.commission_amount = _quantize_req(data.commission_amount)
        changes["commission_amount"] = data.commission_amount
    if data.notes is not None:
        app.notes = data.notes
        changes["notes"] = data.notes

    app.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.application.updated",
        resource_type="application",
        resource_id=app.id,
        payload=changes,
    )
    await session.commit()
    return app


def _evaluate_requirement(
    req: dict[str, Any], valid_scores: list[StudentScore]
) -> tuple[str, Decimal, str]:
    """Evaluate one requirement against non-expired student scores.

    Returns (status: 'met' | 'below' | 'missing', margin, human_summary).
    """
    exam_type = str(req.get("exam_type", "")).strip()
    min_score = parse_exact_decimal(str(req.get("minimum_score", "0")))
    raw_min_sec = req.get("minimum_section_score")
    min_sec = parse_exact_decimal(str(raw_min_sec)) if raw_min_sec not in (None, "") else None

    matching = [s for s in valid_scores if s.exam_type == exam_type]
    if not matching:
        return ("missing", Decimal("0"), f"{exam_type.upper()}: missing (min {min_score:f})")

    best = max(matching, key=lambda s: s.score)
    margin = ((best.score - min_score) / min_score) if min_score > 0 else Decimal("0")

    if best.score < min_score:
        return (
            "below",
            margin,
            f"{exam_type.upper()}: {best.score:.2f} < required {min_score:.2f}",
        )

    if min_sec is not None:
        if exam_type == "sat":
            sections = [("Reading", best.reading), ("Math", best.math)]
        elif exam_type in ("ielts", "toefl", "mock_ielts"):
            sections = [
                ("Reading", best.reading),
                ("Listening", best.listening),
                ("Writing", best.writing),
                ("Speaking", best.speaking),
            ]
        else:
            sections = [
                (lbl, val)
                for lbl, val in (
                    ("Reading", best.reading),
                    ("Listening", best.listening),
                    ("Writing", best.writing),
                    ("Speaking", best.speaking),
                    ("Math", best.math),
                )
                if val is not None
            ]

        missing_secs = [lbl for lbl, val in sections if val is None]
        if missing_secs:
            return (
                "below",
                Decimal("-0.10"),
                f"{exam_type.upper()}: {best.score:.2f} OK, but missing section scores "
                f"({', '.join(missing_secs)} >= {min_sec:.2f} required)",
            )
        low_secs = [
            f"{lbl} {val:.2f}" for lbl, val in sections if val is not None and val < min_sec
        ]
        if low_secs:
            return (
                "below",
                Decimal("-0.15"),
                f"{exam_type.upper()}: overall {best.score:.2f} OK, but section below "
                f"{min_sec:.2f} ({', '.join(low_secs)})",
            )

    return ("met", margin, f"{exam_type.upper()}: {best.score:.2f} >= {min_score:.2f} (OK)")


async def calculate_application_fit(
    session: AsyncSession, actor: Actor, application_id: UUID
) -> StudyApplication:
    """Transparent rule-of-thumb profile fit calculator (non-statistical screening)."""
    await PolicyService.require(session, actor, "education.abroad.write")
    app = await session.scalar(
        select(StudyApplication).where(StudyApplication.id == application_id).with_for_update()
    )
    if app is None:
        raise NotFoundError("Study application not found.")
    if not app.manual_requirements_confirmed:
        raise ConflictError(
            "Confirm manual requirements review on this application before calculating profile fit."
        )

    program = await session.get(UniversityProgram, app.program_id)
    if program is None:
        raise NotFoundError("University program not found.")

    today = date.today()
    all_scores = list(
        (
            await session.scalars(
                select(StudentScore).where(StudentScore.student_id == app.student_id)
            )
        ).all()
    )
    valid_scores = [s for s in all_scores if s.valid_until is None or s.valid_until >= today]

    reqs = program.requirements_json or []
    disclaimer = (
        "Rule-of-thumb screening estimate based on verified score thresholds "
        "(not a statistical admission probability)."
    )

    if not reqs:
        app.fit_status = "incomplete"
        app.fit_percent = Decimal("0").quantize(MONEY_SCALE)
        app.fit_detail = (
            f"{disclaimer}\nNo structured score requirements configured on '{program.name}'."
        )
    else:
        groups: dict[str, list[dict[str, Any]]] = {}
        for idx, req in enumerate(reqs):
            gname = req.get("alternative_group") or f"__req_{idx}"
            groups.setdefault(str(gname), []).append(req)

        slot_statuses: list[str] = []
        margins: list[Decimal] = []
        lines: list[str] = [disclaimer]

        for gname, items in groups.items():
            evals = [_evaluate_requirement(r, valid_scores) for r in items]
            met_evals = [e for e in evals if e[0] == "met"]
            below_evals = [e for e in evals if e[0] == "below"]
            label = f"[{gname}] " if not gname.startswith("__req_") else ""

            if met_evals:
                best_met = max(met_evals, key=lambda e: e[1])
                slot_statuses.append("met")
                margins.append(best_met[1])
                lines.append(f"PASS {label}{best_met[2]}")
            elif below_evals:
                best_below = max(below_evals, key=lambda e: e[1])
                slot_statuses.append("below")
                margins.append(best_below[1])
                lines.append(f"BELOW {label}{best_below[2]}")
            else:
                slot_statuses.append("missing")
                missing_txt = " OR ".join(e[2] for e in evals)
                lines.append(f"MISSING {label}{missing_txt}")

        if "missing" in slot_statuses:
            app.fit_status = "incomplete"
            app.fit_percent = Decimal("0").quantize(MONEY_SCALE)
        elif "below" in slot_statuses:
            avg_margin = sum(margins, Decimal("0")) / Decimal(len(margins))
            pct = max(Decimal("10.00"), min(Decimal("49.00"), Decimal("45.00") + avg_margin * 100))
            app.fit_status = "below"
            app.fit_percent = pct.quantize(_TWO_DP).quantize(MONEY_SCALE)
        else:
            avg_margin = sum(margins, Decimal("0")) / Decimal(len(margins))
            bonus = max(Decimal("0"), avg_margin) * Decimal("100")
            pct = min(Decimal("90.00"), Decimal("55.00") + bonus)
            app.fit_status = "fit"
            app.fit_percent = pct.quantize(_TWO_DP).quantize(MONEY_SCALE)

        app.fit_detail = "\n".join(lines)

    app.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.application.fit_calculated",
        resource_type="application",
        resource_id=app.id,
        payload={"fit_status": app.fit_status, "fit_percent": format(app.fit_percent, "f")},
    )
    await session.commit()
    return app


async def mark_application_invoiced(
    session: AsyncSession,
    actor: Actor,
    application_id: UUID,
    invoice_id: UUID,
    *,
    is_commission: bool = False,
) -> StudyApplication:
    await PolicyService.require(session, actor, "education.abroad.write")
    app = await session.scalar(
        select(StudyApplication).where(StudyApplication.id == application_id).with_for_update()
    )
    if app is None:
        raise NotFoundError("Study application not found.")
    app.invoice_id = invoice_id
    if is_commission and app.commission_status in ("pending", "eligible"):
        app.commission_status = "invoiced"
    app.version += 1
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="education.application.invoiced",
        resource_type="application",
        resource_id=app.id,
        payload={"invoice_id": str(invoice_id), "is_commission": is_commission},
    )
    await session.commit()
    return app


# ---------------------------------------------------------------------------
# Courses, Cohorts, Enrollments & Class Attendance (Face-to-Face Academy)
# ---------------------------------------------------------------------------


async def list_courses(
    session: AsyncSession,
    actor: Actor,
    *,
    category: str | None = None,
    search: str | None = None,
) -> list[Course]:
    await PolicyService.require(session, actor, "education.course.read")
    filters: list[ColumnElement[bool]] = []
    if category:
        filters.append(Course.category == category)
    if search and search.strip():
        pat = f"%{_escape_like(search.strip())}%"
        filters.append(Course.name.ilike(pat, escape="\\") | Course.code.ilike(pat, escape="\\"))
    return list(
        (await session.scalars(select(Course).where(*filters).order_by(Course.code.asc()))).all()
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
    course_id: UUID | None = None,
    status: str | None = None,
) -> list[tuple[Cohort, int]]:
    await PolicyService.require(session, actor, "education.course.read")
    filters: list[ColumnElement[bool]] = []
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
    cohort_id: UUID | None = None,
    student_id: UUID | None = None,
) -> list[Enrollment]:
    await PolicyService.require(session, actor, "education.course.read")
    filters: list[ColumnElement[bool]] = []
    if cohort_id is not None:
        filters.append(Enrollment.cohort_id == cohort_id)
    if student_id is not None:
        filters.append(Enrollment.student_id == student_id)
    return list(
        (
            await session.scalars(
                select(Enrollment).where(*filters).order_by(Enrollment.created_at.desc())
            )
        ).all()
    )


async def get_enrollment(session: AsyncSession, actor: Actor, enrollment_id: UUID) -> Enrollment:
    await PolicyService.require(session, actor, "education.course.read")
    enrollment = await session.get(Enrollment, enrollment_id)
    if enrollment is None:
        raise NotFoundError("Enrollment not found.")
    return enrollment


async def create_enrollment(
    session: AsyncSession, actor: Actor, data: EnrollmentCreate
) -> Enrollment:
    await PolicyService.require(session, actor, "education.course.write")
    cohort = await session.scalar(
        select(Cohort).where(Cohort.id == data.cohort_id).with_for_update()
    )
    if cohort is None:
        raise NotFoundError("Cohort not found.")
    student = await session.get(Student, data.student_id)
    if student is None:
        raise NotFoundError("Student not found.")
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
        enrolled_date=data.enrolled_date or date.today(),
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
    await PolicyService.require(session, actor, "education.course.write")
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
) -> list[Attendance]:
    await PolicyService.require(session, actor, "education.course.read")
    filters: list[ColumnElement[bool]] = [Attendance.cohort_id == cohort_id]
    if session_date is not None:
        filters.append(Attendance.session_date == session_date)
    return list(
        (
            await session.scalars(
                select(Attendance)
                .where(*filters)
                .order_by(Attendance.session_date.desc(), Attendance.created_at.asc())
            )
        ).all()
    )


async def record_attendance_batch(
    session: AsyncSession,
    actor: Actor,
    cohort_id: UUID,
    data: AttendanceBatchRequest,
) -> list[Attendance]:
    await PolicyService.require(session, actor, "education.course.write")
    cohort = await session.get(Cohort, cohort_id)
    if cohort is None:
        raise NotFoundError("Cohort not found.")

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
