"""Add attachment_id to edu_student_documents for per-student Document Vault."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261220_0008"
down_revision = "20261220_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "edu_student_documents",
        sa.Column("attachment_id", postgresql.UUID(as_uuid=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("edu_student_documents", "attachment_id")
