"""Education SQLAlchemy models (forced PostgreSQL RLS, tenant-scoped FKs)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from corebase.core.db import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Student(Base):
    __tablename__ = "edu_students"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_edu_students_tenant_id"),
        UniqueConstraint("tenant_id", "party_id", name="uq_edu_students_party"),
        UniqueConstraint("tenant_id", "company_id", "reference", name="uq_edu_students_ref"),
        CheckConstraint(
            "stage IN ('lead','counselling','active','applied','admitted',"
            "'visa','enrolled','graduated','withdrawn')",
            name="ck_edu_students_stage",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_edu_students_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_edu_students_party",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    party_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    reference: Mapped[str] = mapped_column(String(48), nullable=False)
    stage: Mapped[str] = mapped_column(String(24), nullable=False, default="lead")
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    nationality: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_school: Mapped[str | None] = mapped_column(String(200), nullable=True)
    qualification: Mapped[str | None] = mapped_column(String(200), nullable=True)
    graduation_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gpa: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    gpa_scale: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_intake: Mapped[str | None] = mapped_column(String(64), nullable=True)
    preferred_subject: Mapped[str | None] = mapped_column(String(150), nullable=True)
    advisor_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StudentScore(Base):
    __tablename__ = "edu_student_scores"
    __table_args__ = (
        CheckConstraint("score >= 0", name="ck_edu_score_non_neg"),
        ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["edu_students.tenant_id", "edu_students.id"],
            name="fk_edu_scores_student",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    exam_type: Mapped[str] = mapped_column(String(32), nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    max_score: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    reading: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    listening: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    writing: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    speaking: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    math: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    exam_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    certificate_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StudentDocument(Base):
    __tablename__ = "edu_student_documents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["edu_students.tenant_id", "edu_students.id"],
            name="fk_edu_docs_student",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attachment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class University(Base):
    __tablename__ = "edu_universities"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_edu_universities_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_edu_universities_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    country: Mapped[str] = mapped_column(String(80), nullable=False)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    website: Mapped[str | None] = mapped_column(String(300), nullable=True)
    ranking_system: Mapped[str] = mapped_column(
        String(100), nullable=False, default="QS World University Rankings"
    )
    ranking_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ranking_position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    commission_rate_percent: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class UniversityProgram(Base):
    __tablename__ = "edu_university_programs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_edu_programs_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "university_id"],
            ["edu_universities.tenant_id", "edu_universities.id"],
            name="fk_edu_programs_univ",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    university_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    degree_level: Mapped[str] = mapped_column(String(24), nullable=False, default="bachelor")
    study_language: Mapped[str] = mapped_column(String(64), nullable=False, default="English")
    academic_year: Mapped[str] = mapped_column(String(32), nullable=False, default="2026/2027")
    tuition_min: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    tuition_max: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    living_month_min: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    living_month_max: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    admission_criteria: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(400), nullable=True)
    requirements_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StudyApplication(Base):
    __tablename__ = "edu_applications"
    __table_args__ = (
        CheckConstraint(
            "state IN ('shortlisted','preparing','submitted','conditional_offer',"
            "'offer','visa','enrolled','rejected','withdrawn')",
            name="ck_edu_app_state",
        ),
        CheckConstraint(
            "fit_status IN ('not_run','incomplete','below','fit')",
            name="ck_edu_app_fit_status",
        ),
        CheckConstraint(
            "commission_status IN ('pending','eligible','invoiced','paid')",
            name="ck_edu_app_comm_status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_edu_apps_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["edu_students.tenant_id", "edu_students.id"],
            name="fk_edu_apps_student",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "program_id"],
            ["edu_university_programs.tenant_id", "edu_university_programs.id"],
            name="fk_edu_apps_program",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    program_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="shortlisted")
    intake: Mapped[str | None] = mapped_column(String(64), nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    manual_requirements_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    fit_percent: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    fit_status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_run")
    fit_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    service_fee: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    commission_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AZN")
    commission_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    commission_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Course(Base):
    __tablename__ = "edu_courses"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_edu_courses_tenant_id"),
        UniqueConstraint("tenant_id", "company_id", "code", name="uq_edu_courses_code"),
        CheckConstraint("tuition_fee >= 0", name="ck_edu_course_fee"),
        CheckConstraint("installments_count >= 1", name="ck_edu_course_installments"),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_edu_courses_company",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    duration_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=12)
    tuition_fee: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AZN")
    installments_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Cohort(Base):
    __tablename__ = "edu_cohorts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_edu_cohorts_tenant_id"),
        UniqueConstraint("tenant_id", "company_id", "code", name="uq_edu_cohorts_code"),
        CheckConstraint(
            "status IN ('planned','active','completed','cancelled')",
            name="ck_edu_cohort_status",
        ),
        CheckConstraint("capacity >= 1", name="ck_edu_cohort_capacity"),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_edu_cohorts_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "course_id"],
            ["edu_courses.tenant_id", "edu_courses.id"],
            name="fk_edu_cohorts_course",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    course_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    code: Mapped[str] = mapped_column(String(48), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    instructor_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    room: Mapped[str | None] = mapped_column(String(64), nullable=True)
    schedule_text: Mapped[str | None] = mapped_column(String(160), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Enrollment(Base):
    __tablename__ = "edu_enrollments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "cohort_id", "student_id", name="uq_edu_enroll_pair"),
        CheckConstraint(
            "status IN ('active','completed','dropped','frozen')",
            name="ck_edu_enroll_status",
        ),
        CheckConstraint("agreed_fee >= 0", name="ck_edu_enroll_fee"),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_edu_enroll_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "cohort_id"],
            ["edu_cohorts.tenant_id", "edu_cohorts.id"],
            name="fk_edu_enroll_cohort",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["edu_students.tenant_id", "edu_students.id"],
            name="fk_edu_enroll_student",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    cohort_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    enrolled_date: Mapped[date] = mapped_column(Date, nullable=False)
    agreed_fee: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AZN")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Attendance(Base):
    __tablename__ = "edu_attendance"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "cohort_id", "student_id", "session_date", name="uq_edu_attendance_day"
        ),
        CheckConstraint(
            "status IN ('present','absent','late','excused')",
            name="ck_edu_attendance_status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "cohort_id"],
            ["edu_cohorts.tenant_id", "edu_cohorts.id"],
            name="fk_edu_att_cohort",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["edu_students.tenant_id", "edu_students.id"],
            name="fk_edu_att_student",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    cohort_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="present")
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
