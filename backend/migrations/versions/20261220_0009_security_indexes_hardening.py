"""Security hardening, trigger fix, least-privilege grants, and Phase 7 indexes.

Revision ID: 20261220_0009
Revises: 20261220_0008
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261220_0009"
down_revision: str | Sequence[str] | None = "20261220_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Fix accounting trigger so draft DELETE returns OLD (posted entries remain immutable)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION acct_prevent_posted_entry_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF OLD.status = 'posted' THEN
                RAISE EXCEPTION
                    'Posted accounting journal entries are immutable; create a reversal instead.';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    # 2. Require non-null posted_by on every posted journal entry; keep four-eyes on non-reversals
    op.drop_constraint("ck_acct_je_distinct_poster", "acct_journal_entries", type_="check")
    op.create_check_constraint(
        "ck_acct_je_distinct_poster",
        "acct_journal_entries",
        "posted_by IS NULL OR posted_by <> created_by OR reversed_entry_id IS NOT NULL",
    )
    op.create_check_constraint(
        "ck_acct_je_posted_has_poster",
        "acct_journal_entries",
        "status <> 'posted' OR posted_by IS NOT NULL",
    )

    # 3. Least-privilege revocations on global tenants table & immutability trigger on
    #    append-only inventory_documents (preserves SELECT ... FOR UPDATE locking)
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'corebase_app') THEN
                REVOKE UPDATE, DELETE ON TABLE tenants FROM corebase_app;
            END IF;
        END
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION inv_prevent_document_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'Inventory documents are append-only; create a reversal instead.';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_inv_documents_immutable
        BEFORE UPDATE OR DELETE ON inventory_documents
        FOR EACH ROW EXECUTE FUNCTION inv_prevent_document_mutation();
        """
    )

    # 4. Separate commission_invoice_id on edu_applications so service fee & commission links
    #    do not overwrite each other
    op.add_column(
        "edu_applications",
        sa.Column("commission_invoice_id", postgresql.UUID(as_uuid=True), nullable=True),
    )

    # 5. Foreign key from edu_student_documents.attachment_id -> core_attachments.id
    op.create_foreign_key(
        "fk_edu_student_docs_attachment",
        "edu_student_documents",
        "core_attachments",
        ["attachment_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # 6. Phase 7 secondary indexes across all 10 edu_* tables
    op.create_index(
        "ix_edu_students_tenant_company_stage",
        "edu_students",
        ["tenant_id", "company_id", "stage"],
    )
    op.create_index(
        "ix_edu_student_scores_tenant_student",
        "edu_student_scores",
        ["tenant_id", "student_id"],
    )
    op.create_index(
        "ix_edu_student_docs_tenant_student",
        "edu_student_documents",
        ["tenant_id", "student_id"],
    )
    op.create_index(
        "ix_edu_student_docs_attachment",
        "edu_student_documents",
        ["attachment_id"],
    )
    op.create_index(
        "ix_edu_universities_tenant_country",
        "edu_universities",
        ["tenant_id", "country"],
    )
    op.create_index(
        "ix_edu_programs_tenant_uni",
        "edu_university_programs",
        ["tenant_id", "university_id"],
    )
    op.create_index(
        "ix_edu_apps_tenant_student",
        "edu_applications",
        ["tenant_id", "student_id"],
    )
    op.create_index(
        "ix_edu_apps_tenant_company_state",
        "edu_applications",
        ["tenant_id", "company_id", "state"],
    )
    op.create_index(
        "ix_edu_apps_tenant_program",
        "edu_applications",
        ["tenant_id", "program_id"],
    )
    op.create_index(
        "ix_edu_courses_tenant_company_cat",
        "edu_courses",
        ["tenant_id", "company_id", "category"],
    )
    op.create_index(
        "ix_edu_cohorts_tenant_course_status",
        "edu_cohorts",
        ["tenant_id", "course_id", "status"],
    )
    op.create_index(
        "ix_edu_enrollments_tenant_student",
        "edu_enrollments",
        ["tenant_id", "student_id"],
    )
    op.create_index(
        "ix_edu_enrollments_tenant_cohort",
        "edu_enrollments",
        ["tenant_id", "cohort_id"],
    )
    op.create_index(
        "ix_edu_attendance_tenant_cohort_date",
        "edu_attendance",
        ["tenant_id", "cohort_id", "session_date"],
    )

    # 7. Numeric bounds CHECK constraints on Phase 7 Education tables
    op.create_check_constraint(
        "ck_edu_uni_comm_rate",
        "edu_universities",
        "commission_rate_percent >= 0 AND commission_rate_percent <= 100",
    )
    op.create_check_constraint(
        "ck_edu_prog_amounts",
        "edu_university_programs",
        "tuition_min >= 0 AND tuition_max >= 0 AND living_month_min >= 0 AND living_month_max >= 0",
    )
    op.create_check_constraint(
        "ck_edu_app_amounts",
        "edu_applications",
        "service_fee >= 0 AND commission_amount >= 0 AND fit_percent >= 0 AND fit_percent <= 100",
    )
    op.create_check_constraint(
        "ck_edu_course_duration",
        "edu_courses",
        "duration_weeks > 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_edu_course_duration", "edu_courses", type_="check")
    op.drop_constraint("ck_edu_app_amounts", "edu_applications", type_="check")
    op.drop_constraint("ck_edu_prog_amounts", "edu_university_programs", type_="check")
    op.drop_constraint("ck_edu_uni_comm_rate", "edu_universities", type_="check")

    op.drop_index("ix_edu_attendance_tenant_cohort_date", table_name="edu_attendance")
    op.drop_index("ix_edu_enrollments_tenant_cohort", table_name="edu_enrollments")
    op.drop_index("ix_edu_enrollments_tenant_student", table_name="edu_enrollments")
    op.drop_index("ix_edu_cohorts_tenant_course_status", table_name="edu_cohorts")
    op.drop_index("ix_edu_courses_tenant_company_cat", table_name="edu_courses")
    op.drop_index("ix_edu_apps_tenant_program", table_name="edu_applications")
    op.drop_index("ix_edu_apps_tenant_company_state", table_name="edu_applications")
    op.drop_index("ix_edu_apps_tenant_student", table_name="edu_applications")
    op.drop_index("ix_edu_programs_tenant_uni", table_name="edu_university_programs")
    op.drop_index("ix_edu_universities_tenant_country", table_name="edu_universities")
    op.drop_index("ix_edu_student_docs_attachment", table_name="edu_student_documents")
    op.drop_index("ix_edu_student_docs_tenant_student", table_name="edu_student_documents")
    op.drop_index("ix_edu_student_scores_tenant_student", table_name="edu_student_scores")
    op.drop_index("ix_edu_students_tenant_company_stage", table_name="edu_students")

    op.drop_constraint(
        "fk_edu_student_docs_attachment", "edu_student_documents", type_="foreignkey"
    )
    op.drop_column("edu_applications", "commission_invoice_id")

    op.execute("DROP TRIGGER IF EXISTS trg_inv_documents_immutable ON inventory_documents;")
    op.execute("DROP FUNCTION IF EXISTS inv_prevent_document_mutation();")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'corebase_app') THEN
                GRANT UPDATE, DELETE ON TABLE tenants TO corebase_app;
            END IF;
        END
        $$;
        """
    )

    op.drop_constraint("ck_acct_je_posted_has_poster", "acct_journal_entries", type_="check")
    op.drop_constraint("ck_acct_je_distinct_poster", "acct_journal_entries", type_="check")
    op.create_check_constraint(
        "ck_acct_je_distinct_poster",
        "acct_journal_entries",
        "posted_by IS NULL OR posted_by <> created_by",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION acct_prevent_posted_entry_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF OLD.status = 'posted' THEN
                RAISE EXCEPTION
                    'Posted accounting journal entries are immutable; create a reversal instead.';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
