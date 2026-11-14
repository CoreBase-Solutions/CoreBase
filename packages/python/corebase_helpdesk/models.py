"""Helpdesk ORM models — Phase 7 tables (Specification V9; ADR-0019/0020/0021).

Tenant model (ADR-0020 §2 — every row belongs to exactly one tenant):

==================================  ======================================================
Table                               Row owner / lifecycle / integrity
==================================  ======================================================
helpdesk_teams                      tenant-scoped; company-scoped; lead user reference;
                                    soft active toggle (no runtime delete)
helpdesk_team_members               tenant-scoped; single durable row per (tenant, team, user);
                                    soft active toggle via is_active and deactivated_at
helpdesk_sla_policies               tenant-scoped; company-scoped; single default per company;
                                    create/read only in V1
helpdesk_sla_rules                  tenant-scoped; 4 priority rules per policy;
                                    create/read only in V1
helpdesk_tickets                    tenant-scoped; company-scoped; FSM lifecycle (6 states);
                                    immutable SLA snapshots at creation; composite FKs to
                                    companies, parties, teams, users, SLA policies
helpdesk_ticket_resolution_cycles   tenant-scoped; single active cycle per ticket;
                                    trigger-guarded base_due_at and terminal cycle immutability
helpdesk_ticket_messages            tenant-scoped; append-only threaded messages and notes;
                                    direction CHECK invariants; no outbox for internal-note
helpdesk_ticket_idempotency         tenant-scoped; append-only creation deduplication;
                                    deferred composite FK to helpdesk_tickets
==================================  ======================================================

Cross-tenant references are structurally impossible: every child reference
is a COMPOSITE foreign key (parent_id, tenant_id) → parent (id, tenant_id).
RLS (migration 0011) is the access boundary; these composite FKs are the integrity
boundary — the two layers are independent.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import text as sa_text
from sqlalchemy.orm import Mapped, mapped_column

from corebase_core import Base

TZDateTime = DateTime(timezone=True)


class HelpdeskTeam(Base):
    """A support team scoped to a company and tenant."""

    __tablename__ = "helpdesk_teams"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_helpdesk_teams_id_tenant"),
        UniqueConstraint(
            "id", "company_id", "tenant_id", name="uq_helpdesk_teams_id_company_tenant"
        ),
        UniqueConstraint(
            "tenant_id", "company_id", "name", name="uq_helpdesk_teams_tenant_company_name"
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_helpdesk_teams_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["lead_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_helpdesk_teams_lead_user",
            ondelete="RESTRICT",
        ),
        Index("ix_helpdesk_teams_company", "tenant_id", "company_id", "is_active"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(), nullable=True)
    lead_user_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )


class HelpdeskTeamMember(Base):
    """A team membership: single durable row per (tenant_id, team_id, user_id)."""

    __tablename__ = "helpdesk_team_members"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_helpdesk_team_members_id_tenant"),
        UniqueConstraint(
            "tenant_id", "team_id", "user_id", name="uq_helpdesk_team_members_tenant_team_user"
        ),
        ForeignKeyConstraint(
            ["team_id", "tenant_id"],
            ["helpdesk_teams.id", "helpdesk_teams.tenant_id"],
            name="fk_helpdesk_team_members_team",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_helpdesk_team_members_user",
            ondelete="RESTRICT",
        ),
        Index("ix_helpdesk_team_members_user", "tenant_id", "user_id", "is_active"),
        Index("ix_helpdesk_team_members_team", "tenant_id", "team_id", "is_active"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    team_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )


class HelpdeskSlaPolicy(Base):
    """An SLA policy scoped to a company and tenant."""

    __tablename__ = "helpdesk_sla_policies"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_helpdesk_sla_policies_id_tenant"),
        UniqueConstraint(
            "id", "company_id", "tenant_id", name="uq_helpdesk_sla_policies_id_company_tenant"
        ),
        UniqueConstraint(
            "tenant_id", "company_id", "name", name="uq_helpdesk_sla_policies_tenant_company_name"
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_helpdesk_sla_policies_company",
            ondelete="RESTRICT",
        ),
        Index(
            "uq_helpdesk_sla_policies_default_active",
            "tenant_id",
            "company_id",
            unique=True,
            postgresql_where=sa_text("is_default = true AND is_active = true"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )


class HelpdeskSlaRule(Base):
    """An SLA rule defining targets for a specific priority under an SLA policy."""

    __tablename__ = "helpdesk_sla_rules"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_helpdesk_sla_rules_id_tenant"),
        UniqueConstraint(
            "tenant_id", "sla_policy_id", "priority", name="uq_helpdesk_sla_rules_policy_priority"
        ),
        ForeignKeyConstraint(
            ["sla_policy_id", "tenant_id"],
            ["helpdesk_sla_policies.id", "helpdesk_sla_policies.tenant_id"],
            name="fk_helpdesk_sla_rules_policy",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_helpdesk_sla_rules_priority",
        ),
        CheckConstraint(
            "first_response_target_seconds > 0",
            name="ck_helpdesk_sla_rules_response_target",
        ),
        CheckConstraint(
            "resolution_target_seconds > 0",
            name="ck_helpdesk_sla_rules_resolution_target",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    sla_policy_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    first_response_target_seconds: Mapped[int] = mapped_column(Integer(), nullable=False)
    resolution_target_seconds: Mapped[int] = mapped_column(Integer(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )


class HelpdeskTicket(Base):
    """The primary service request aggregate."""

    __tablename__ = "helpdesk_tickets"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_helpdesk_tickets_id_tenant"),
        UniqueConstraint(
            "tenant_id", "company_id", "ticket_number", name="uq_helpdesk_tickets_company_number"
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_helpdesk_tickets_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["customer_party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_helpdesk_tickets_customer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["contact_party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_helpdesk_tickets_contact",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["assigned_team_id", "company_id", "tenant_id"],
            ["helpdesk_teams.id", "helpdesk_teams.company_id", "helpdesk_teams.tenant_id"],
            name="fk_helpdesk_tickets_team",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["assigned_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_helpdesk_tickets_user",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["sla_policy_id", "company_id", "tenant_id"],
            [
                "helpdesk_sla_policies.id",
                "helpdesk_sla_policies.company_id",
                "helpdesk_sla_policies.tenant_id",
            ],
            name="fk_helpdesk_tickets_sla_policy",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'pending_requester', "
            "'resolved', 'closed', 'cancelled')",
            name="ck_helpdesk_tickets_status",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_helpdesk_tickets_priority",
        ),
        CheckConstraint(
            "source_channel IN ('web', 'email', 'phone', 'api')",
            name="ck_helpdesk_tickets_source_channel",
        ),
        CheckConstraint(
            "((first_response_target_seconds IS NULL AND first_response_due_at IS NULL) OR "
            "(first_response_target_seconds > 0 AND first_response_due_at IS NOT NULL))",
            name="ck_helpdesk_tickets_first_response_pair",
        ),
        CheckConstraint(
            "((status = 'closed' AND closed_at IS NOT NULL) OR "
            "(status <> 'closed' AND closed_at IS NULL))",
            name="ck_helpdesk_tickets_closed_timestamp",
        ),
        CheckConstraint(
            "((status = 'cancelled' AND cancelled_at IS NOT NULL) OR "
            "(status <> 'cancelled' AND cancelled_at IS NULL))",
            name="ck_helpdesk_tickets_cancelled_timestamp",
        ),
        Index("ix_helpdesk_tickets_company_status", "tenant_id", "company_id", "status"),
        Index("ix_helpdesk_tickets_assigned_user", "tenant_id", "assigned_user_id", "status"),
        Index("ix_helpdesk_tickets_assigned_team", "tenant_id", "assigned_team_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    ticket_number: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(String(), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    source_channel: Mapped[str] = mapped_column(String(32), nullable=False, default="web")
    customer_party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    contact_party_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    assigned_team_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    assigned_user_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    sla_policy_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)

    # First-response SLA authoritative snapshot
    first_response_target_seconds: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    first_response_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    first_responded_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)

    # Lifecycle timestamps
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    closed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    last_reopened_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class HelpdeskTicketResolutionCycle(Base):
    """An individual resolution cycle attempt tracking pauses and SLA due dates."""

    __tablename__ = "helpdesk_ticket_resolution_cycles"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_helpdesk_ticket_resolution_cycles_id_tenant"),
        UniqueConstraint(
            "tenant_id",
            "ticket_id",
            "cycle_number",
            name="uq_helpdesk_ticket_resolution_cycles_ticket_cycle",
        ),
        ForeignKeyConstraint(
            ["ticket_id", "tenant_id"],
            ["helpdesk_tickets.id", "helpdesk_tickets.tenant_id"],
            name="fk_helpdesk_ticket_cycles_ticket",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "cycle_number > 0",
            name="ck_helpdesk_ticket_resolution_cycles_positive_cycle",
        ),
        CheckConstraint(
            "accumulated_pause_seconds >= 0",
            name="ck_helpdesk_ticket_resolution_cycles_pause_accum",
        ),
        CheckConstraint(
            "((base_due_at IS NULL AND current_due_at IS NULL) OR "
            "(base_due_at IS NOT NULL AND current_due_at IS NOT NULL))",
            name="ck_helpdesk_ticket_resolution_cycles_due_pair",
        ),
        CheckConstraint(
            "((resolved_at IS NULL AND resolution_summary IS NULL) OR "
            "(resolved_at IS NOT NULL AND resolution_summary IS NOT NULL))",
            name="ck_helpdesk_ticket_resolution_cycles_resolved_pair",
        ),
        CheckConstraint(
            "((abandoned_at IS NULL AND abandon_reason IS NULL) OR "
            "(abandoned_at IS NOT NULL AND abandon_reason IS NOT NULL))",
            name="ck_helpdesk_ticket_resolution_cycles_abandoned_pair",
        ),
        CheckConstraint(
            "(resolved_at IS NULL OR abandoned_at IS NULL)",
            name="ck_helpdesk_ticket_resolution_cycles_exclusive_terminal",
        ),
        Index(
            "uq_helpdesk_ticket_resolution_cycles_single_active",
            "tenant_id",
            "ticket_id",
            unique=True,
            postgresql_where=sa_text("resolved_at IS NULL AND abandoned_at IS NULL"),
        ),
        Index(
            "ix_helpdesk_ticket_cycles_lookup",
            "tenant_id",
            "ticket_id",
            "cycle_number",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    ticket_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    cycle_number: Mapped[int] = mapped_column(Integer(), nullable=False)

    resolution_target_seconds: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    base_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    current_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)

    started_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    paused_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    accumulated_pause_seconds: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    resolved_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    resolution_summary: Mapped[str | None] = mapped_column(String(), nullable=True)
    abandoned_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    abandon_reason: Mapped[str | None] = mapped_column(String(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )


class HelpdeskTicketMessage(Base):
    """A threaded ticket message: agent reply, requester message, or confidential internal note."""

    __tablename__ = "helpdesk_ticket_messages"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_helpdesk_ticket_messages_id_tenant"),
        ForeignKeyConstraint(
            ["ticket_id", "tenant_id"],
            ["helpdesk_tickets.id", "helpdesk_tickets.tenant_id"],
            name="fk_helpdesk_ticket_messages_ticket",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["recorded_by_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_helpdesk_ticket_messages_recorder",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["sender_party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_helpdesk_ticket_messages_sender_party",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "message_type IN ('agent-reply', 'requester-message', 'internal-note')",
            name="ck_helpdesk_ticket_messages_type",
        ),
        CheckConstraint(
            "((message_type = 'agent-reply' AND sender_party_id IS NULL) OR "
            "(message_type = 'requester-message' AND sender_party_id IS NOT NULL) OR "
            "(message_type = 'internal-note' AND sender_party_id IS NULL))",
            name="ck_helpdesk_ticket_messages_direction_invariants",
        ),
        Index("ix_helpdesk_ticket_messages_ticket", "tenant_id", "ticket_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    ticket_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    message_type: Mapped[str] = mapped_column(String(32), nullable=False)
    recorded_by_user_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    sender_party_id: Mapped[UUID | None] = mapped_column(Uuid(), nullable=True)
    body: Mapped[str] = mapped_column(String(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )


class HelpdeskTicketIdempotency(Base):
    """Durable deduplication row securing initial ticket creation."""

    __tablename__ = "helpdesk_ticket_idempotency"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_helpdesk_ticket_idempotency_id_tenant"),
        UniqueConstraint(
            "tenant_id",
            "user_id",
            "idempotency_key",
            name="uq_helpdesk_ticket_idempotency_user_key",
        ),
        ForeignKeyConstraint(
            ["user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_helpdesk_ticket_idempotency_user",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["ticket_id", "tenant_id"],
            ["helpdesk_tickets.id", "helpdesk_tickets.tenant_id"],
            name="fk_helpdesk_ticket_idempotency_ticket",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        CheckConstraint(
            "length(trim(idempotency_key)) > 0",
            name="ck_helpdesk_ticket_idempotency_key_nonempty",
        ),
        CheckConstraint(
            "request_hash ~ '^[0-9a-f]{64}$'",
            name="ck_helpdesk_ticket_idempotency_hash_format",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    ticket_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=sa_text("clock_timestamp()")
    )


__all__ = [
    "HelpdeskSlaPolicy",
    "HelpdeskSlaRule",
    "HelpdeskTeam",
    "HelpdeskTeamMember",
    "HelpdeskTicket",
    "HelpdeskTicketIdempotency",
    "HelpdeskTicketMessage",
    "HelpdeskTicketResolutionCycle",
]
