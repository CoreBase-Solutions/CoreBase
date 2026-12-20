"""Strict Pydantic schemas for the Education module (Academy + Study Abroad)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

StudentStage = Literal[
    "lead",
    "counselling",
    "active",
    "applied",
    "admitted",
    "visa",
    "enrolled",
    "graduated",
    "withdrawn",
]

ExamType = Literal[
    "ielts",
    "toefl",
    "sat",
    "yks_tyt",
    "yks_say",
    "yks_ea",
    "til_i",
    "gpa_100",
    "dim",
    "english_cefr",
    "mock_ielts",
    "other",
]

DocumentType = Literal[
    "passport",
    "transcript",
    "diploma",
    "exam",
    "language",
    "cv",
    "motivation",
    "recommendation",
    "financial",
    "visa",
    "contract",
    "other",
]

ApplicationState = Literal[
    "shortlisted",
    "preparing",
    "submitted",
    "conditional_offer",
    "offer",
    "visa",
    "enrolled",
    "rejected",
    "withdrawn",
]

CommissionStatus = Literal["pending", "eligible", "invoiced", "paid"]
CourseCategory = Literal["ielts", "software", "accounting", "language", "sat", "other"]
CohortStatus = Literal["planned", "active", "completed", "cancelled"]
EnrollmentStatus = Literal["active", "completed", "dropped", "frozen"]
AttendanceStatus = Literal["present", "absent", "late", "excused"]


def _opt_dec(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    dec = parse_exact_decimal(value)
    if dec < 0:
        raise ValueError("Value cannot be negative.")
    return format(dec, "f")


def _non_neg(value: str) -> str:
    dec = parse_exact_decimal(value)
    if dec < 0:
        raise ValueError("Value cannot be negative.")
    return format(dec, "f")


class StudentCreate(StrictInput):
    company_id: UUID
    party_id: UUID
    stage: StudentStage = "lead"
    date_of_birth: date | None = None
    nationality: str | None = Field(default="AZ", max_length=64)
    current_school: str | None = Field(default=None, max_length=200)
    qualification: str | None = Field(default=None, max_length=200)
    graduation_year: int | None = Field(default=None, ge=1950, le=2100)
    gpa: str | None = None
    gpa_scale: str | None = Field(default=None, max_length=32)
    target_intake: str | None = Field(default=None, max_length=64)
    preferred_subject: str | None = Field(default=None, max_length=150)
    advisor_name: str | None = Field(default=None, max_length=150)
    notes: str | None = Field(default=None, max_length=3000)

    @field_validator("gpa")
    @classmethod
    def _v_gpa(cls, v: str | None) -> str | None:
        return _opt_dec(v)


class StudentUpdate(StrictInput):
    version: int = Field(ge=1)
    stage: StudentStage | None = None
    current_school: str | None = Field(default=None, max_length=200)
    qualification: str | None = Field(default=None, max_length=200)
    graduation_year: int | None = Field(default=None, ge=1950, le=2100)
    gpa: str | None = None
    gpa_scale: str | None = Field(default=None, max_length=32)
    target_intake: str | None = Field(default=None, max_length=64)
    preferred_subject: str | None = Field(default=None, max_length=150)
    advisor_name: str | None = Field(default=None, max_length=150)
    notes: str | None = Field(default=None, max_length=3000)

    @field_validator("gpa")
    @classmethod
    def _v_gpa(cls, v: str | None) -> str | None:
        return _opt_dec(v)


class StudentScoreCreate(StrictInput):
    exam_type: ExamType
    score: str
    max_score: str | None = None
    reading: str | None = None
    listening: str | None = None
    writing: str | None = None
    speaking: str | None = None
    math: str | None = None
    exam_date: date | None = None
    valid_until: date | None = None
    certificate_number: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=300)

    @field_validator("score")
    @classmethod
    def _v_score(cls, v: str) -> str:
        return _non_neg(v)

    @field_validator("max_score", "reading", "listening", "writing", "speaking", "math")
    @classmethod
    def _v_sec(cls, v: str | None) -> str | None:
        return _opt_dec(v)


class StudentScoreOut(StrictOutput):
    id: UUID
    student_id: UUID
    exam_type: str
    score: Decimal
    max_score: Decimal | None
    reading: Decimal | None
    listening: Decimal | None
    writing: Decimal | None
    speaking: Decimal | None
    math: Decimal | None
    exam_date: date | None
    valid_until: date | None
    certificate_number: str | None
    notes: str | None
    created_at: datetime

    @field_serializer("score", "max_score", "reading", "listening", "writing", "speaking", "math")
    def _ser_opt(self, v: Decimal | None) -> str | None:
        return format(v, "f") if v is not None else None


class StudentDocumentCreate(StrictInput):
    document_type: DocumentType
    title: str = Field(min_length=1, max_length=200)
    issue_date: date | None = None
    expiry_date: date | None = None
    attachment_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class StudentDocumentVerify(StrictInput):
    verified: bool


class StudentDocumentAttach(StrictInput):
    attachment_id: UUID | None


class StudentDocumentOut(StrictOutput):
    id: UUID
    student_id: UUID
    document_type: str
    title: str
    issue_date: date | None
    expiry_date: date | None
    verified: bool
    verified_by: UUID | None
    verified_at: datetime | None
    attachment_id: UUID | None
    notes: str | None
    created_at: datetime


class StudentOut(StrictOutput):
    id: UUID
    company_id: UUID
    party_id: UUID
    reference: str
    stage: str
    date_of_birth: date | None
    nationality: str | None
    current_school: str | None
    qualification: str | None
    graduation_year: int | None
    gpa: Decimal | None
    gpa_scale: str | None
    target_intake: str | None
    preferred_subject: str | None
    advisor_name: str | None
    notes: str | None
    version: int
    created_at: datetime
    scores: list[StudentScoreOut] = Field(default_factory=list)
    documents: list[StudentDocumentOut] = Field(default_factory=list)

    @field_serializer("gpa")
    def _ser_gpa(self, v: Decimal | None) -> str | None:
        return format(v, "f") if v is not None else None


class ProgramRequirementItem(StrictInput):
    exam_type: ExamType
    minimum_score: str
    minimum_section_score: str | None = None
    alternative_group: str | None = Field(default=None, max_length=64)

    @field_validator("minimum_score")
    @classmethod
    def _v_min(cls, v: str) -> str:
        return _non_neg(v)

    @field_validator("minimum_section_score")
    @classmethod
    def _v_sec(cls, v: str | None) -> str | None:
        return _opt_dec(v)


class UniversityCreate(StrictInput):
    name: str = Field(min_length=1, max_length=200)
    country: str = Field(min_length=1, max_length=80)
    city: str | None = Field(default=None, max_length=100)
    website: str | None = Field(default=None, max_length=300)
    ranking_system: str = Field(default="QS World University Rankings", max_length=100)
    ranking_year: int | None = Field(default=2027, ge=2000, le=2100)
    ranking_position: int | None = Field(default=None, ge=1, le=5000)
    commission_rate_percent: str = "0"

    @field_validator("website")
    @classmethod
    def _v_website(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        cleaned = v.strip()
        if not cleaned.lower().startswith(("http://", "https://")):
            raise ValueError("Website URL must start with http:// or https://.")
        return cleaned

    @field_validator("commission_rate_percent")
    @classmethod
    def _v_comm(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0 or dec > 100:
            raise ValueError("Commission rate must be between 0 and 100.")
        return format(dec, "f")


class UniversityOut(StrictOutput):
    id: UUID
    name: str
    country: str
    city: str | None
    website: str | None
    ranking_system: str
    ranking_year: int | None
    ranking_position: int | None
    commission_rate_percent: Decimal
    is_active: bool
    created_at: datetime

    @field_serializer("commission_rate_percent")
    def _ser_comm(self, v: Decimal) -> str:
        return format(v, "f")


class ProgramCreate(StrictInput):
    university_id: UUID
    name: str = Field(min_length=1, max_length=200)
    degree_level: Literal["bachelor", "master", "foundation", "language", "other"] = "bachelor"
    study_language: str = Field(default="English", max_length=64)
    academic_year: str = Field(default="2026/2027", max_length=32)
    tuition_min: str = "0"
    tuition_max: str = "0"
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    living_month_min: str = "0"
    living_month_max: str = "0"
    admission_criteria: str | None = Field(default=None, max_length=3000)
    source_url: str | None = Field(default=None, max_length=400)
    requirements: list[ProgramRequirementItem] = Field(default_factory=list)

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("tuition_min", "tuition_max", "living_month_min", "living_month_max")
    @classmethod
    def _v_amt(cls, v: str) -> str:
        return _non_neg(v)


class ProgramOut(StrictOutput):
    id: UUID
    university_id: UUID
    name: str
    degree_level: str
    study_language: str
    academic_year: str
    tuition_min: Decimal
    tuition_max: Decimal
    currency: str
    living_month_min: Decimal
    living_month_max: Decimal
    admission_criteria: str | None
    source_url: str | None
    requirements_json: list[dict[str, object]]
    is_active: bool
    created_at: datetime

    @field_serializer("tuition_min", "tuition_max", "living_month_min", "living_month_max")
    def _ser_amt(self, v: Decimal) -> str:
        return format(v, "f")


class ApplicationCreate(StrictInput):
    company_id: UUID
    student_id: UUID
    program_id: UUID
    intake: str | None = Field(default=None, max_length=64)
    deadline: date | None = None
    service_fee: str = "0"
    commission_amount: str = "0"
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("service_fee", "commission_amount")
    @classmethod
    def _v_fee(cls, v: str) -> str:
        return _non_neg(v)


class ApplicationUpdate(StrictInput):
    version: int = Field(ge=1)
    state: ApplicationState | None = None
    manual_requirements_confirmed: bool | None = None
    commission_status: CommissionStatus | None = None
    service_fee: str | None = None
    commission_amount: str | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("service_fee", "commission_amount")
    @classmethod
    def _v_fee(cls, v: str | None) -> str | None:
        return _opt_dec(v)


class ApplicationOut(StrictOutput):
    id: UUID
    company_id: UUID
    student_id: UUID
    program_id: UUID
    state: str
    intake: str | None
    deadline: date | None
    manual_requirements_confirmed: bool
    fit_percent: Decimal
    fit_status: str
    fit_detail: str | None
    service_fee: Decimal
    commission_amount: Decimal
    currency: str
    commission_status: str
    invoice_id: UUID | None
    commission_invoice_id: UUID | None = None
    notes: str | None
    version: int
    created_at: datetime

    @field_serializer("fit_percent", "service_fee", "commission_amount")
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class CourseCreate(StrictInput):
    company_id: UUID
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    category: CourseCategory = "other"
    duration_weeks: int = Field(default=12, ge=1, le=260)
    tuition_fee: str = "0"
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    installments_count: int = Field(default=1, ge=1, le=36)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("tuition_fee")
    @classmethod
    def _v_fee(cls, v: str) -> str:
        return _non_neg(v)


class CourseOut(StrictOutput):
    id: UUID
    company_id: UUID
    code: str
    name: str
    category: str
    duration_weeks: int
    tuition_fee: Decimal
    currency: str
    installments_count: int
    description: str | None
    is_active: bool
    created_at: datetime

    @field_serializer("tuition_fee")
    def _ser_fee(self, v: Decimal) -> str:
        return format(v, "f")


class CohortCreate(StrictInput):
    company_id: UUID
    course_id: UUID
    code: str = Field(min_length=1, max_length=48)
    name: str = Field(min_length=1, max_length=200)
    instructor_name: str | None = Field(default=None, max_length=150)
    room: str | None = Field(default=None, max_length=64)
    schedule_text: str | None = Field(default=None, max_length=160)
    start_date: date | None = None
    end_date: date | None = None
    capacity: int = Field(default=15, ge=1, le=500)


class CohortOut(StrictOutput):
    id: UUID
    company_id: UUID
    course_id: UUID
    code: str
    name: str
    instructor_name: str | None
    room: str | None
    schedule_text: str | None
    start_date: date | None
    end_date: date | None
    capacity: int
    status: str
    enrolled_count: int = 0
    created_at: datetime


class EnrollmentCreate(StrictInput):
    cohort_id: UUID
    student_id: UUID
    enrolled_date: date | None = None
    agreed_fee: str | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("agreed_fee")
    @classmethod
    def _v_fee(cls, v: str | None) -> str | None:
        return _opt_dec(v)


class EnrollmentOut(StrictOutput):
    id: UUID
    company_id: UUID
    cohort_id: UUID
    student_id: UUID
    enrolled_date: date
    agreed_fee: Decimal
    currency: str
    status: str
    invoice_id: UUID | None
    notes: str | None
    created_at: datetime

    @field_serializer("agreed_fee")
    def _ser_fee(self, v: Decimal) -> str:
        return format(v, "f")


class AttendanceMarkItem(StrictInput):
    student_id: UUID
    status: AttendanceStatus = "present"
    note: str | None = Field(default=None, max_length=200)


class AttendanceBatchRequest(StrictInput):
    session_date: date
    entries: list[AttendanceMarkItem] = Field(min_length=1, max_length=200)


class AttendanceOut(StrictOutput):
    id: UUID
    cohort_id: UUID
    student_id: UUID
    session_date: date
    status: str
    note: str | None
    created_at: datetime
