"""Education Study Abroad service: partner universities, programs, applications & fit."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError, ValidationError
from corebase.core.models import Company
from corebase.core.money import MONEY_SCALE, parse_exact_decimal
from corebase.core.policy import Actor, PolicyService
from corebase.core.query import clamp_pagination, escape_like
from corebase.modules.education.models import (
    Student,
    StudentScore,
    StudyApplication,
    University,
    UniversityProgram,
)
from corebase.modules.education.schemas import (
    ApplicationCreate,
    ApplicationUpdate,
    ProgramCreate,
    UniversityCreate,
)
from corebase.modules.education.seed_data import SAMPLE_UNIVERSITIES

_TWO_DP = Decimal("0.01")


def _quantize_req(val: str) -> Decimal:
    return parse_exact_decimal(val).quantize(MONEY_SCALE)


async def list_universities(
    session: AsyncSession,
    actor: Actor,
    *,
    country: str | None = None,
    search: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[University]:
    await PolicyService.require(session, actor, "education.abroad.read")
    limit, offset = clamp_pagination(limit, offset, max_limit=200)
    filters: list[ColumnElement[bool]] = []
    if country and country.strip():
        filters.append(University.country.ilike(f"%{escape_like(country.strip())}%", escape="\\"))
    if search and search.strip():
        pat = f"%{escape_like(search.strip())}%"
        filters.append(
            University.name.ilike(pat, escape="\\") | University.city.ilike(pat, escape="\\")
        )
    return list(
        (
            await session.scalars(
                select(University)
                .where(*filters)
                .order_by(University.ranking_position.asc().nulls_last(), University.name.asc())
                .limit(limit)
                .offset(offset)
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

    for item in SAMPLE_UNIVERSITIES:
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
    limit: int = 200,
    offset: int = 0,
) -> list[UniversityProgram]:
    await PolicyService.require(session, actor, "education.abroad.read")
    limit, offset = clamp_pagination(limit, offset, max_limit=200)
    filters: list[ColumnElement[bool]] = []
    if university_id is not None:
        filters.append(UniversityProgram.university_id == university_id)
    if degree_level:
        filters.append(UniversityProgram.degree_level == degree_level)
    return list(
        (
            await session.scalars(
                select(UniversityProgram)
                .where(*filters)
                .order_by(UniversityProgram.name.asc())
                .limit(limit)
                .offset(offset)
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


async def list_applications(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    state: str | None = None,
    student_id: UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[StudyApplication], int]:
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "education.abroad.read", company_id=company_id
    )
    limit, offset = clamp_pagination(limit, offset)

    filters: list[ColumnElement[bool]] = []
    if allowed_companies is not None:
        filters.append(StudyApplication.company_id.in_(allowed_companies))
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
    app = await session.get(StudyApplication, application_id)
    if app is None:
        await PolicyService.require(session, actor, "education.abroad.read")
        raise NotFoundError("Study application not found.")
    await PolicyService.require(session, actor, "education.abroad.read", company_id=app.company_id)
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
    if student.company_id != data.company_id:
        raise ValidationError("Student belongs to a different company.")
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
    company_id = await session.scalar(
        select(StudyApplication.company_id).where(StudyApplication.id == application_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "education.abroad.write")
        raise NotFoundError("Study application not found.")
    await PolicyService.require(session, actor, "education.abroad.write", company_id=company_id)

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
    if "notes" in data.model_fields_set:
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
    company_id = await session.scalar(
        select(StudyApplication.company_id).where(StudyApplication.id == application_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "education.abroad.write")
        raise NotFoundError("Study application not found.")
    await PolicyService.require(session, actor, "education.abroad.write", company_id=company_id)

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

    today = datetime.now(UTC).date()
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
    company_id = await session.scalar(
        select(StudyApplication.company_id).where(StudyApplication.id == application_id)
    )
    if company_id is None:
        await PolicyService.require(session, actor, "education.abroad.write")
        raise NotFoundError("Study application not found.")
    await PolicyService.require(session, actor, "education.abroad.write", company_id=company_id)

    app = await session.scalar(
        select(StudyApplication).where(StudyApplication.id == application_id).with_for_update()
    )
    if app is None:
        raise NotFoundError("Study application not found.")
    if is_commission:
        app.commission_invoice_id = invoice_id
        if app.commission_status in ("pending", "eligible"):
            app.commission_status = "invoiced"
    else:
        app.invoice_id = invoice_id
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
