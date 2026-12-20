"""Phase 7 Education module schema (Courses, Cohorts, Attendance, Study Abroad & Commissions).

Revision ID: 20261220_0007
Revises: 20261130_0006
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261220_0007"
down_revision: str | Sequence[str] | None = "20261130_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NUMERIC_MONEY = sa.Numeric(20, 6)

EDU_TENANT_TABLES: tuple[str, ...] = (
    "edu_students",
    "edu_student_scores",
    "edu_student_documents",
    "edu_universities",
    "edu_university_programs",
    "edu_applications",
    "edu_courses",
    "edu_cohorts",
    "edu_enrollments",
    "edu_attendance",
)

EDU_PERMISSIONS: tuple[tuple[str, str, str], ...] = (
    (
        "education.student.read",
        "education",
        "View student profiles, scores, and document checklists",
    ),
    (
        "education.student.write",
        "education",
        "Manage student profiles, scores, and verify documents",
    ),
    ("education.course.read", "education", "View courses, cohorts, enrollments, and attendance"),
    ("education.course.write", "education", "Manage courses, cohorts, enrollments, and attendance"),
    ("education.abroad.read", "education", "View partner universities, programs, and applications"),
    ("education.abroad.write", "education", "Manage universities, applications, and fit estimates"),
)


def _enable_forced_rls(table_name: str) -> None:
    op.execute(f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY;')
    op.execute(f'ALTER TABLE "{table_name}" FORCE ROW LEVEL SECURITY;')
    op.execute(
        f"""
        CREATE POLICY tenant_isolation_{table_name} ON "{table_name}"
        USING (
            NULLIF(current_setting('app.tenant_id', true), '') IS NOT NULL
            AND tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
        )
        WITH CHECK (
            NULLIF(current_setting('app.tenant_id', true), '') IS NOT NULL
            AND tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
        );
        """
    )


def upgrade() -> None:
    op.create_table(
        "edu_students",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reference", sa.String(48), nullable=False),
        sa.Column("stage", sa.String(24), nullable=False, server_default="lead"),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("nationality", sa.String(64), nullable=True),
        sa.Column("current_school", sa.String(200), nullable=True),
        sa.Column("qualification", sa.String(200), nullable=True),
        sa.Column("graduation_year", sa.Integer(), nullable=True),
        sa.Column("gpa", NUMERIC_MONEY, nullable=True),
        sa.Column("gpa_scale", sa.String(32), nullable=True),
        sa.Column("target_intake", sa.String(64), nullable=True),
        sa.Column("preferred_subject", sa.String(150), nullable=True),
        sa.Column("advisor_name", sa.String(150), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_edu_students_tenant_id"),
        sa.UniqueConstraint("tenant_id", "party_id", name="uq_edu_students_party"),
        sa.UniqueConstraint("tenant_id", "company_id", "reference", name="uq_edu_students_ref"),
        sa.CheckConstraint(
            "stage IN ('lead','counselling','active','applied','admitted',"
            "'visa','enrolled','graduated','withdrawn')",
            name="ck_edu_students_stage",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_edu_students_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_edu_students_party",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "edu_student_scores",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exam_type", sa.String(32), nullable=False),
        sa.Column("score", NUMERIC_MONEY, nullable=False),
        sa.Column("max_score", NUMERIC_MONEY, nullable=True),
        sa.Column("reading", NUMERIC_MONEY, nullable=True),
        sa.Column("listening", NUMERIC_MONEY, nullable=True),
        sa.Column("writing", NUMERIC_MONEY, nullable=True),
        sa.Column("speaking", NUMERIC_MONEY, nullable=True),
        sa.Column("math", NUMERIC_MONEY, nullable=True),
        sa.Column("exam_date", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("certificate_number", sa.String(100), nullable=True),
        sa.Column("notes", sa.String(300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("score >= 0", name="ck_edu_score_non_neg"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["edu_students.tenant_id", "edu_students.id"],
            name="fk_edu_scores_student",
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "edu_student_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_type", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("verified_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["edu_students.tenant_id", "edu_students.id"],
            name="fk_edu_docs_student",
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "edu_universities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("country", sa.String(80), nullable=False),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("website", sa.String(300), nullable=True),
        sa.Column(
            "ranking_system",
            sa.String(100),
            nullable=False,
            server_default="QS World University Rankings",
        ),
        sa.Column("ranking_year", sa.Integer(), nullable=True),
        sa.Column("ranking_position", sa.Integer(), nullable=True),
        sa.Column("commission_rate_percent", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_edu_universities_tenant_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_edu_universities_name"),
    )

    op.create_table(
        "edu_university_programs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("university_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("degree_level", sa.String(24), nullable=False, server_default="bachelor"),
        sa.Column("study_language", sa.String(64), nullable=False, server_default="English"),
        sa.Column("academic_year", sa.String(32), nullable=False, server_default="2026/2027"),
        sa.Column("tuition_min", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("tuition_max", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="EUR"),
        sa.Column("living_month_min", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("living_month_max", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("admission_criteria", sa.Text(), nullable=True),
        sa.Column("source_url", sa.String(400), nullable=True),
        sa.Column(
            "requirements_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_edu_programs_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "university_id"],
            ["edu_universities.tenant_id", "edu_universities.id"],
            name="fk_edu_programs_univ",
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "edu_applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("program_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("state", sa.String(24), nullable=False, server_default="shortlisted"),
        sa.Column("intake", sa.String(64), nullable=True),
        sa.Column("deadline", sa.Date(), nullable=True),
        sa.Column(
            "manual_requirements_confirmed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("fit_percent", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("fit_status", sa.String(24), nullable=False, server_default="not_run"),
        sa.Column("fit_detail", sa.Text(), nullable=True),
        sa.Column("service_fee", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("commission_amount", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("commission_status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "state IN ('shortlisted','preparing','submitted','conditional_offer',"
            "'offer','visa','enrolled','rejected','withdrawn')",
            name="ck_edu_app_state",
        ),
        sa.CheckConstraint(
            "fit_status IN ('not_run','incomplete','below','fit')",
            name="ck_edu_app_fit_status",
        ),
        sa.CheckConstraint(
            "commission_status IN ('pending','eligible','invoiced','paid')",
            name="ck_edu_app_comm_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_edu_apps_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["edu_students.tenant_id", "edu_students.id"],
            name="fk_edu_apps_student",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "program_id"],
            ["edu_university_programs.tenant_id", "edu_university_programs.id"],
            name="fk_edu_apps_program",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "edu_courses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category", sa.String(32), nullable=False, server_default="other"),
        sa.Column("duration_weeks", sa.Integer(), nullable=False, server_default="12"),
        sa.Column("tuition_fee", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("installments_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_edu_courses_tenant_id"),
        sa.UniqueConstraint("tenant_id", "company_id", "code", name="uq_edu_courses_code"),
        sa.CheckConstraint("tuition_fee >= 0", name="ck_edu_course_fee"),
        sa.CheckConstraint("installments_count >= 1", name="ck_edu_course_installments"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_edu_courses_company",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "edu_cohorts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("course_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(48), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("instructor_name", sa.String(150), nullable=True),
        sa.Column("room", sa.String(64), nullable=True),
        sa.Column("schedule_text", sa.String(160), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_edu_cohorts_tenant_id"),
        sa.UniqueConstraint("tenant_id", "company_id", "code", name="uq_edu_cohorts_code"),
        sa.CheckConstraint(
            "status IN ('planned','active','completed','cancelled')",
            name="ck_edu_cohort_status",
        ),
        sa.CheckConstraint("capacity >= 1", name="ck_edu_cohort_capacity"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_edu_cohorts_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "course_id"],
            ["edu_courses.tenant_id", "edu_courses.id"],
            name="fk_edu_cohorts_course",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "edu_enrollments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cohort_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("enrolled_date", sa.Date(), nullable=False),
        sa.Column("agreed_fee", NUMERIC_MONEY, nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AZN"),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("tenant_id", "cohort_id", "student_id", name="uq_edu_enroll_pair"),
        sa.CheckConstraint(
            "status IN ('active','completed','dropped','frozen')",
            name="ck_edu_enroll_status",
        ),
        sa.CheckConstraint("agreed_fee >= 0", name="ck_edu_enroll_fee"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_edu_enroll_company",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "cohort_id"],
            ["edu_cohorts.tenant_id", "edu_cohorts.id"],
            name="fk_edu_enroll_cohort",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["edu_students.tenant_id", "edu_students.id"],
            name="fk_edu_enroll_student",
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "edu_attendance",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("cohort_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="present"),
        sa.Column("note", sa.String(200), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "tenant_id", "cohort_id", "student_id", "session_date", name="uq_edu_attendance_day"
        ),
        sa.CheckConstraint(
            "status IN ('present','absent','late','excused')",
            name="ck_edu_attendance_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "cohort_id"],
            ["edu_cohorts.tenant_id", "edu_cohorts.id"],
            name="fk_edu_att_cohort",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["edu_students.tenant_id", "edu_students.id"],
            name="fk_edu_att_student",
            ondelete="CASCADE",
        ),
    )

    permissions_table = sa.table(
        "permissions",
        sa.column("key", sa.String),
        sa.column("module", sa.String),
        sa.column("description", sa.String),
    )
    op.bulk_insert(
        permissions_table,
        [{"key": k, "module": m, "description": d} for k, m, d in EDU_PERMISSIONS],
    )

    for table_name in EDU_TENANT_TABLES:
        _enable_forced_rls(table_name)
        op.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE "{table_name}" TO corebase_app;')


def downgrade() -> None:
    keys = ", ".join(f"'{k}'" for k, _, _ in EDU_PERMISSIONS)
    op.execute(f"DELETE FROM permissions WHERE key IN ({keys});")
    for table_name in reversed(EDU_TENANT_TABLES):
        op.drop_table(table_name)
