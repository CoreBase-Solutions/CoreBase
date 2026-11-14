"""CRM ORM models — Phase 3 tables (§30 "2 — CRM"; ADR-0019/0020/0021).

Tenant model (ADR-0020 §2 — every row belongs to exactly one tenant):

===================  ======================================================
Table                Row owner / lifecycle / integrity
===================  ======================================================
crm_contacts         tenant-scoped; deactivate-only; composite FK to
                     parties (Foundation identity) and to users (owner)
crm_leads            tenant-scoped; open/qualified/disqualified lifecycle;
                     composite FK to parties; optional owner → users
crm_deals            tenant-scoped; open/won/lost lifecycle; composite FKs
                     to parties + leads; optional owner → users;
                     expected_value NUMERIC(20,6) + ISO currency (display
                     data — NOT pricing; Sales owns pricing in §30)
crm_activities       tenant-scoped; subject-typed via CHECK + dual
                     composite FKs (deal | contact | lead) — the bounded
                     polymorphic pattern ADR-0020 §5 allows, never open
===================  ======================================================

Cross-tenant references are structurally impossible: every child reference
is a COMPOSITE foreign key (parent_id, tenant_id) → parent (id, tenant_id),
exactly the ADR-0020 convention migration 0006 established. RLS (migration
0007) is the access boundary; these composite FKs are the integrity
boundary — the two layers are independent.
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from corebase_core import Base

#: All Phase 3 temporal columns use timestamptz (ARCHITECTURE §19.1).
TZDateTime = DateTime(timezone=True)


def _pk() -> Mapped[UUID]:
    return mapped_column(Uuid(), primary_key=True, default=uuid4)


def _tenant() -> Mapped[UUID]:
    return mapped_column(Uuid(), nullable=False, index=True)


def _created() -> Mapped[datetime]:
    return mapped_column(TZDateTime, nullable=False, server_default="now()")


class CrmContact(Base):
    """A contact person anchored to a Foundation Party (identity, not role).

    A contact is a person Party that a company talks to, optionally scoped
    to an account (organization Party). Party remains identity (ADR-0021):
    the contact row is the CRM projection, never a Party subtype.
    """

    __tablename__ = "crm_contacts"
    __table_args__ = (
        CheckConstraint(
            "deactivated_at IS NULL OR deactivated_at >= created_at",
            name="ck_crm_contacts_deactivate_after_create",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_crm_contacts_id_tenant"),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_crm_contacts_party",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_crm_contacts_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    #: Owning user (nullable = unassigned); composite FK keeps it tenant-safe.
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    display_name: Mapped[str] = mapped_column(String(300), nullable=False)
    #: Organization party this contact belongs to (account), if any.
    account_party_id: Mapped[UUID | None] = mapped_column(Uuid())
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class CrmLead(Base):
    """A raw prospect; qualification creates a Party + Contact (ADR-0021 §6).

    Lifecycle is explicit and one-way: open → qualified | disqualified.
    Qualification is recorded on the row (party_id/contact_id + timestamp);
    conversion never deletes the lead (lifecycle, never deletion).
    """

    __tablename__ = "crm_leads"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'qualified', 'disqualified')",
            name="ck_crm_leads_status",
        ),
        CheckConstraint(
            "(status = 'open') = (qualified_at IS NULL AND disqualified_at IS NULL)",
            name="ck_crm_leads_status_timestamps",
        ),
        CheckConstraint(
            "qualified_at IS NULL OR disqualified_at IS NULL",
            name="ck_crm_leads_terminal_exclusive",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_crm_leads_id_tenant"),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_crm_leads_party",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["contact_id", "tenant_id"],
            ["crm_contacts.id", "crm_contacts.tenant_id"],
            name="fk_crm_leads_contact",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_crm_leads_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    display_name: Mapped[str] = mapped_column(String(300), nullable=False)
    source: Mapped[str | None] = mapped_column(String(100))
    #: Open data vocabulary (web, referral, campaign…), tenant-declared.
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    #: Set when the lead is qualified into real identity.
    party_id: Mapped[UUID | None] = mapped_column(Uuid())
    contact_id: Mapped[UUID | None] = mapped_column(Uuid())
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    qualified_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    disqualified_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class CrmDeal(Base):
    """An opportunity with a stage pipeline and expected value.

    ``expected_value`` is EXACT ``NUMERIC(20,6)`` + ISO currency (INV-09);
    it is forecast display data owned by CRM. No price lists, no billing:
    pricing belongs to Sales (§30 Phase 3), NOT here.
    """

    __tablename__ = "crm_deals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'won', 'lost')",
            name="ck_crm_deals_status",
        ),
        CheckConstraint(
            "(status = 'open') = (closed_at IS NULL)",
            name="ck_crm_deals_status_closed_at",
        ),
        CheckConstraint(
            "expected_value IS NULL OR expected_value > 0",
            name="ck_crm_deals_value_positive",
        ),
        CheckConstraint(
            "(expected_value IS NULL) = (currency IS NULL)",
            name="ck_crm_deals_value_currency_paired",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_crm_deals_id_tenant"),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_crm_deals_party",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["lead_id", "tenant_id"],
            ["crm_leads.id", "crm_leads.tenant_id"],
            name="fk_crm_deals_lead",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_crm_deals_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    #: The qualified lead this deal came from, if any.
    lead_id: Mapped[UUID | None] = mapped_column(Uuid())
    #: Open, tenant-declared pipeline stage (open data — no core enum).
    stage: Mapped[str] = mapped_column(String(50), nullable=False, default="new")
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="open")
    #: Exact expected value (display/forecast data — never a price).
    expected_value: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    currency: Mapped[str | None] = mapped_column(CHAR(3))
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    closed_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class CrmActivity(Base):
    """A logged interaction bounded to THIS module's subjects.

    ADR-0020 §5 permits polymorphic subject references where generic
    infrastructure legitimately needs them — activities are exactly that —
    but the pattern is BOUNDED: ``subject_type`` is constrained by CHECK to
    this module's own aggregates, a second CHECK forces it to agree with
    exactly one non-null subject column, and each subject carries a composite
    FK so a cross-tenant subject is structurally impossible.
    """

    __tablename__ = "crm_activities"
    __table_args__ = (
        CheckConstraint(
            "subject_type IN ('deal', 'contact', 'lead')",
            name="ck_crm_activities_subject_type",
        ),
        CheckConstraint(
            # Mirrors migration 0007: subject_type must AGREE with exactly one
            # non-null subject column (M-3) — structural, not service-level.
            "(subject_type = 'deal' AND subject_deal_id IS NOT NULL"
            " AND subject_contact_id IS NULL AND subject_lead_id IS NULL)"
            " OR (subject_type = 'contact' AND subject_contact_id IS NOT NULL"
            " AND subject_deal_id IS NULL AND subject_lead_id IS NULL)"
            " OR (subject_type = 'lead' AND subject_lead_id IS NOT NULL"
            " AND subject_deal_id IS NULL AND subject_contact_id IS NULL)",
            name="ck_crm_activities_subject_binding",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_crm_activities_id_tenant"),
        ForeignKeyConstraint(
            ["subject_deal_id", "tenant_id"],
            ["crm_deals.id", "crm_deals.tenant_id"],
            name="fk_crm_activities_deal",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["subject_contact_id", "tenant_id"],
            ["crm_contacts.id", "crm_contacts.tenant_id"],
            name="fk_crm_activities_contact",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["subject_lead_id", "tenant_id"],
            ["crm_leads.id", "crm_leads.tenant_id"],
            name="fk_crm_activities_lead",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_crm_activities_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    subject_type: Mapped[str] = mapped_column(String(10), nullable=False)
    #: Exactly one of these is set (service enforces; CHECK bounds the type).
    subject_deal_id: Mapped[UUID | None] = mapped_column(Uuid())
    subject_contact_id: Mapped[UUID | None] = mapped_column(Uuid())
    subject_lead_id: Mapped[UUID | None] = mapped_column(Uuid())
    kind: Mapped[str] = mapped_column(String(50), nullable=False, default="note")
    subject_title: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str | None] = mapped_column(String(5000))
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    created_at: Mapped[datetime] = _created()


Index("ix_crm_contacts_tenant_party", CrmContact.tenant_id, CrmContact.party_id)
Index("ix_crm_contacts_tenant_owner", CrmContact.tenant_id, CrmContact.owner_user_id)
Index("ix_crm_leads_tenant_status", CrmLead.tenant_id, CrmLead.status)
Index("ix_crm_leads_tenant_party", CrmLead.tenant_id, CrmLead.party_id)
Index("ix_crm_deals_tenant_party", CrmDeal.tenant_id, CrmDeal.party_id)
Index("ix_crm_deals_tenant_stage", CrmDeal.tenant_id, CrmDeal.stage)
Index("ix_crm_deals_tenant_status", CrmDeal.tenant_id, CrmDeal.status)
Index("ix_crm_activities_tenant_deal", CrmActivity.tenant_id, CrmActivity.subject_deal_id)
Index("ix_crm_activities_tenant_contact", CrmActivity.tenant_id, CrmActivity.subject_contact_id)
Index("ix_crm_activities_tenant_lead", CrmActivity.tenant_id, CrmActivity.subject_lead_id)
