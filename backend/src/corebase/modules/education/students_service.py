"""Education Students, Exam Scores, and per-student Document Vault service."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError, ValidationError
from corebase.core.models import Attachment, Company, Party
from corebase.core.money import MONEY_SCALE, parse_exact_decimal
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.core.query import clamp_pagination, escape_like
from corebase.modules.education.models import Student, StudentDocument, StudentScore
from corebase.modules.education.schemas import (
    StudentCreate,
    StudentDocumentAttach,
    StudentDocumentCreate,
    StudentDocumentVerify,
    StudentScoreCreate,
    StudentUpdate,
)
from corebase.modules.education.seed_data import STANDARD_ABROAD_DOCS


def _quantize_opt(val: str | None) -> Decimal | None:
    if val is None:
        return None
    return parse_exact_decimal(val).quantize(MONEY_SCALE)


def _quantize_req(val: str) -> Decimal:
    return parse_exact_decimal(val).quantize(MONEY_SCALE)


async def _validate_student_attachment(
    session: AsyncSession, student_id: UUID, attachment_id: UUID | None
) -> None:
    if attachment_id is None:
        return
    att = await session.get(Attachment, attachment_id)
    if att is None:
        raise NotFoundError("Referenced attachment not found.")
    if att.resource_type != "student" or att.resource_id != str(student_id):
        raise ValidationError("Attachment does not belong to this student record.")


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
    company_id: UUID | None = None,
    stage: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[Student, list[StudentScore], list[StudentDocument]]], int]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "education.student.read", company_id=company_id
    )
    limit, offset = clamp_pagination(limit, offset)

    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        filters.append(Student.company_id.in_(allowed_companies))
    if stage:
        filters.append(Student.stage == stage)
    if search and search.strip():
        pat = f"%{escape_like(search.strip())}%"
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
    student = await session.get(Student, student_id)
    if student is None:
        await PolicyService.require(session, actor, "education.student.read")
        raise NotFoundError("Student not found.")
    await PolicyService.require(
        session, actor, "education.student.read", company_id=student.company_id
    )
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
    company_id = await session.scalar(select(Student.company_id).where(Student.id == student_id))
    if company_id is None:
        await PolicyService.require(session, actor, "education.student.write")
        raise NotFoundError("Student not found.")
    await PolicyService.require(session, actor, "education.student.write", company_id=company_id)

    student = await session.scalar(
        select(Student).where(Student.id == student_id).with_for_update()
    )
    if student is None:
        raise NotFoundError("Student not found.")
    if student.version != data.version:
        raise ConflictError("Student was modified concurrently; reload and retry.")

    changes: dict[str, Any] = {}
    if "stage" in data.model_fields_set and data.stage is not None:
        student.stage = data.stage
        changes["stage"] = data.stage
    for field in (
        "current_school",
        "qualification",
        "graduation_year",
        "gpa_scale",
        "target_intake",
        "preferred_subject",
        "advisor_name",
        "notes",
    ):
        if field in data.model_fields_set:
            val = getattr(data, field)
            setattr(student, field, val)
            changes[field] = val
    if "gpa" in data.model_fields_set:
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
    student = await session.get(Student, student_id)
    if student is None:
        await PolicyService.require(session, actor, "education.student.write")
        raise NotFoundError("Student not found.")
    await PolicyService.require(
        session, actor, "education.student.write", company_id=student.company_id
    )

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
    student = await session.get(Student, student_id)
    if student is None:
        await PolicyService.require(session, actor, "education.student.write")
        raise NotFoundError("Student not found.")
    await PolicyService.require(
        session, actor, "education.student.write", company_id=student.company_id
    )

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
    student = await session.get(Student, student_id)
    if student is None:
        await PolicyService.require(session, actor, "education.student.write")
        raise NotFoundError("Student not found.")
    await PolicyService.require(
        session, actor, "education.student.write", company_id=student.company_id
    )
    await _validate_student_attachment(session, student.id, data.attachment_id)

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
    student = await session.get(Student, student_id)
    if student is None:
        await PolicyService.require(session, actor, "education.student.write")
        raise NotFoundError("Student not found.")
    await PolicyService.require(
        session, actor, "education.student.write", company_id=student.company_id
    )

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


async def attach_file_to_student_document(
    session: AsyncSession,
    actor: Actor,
    student_id: UUID,
    doc_id: UUID,
    data: StudentDocumentAttach,
) -> StudentDocument:
    student = await session.get(Student, student_id)
    if student is None:
        await PolicyService.require(session, actor, "education.student.write")
        raise NotFoundError("Student not found.")
    await PolicyService.require(
        session, actor, "education.student.write", company_id=student.company_id
    )
    await _validate_student_attachment(session, student.id, data.attachment_id)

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
    student = await session.get(Student, student_id)
    if student is None:
        await PolicyService.require(session, actor, "education.student.write")
        raise NotFoundError("Student not found.")
    await PolicyService.require(
        session, actor, "education.student.write", company_id=student.company_id
    )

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
    student = await session.get(Student, student_id)
    if student is None:
        await PolicyService.require(session, actor, "education.student.write")
        raise NotFoundError("Student not found.")
    await PolicyService.require(
        session, actor, "education.student.write", company_id=student.company_id
    )

    existing = list(
        (
            await session.scalars(
                select(StudentDocument).where(StudentDocument.student_id == student.id)
            )
        ).all()
    )
    existing_types = {d.document_type for d in existing}
    added = 0
    for doc_type, title in STANDARD_ABROAD_DOCS:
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
