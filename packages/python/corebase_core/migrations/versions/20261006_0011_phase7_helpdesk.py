"""Phase 7: Helpdesk / Service Management v1 — Specification V9.

Revision ID: 0011_phase7_helpdesk
Revises: 0010_phase6_inventory
Create Date: 2026-10-06

ADR-0004 (module pattern), ADR-0019/0020/0021/0022, Specification V9:
- 8 tenant-owned Helpdesk tables; every row belongs to exactly one tenant;
- COMPOSITE tenant-scoped foreign keys per ADR-0020;
- Direct tenant FKs carry ON DELETE CASCADE (tenant-root cascade);
- Company-scoped composite foreign keys enforcing company structural integrity;
- Single durable row per team membership with active/deactivation lifecycle;
- 24x7 continuous SLA tracking with snapshotted targets;
- Resolution cycles with trigger-guarded base_due_at and terminal cycle immutability;
- Partial unique indexes for single active default SLA policy and single active cycle;
- Deferrable initially deferred FK on helpdesk_ticket_idempotency for winner flow;
- Threaded messages and notes with direction invariants;
- RLS enabled AND forced on all 8 tables with fail-closed tenant isolation;
- Least-privilege runtime grants to corebase_app: zero DELETE on all 8 tables,
  zero UPDATE on SLA policies/rules, messages, and idempotency;
- Forward-only: downgrade raises.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011_phase7_helpdesk"
down_revision: str | None = "0010_phase6_inventory"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

HELPDESK_TABLES = (
    "helpdesk_teams",
    "helpdesk_team_members",
    "helpdesk_sla_policies",
    "helpdesk_sla_rules",
    "helpdesk_tickets",
    "helpdesk_ticket_resolution_cycles",
    "helpdesk_ticket_messages",
    "helpdesk_ticket_idempotency",
)


def upgrade() -> None:
    # ==========================================================================
    # 1. helpdesk_teams
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE helpdesk_teams (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            company_id UUID NOT NULL,
            name VARCHAR(100) NOT NULL,
            description TEXT NULL,
            lead_user_id UUID NULL,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_helpdesk_teams_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_helpdesk_teams_id_company_tenant UNIQUE (id, company_id, tenant_id),
            CONSTRAINT uq_helpdesk_teams_tenant_company_name
                UNIQUE (tenant_id, company_id, name),
            CONSTRAINT fk_helpdesk_teams_company
                FOREIGN KEY (company_id, tenant_id)
                REFERENCES companies(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_helpdesk_teams_lead_user
                FOREIGN KEY (lead_user_id, tenant_id)
                REFERENCES users(id, tenant_id) ON DELETE RESTRICT
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_helpdesk_teams_company "
        "ON helpdesk_teams (tenant_id, company_id, is_active);"
    )

    # ==========================================================================
    # 2. helpdesk_team_members
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE helpdesk_team_members (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            team_id UUID NOT NULL,
            user_id UUID NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT true,
            deactivated_at TIMESTAMPTZ NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_helpdesk_team_members_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_helpdesk_team_members_tenant_team_user
                UNIQUE (tenant_id, team_id, user_id),
            CONSTRAINT fk_helpdesk_team_members_team
                FOREIGN KEY (team_id, tenant_id)
                REFERENCES helpdesk_teams(id, tenant_id) ON DELETE CASCADE,
            CONSTRAINT fk_helpdesk_team_members_user
                FOREIGN KEY (user_id, tenant_id)
                REFERENCES users(id, tenant_id) ON DELETE RESTRICT
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_helpdesk_team_members_user "
        "ON helpdesk_team_members (tenant_id, user_id, is_active);"
    )
    op.execute(
        "CREATE INDEX ix_helpdesk_team_members_team "
        "ON helpdesk_team_members (tenant_id, team_id, is_active);"
    )

    # ==========================================================================
    # 3. helpdesk_sla_policies
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE helpdesk_sla_policies (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            company_id UUID NOT NULL,
            name VARCHAR(100) NOT NULL,
            description TEXT NULL,
            is_default BOOLEAN NOT NULL DEFAULT false,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_helpdesk_sla_policies_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_helpdesk_sla_policies_id_company_tenant
                UNIQUE (id, company_id, tenant_id),
            CONSTRAINT uq_helpdesk_sla_policies_tenant_company_name
                UNIQUE (tenant_id, company_id, name),
            CONSTRAINT fk_helpdesk_sla_policies_company
                FOREIGN KEY (company_id, tenant_id)
                REFERENCES companies(id, tenant_id) ON DELETE RESTRICT
        );
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_helpdesk_sla_policies_default_active
            ON helpdesk_sla_policies (tenant_id, company_id)
            WHERE is_default = true AND is_active = true;
        """
    )

    # ==========================================================================
    # 4. helpdesk_sla_rules
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE helpdesk_sla_rules (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            sla_policy_id UUID NOT NULL,
            priority VARCHAR(16) NOT NULL,
            first_response_target_seconds INTEGER NOT NULL,
            resolution_target_seconds INTEGER NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_helpdesk_sla_rules_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_helpdesk_sla_rules_policy_priority
                UNIQUE (tenant_id, sla_policy_id, priority),
            CONSTRAINT fk_helpdesk_sla_rules_policy
                FOREIGN KEY (sla_policy_id, tenant_id)
                REFERENCES helpdesk_sla_policies(id, tenant_id) ON DELETE CASCADE,
            CONSTRAINT ck_helpdesk_sla_rules_priority
                CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
            CONSTRAINT ck_helpdesk_sla_rules_response_target
                CHECK (first_response_target_seconds > 0),
            CONSTRAINT ck_helpdesk_sla_rules_resolution_target
                CHECK (resolution_target_seconds > 0)
        );
        """
    )

    # ==========================================================================
    # 5. helpdesk_tickets
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE helpdesk_tickets (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            company_id UUID NOT NULL,
            ticket_number VARCHAR(32) NOT NULL,
            title VARCHAR(255) NOT NULL,
            description TEXT NOT NULL,
            status VARCHAR(32) NOT NULL DEFAULT 'open',
            priority VARCHAR(16) NOT NULL DEFAULT 'medium',
            source_channel VARCHAR(32) NOT NULL DEFAULT 'web',
            customer_party_id UUID NOT NULL,
            contact_party_id UUID NULL,
            assigned_team_id UUID NULL,
            assigned_user_id UUID NULL,
            sla_policy_id UUID NULL,

            -- First-response SLA authoritative snapshot
            first_response_target_seconds INTEGER NULL,
            first_response_due_at TIMESTAMPTZ NULL,
            first_responded_at TIMESTAMPTZ NULL,

            -- Lifecycle timestamps
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            closed_at TIMESTAMPTZ NULL,
            cancelled_at TIMESTAMPTZ NULL,
            last_reopened_at TIMESTAMPTZ NULL,

            CONSTRAINT uq_helpdesk_tickets_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_helpdesk_tickets_company_number
                UNIQUE (tenant_id, company_id, ticket_number),
            CONSTRAINT fk_helpdesk_tickets_company
                FOREIGN KEY (company_id, tenant_id)
                REFERENCES companies(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_helpdesk_tickets_customer
                FOREIGN KEY (customer_party_id, tenant_id)
                REFERENCES parties(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_helpdesk_tickets_contact
                FOREIGN KEY (contact_party_id, tenant_id)
                REFERENCES parties(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_helpdesk_tickets_team
                FOREIGN KEY (assigned_team_id, company_id, tenant_id)
                REFERENCES helpdesk_teams(id, company_id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_helpdesk_tickets_user
                FOREIGN KEY (assigned_user_id, tenant_id)
                REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_helpdesk_tickets_sla_policy
                FOREIGN KEY (sla_policy_id, company_id, tenant_id)
                REFERENCES helpdesk_sla_policies(id, company_id, tenant_id) ON DELETE RESTRICT,

            CONSTRAINT ck_helpdesk_tickets_status
                CHECK (
                    status IN (
                        'open', 'in_progress', 'pending_requester',
                        'resolved', 'closed', 'cancelled'
                    )
                ),
            CONSTRAINT ck_helpdesk_tickets_priority
                CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
            CONSTRAINT ck_helpdesk_tickets_source_channel
                CHECK (source_channel IN ('web', 'email', 'phone', 'api')),
            CONSTRAINT ck_helpdesk_tickets_first_response_pair
                CHECK (
                    (first_response_target_seconds IS NULL AND first_response_due_at IS NULL)
                    OR
                    (first_response_target_seconds > 0 AND first_response_due_at IS NOT NULL)
                ),
            CONSTRAINT ck_helpdesk_tickets_closed_timestamp
                CHECK (
                    (status = 'closed' AND closed_at IS NOT NULL)
                    OR
                    (status <> 'closed' AND closed_at IS NULL)
                ),
            CONSTRAINT ck_helpdesk_tickets_cancelled_timestamp
                CHECK (
                    (status = 'cancelled' AND cancelled_at IS NOT NULL)
                    OR
                    (status <> 'cancelled' AND cancelled_at IS NULL)
                )
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_helpdesk_tickets_company_status ON helpdesk_tickets "
        "(tenant_id, company_id, status);"
    )
    op.execute(
        "CREATE INDEX ix_helpdesk_tickets_assigned_user ON helpdesk_tickets "
        "(tenant_id, assigned_user_id, status);"
    )
    op.execute(
        "CREATE INDEX ix_helpdesk_tickets_assigned_team ON helpdesk_tickets "
        "(tenant_id, assigned_team_id, status);"
    )

    # ==========================================================================
    # 6. helpdesk_ticket_resolution_cycles
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE helpdesk_ticket_resolution_cycles (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            ticket_id UUID NOT NULL,
            cycle_number INTEGER NOT NULL,

            -- SLA resolution snapshot & due dates
            resolution_target_seconds INTEGER NULL,
            base_due_at TIMESTAMPTZ NULL,
            current_due_at TIMESTAMPTZ NULL,

            started_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            paused_at TIMESTAMPTZ NULL,
            accumulated_pause_seconds INTEGER NOT NULL DEFAULT 0,
            resolved_at TIMESTAMPTZ NULL,
            resolution_summary TEXT NULL,
            abandoned_at TIMESTAMPTZ NULL,
            abandon_reason TEXT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_helpdesk_ticket_resolution_cycles_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_helpdesk_ticket_resolution_cycles_ticket_cycle
                UNIQUE (tenant_id, ticket_id, cycle_number),
            CONSTRAINT fk_helpdesk_ticket_cycles_ticket
                FOREIGN KEY (ticket_id, tenant_id)
                REFERENCES helpdesk_tickets(id, tenant_id) ON DELETE CASCADE,

            CONSTRAINT ck_helpdesk_ticket_resolution_cycles_positive_cycle
                CHECK (cycle_number > 0),
            CONSTRAINT ck_helpdesk_ticket_resolution_cycles_pause_accum
                CHECK (accumulated_pause_seconds >= 0),
            CONSTRAINT ck_helpdesk_ticket_resolution_cycles_due_pair
                CHECK (
                    (base_due_at IS NULL AND current_due_at IS NULL)
                    OR
                    (base_due_at IS NOT NULL AND current_due_at IS NOT NULL)
                ),
            CONSTRAINT ck_helpdesk_ticket_resolution_cycles_resolved_pair
                CHECK (
                    (resolved_at IS NULL AND resolution_summary IS NULL)
                    OR
                    (resolved_at IS NOT NULL AND resolution_summary IS NOT NULL)
                ),
            CONSTRAINT ck_helpdesk_ticket_resolution_cycles_abandoned_pair
                CHECK (
                    (abandoned_at IS NULL AND abandon_reason IS NULL)
                    OR
                    (abandoned_at IS NOT NULL AND abandon_reason IS NOT NULL)
                ),
            CONSTRAINT ck_helpdesk_ticket_resolution_cycles_exclusive_terminal
                CHECK (resolved_at IS NULL OR abandoned_at IS NULL)
        );
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_helpdesk_ticket_resolution_cycles_single_active
            ON helpdesk_ticket_resolution_cycles (tenant_id, ticket_id)
            WHERE resolved_at IS NULL AND abandoned_at IS NULL;
        """
    )
    op.execute(
        "CREATE INDEX ix_helpdesk_ticket_cycles_lookup "
        "ON helpdesk_ticket_resolution_cycles (tenant_id, ticket_id, cycle_number ASC);"
    )

    # Immutability trigger on resolution cycles
    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_resolution_cycles_immutability_guard()
        RETURNS TRIGGER AS $$
        BEGIN
            -- Prevent modifications to completed cycles
            IF (OLD.resolved_at IS NOT NULL OR OLD.abandoned_at IS NOT NULL) THEN
                RAISE EXCEPTION 'Terminal resolution cycle % for ticket % is immutable',
                    OLD.cycle_number, OLD.ticket_id
                    USING ERRCODE = '22000';
            END IF;

            -- Base due timestamp cannot be altered once created
            IF (NEW.base_due_at IS DISTINCT FROM OLD.base_due_at) THEN
                RAISE EXCEPTION 'base_due_at is immutable for resolution cycle %', OLD.cycle_number
                    USING ERRCODE = '22000';
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_resolution_cycles_immutable
            BEFORE UPDATE ON helpdesk_ticket_resolution_cycles
            FOR EACH ROW
            EXECUTE FUNCTION trg_resolution_cycles_immutability_guard();
        """
    )

    # ==========================================================================
    # 7. helpdesk_ticket_messages
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE helpdesk_ticket_messages (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            ticket_id UUID NOT NULL,
            message_type VARCHAR(32) NOT NULL,
            recorded_by_user_id UUID NOT NULL,
            sender_party_id UUID NULL,
            body TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_helpdesk_ticket_messages_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT fk_helpdesk_ticket_messages_ticket
                FOREIGN KEY (ticket_id, tenant_id)
                REFERENCES helpdesk_tickets(id, tenant_id) ON DELETE CASCADE,
            CONSTRAINT fk_helpdesk_ticket_messages_recorder
                FOREIGN KEY (recorded_by_user_id, tenant_id)
                REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_helpdesk_ticket_messages_sender_party
                FOREIGN KEY (sender_party_id, tenant_id)
                REFERENCES parties(id, tenant_id) ON DELETE RESTRICT,

            CONSTRAINT ck_helpdesk_ticket_messages_type
                CHECK (message_type IN ('agent-reply', 'requester-message', 'internal-note')),
            CONSTRAINT ck_helpdesk_ticket_messages_direction_invariants
                CHECK (
                    (message_type = 'agent-reply' AND sender_party_id IS NULL)
                    OR
                    (message_type = 'requester-message' AND sender_party_id IS NOT NULL)
                    OR
                    (message_type = 'internal-note' AND sender_party_id IS NULL)
                )
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_helpdesk_ticket_messages_ticket ON helpdesk_ticket_messages "
        "(tenant_id, ticket_id, created_at ASC);"
    )

    # ==========================================================================
    # 8. helpdesk_ticket_idempotency
    # ==========================================================================
    op.execute(
        """
        CREATE TABLE helpdesk_ticket_idempotency (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL,
            idempotency_key VARCHAR(128) NOT NULL,
            request_hash CHAR(64) NOT NULL,
            ticket_id UUID NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

            CONSTRAINT uq_helpdesk_ticket_idempotency_id_tenant UNIQUE (id, tenant_id),
            CONSTRAINT uq_helpdesk_ticket_idempotency_user_key
                UNIQUE (tenant_id, user_id, idempotency_key),
            CONSTRAINT fk_helpdesk_ticket_idempotency_user
                FOREIGN KEY (user_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
            CONSTRAINT fk_helpdesk_ticket_idempotency_ticket
                FOREIGN KEY (ticket_id, tenant_id)
                REFERENCES helpdesk_tickets(id, tenant_id) ON DELETE RESTRICT
                DEFERRABLE INITIALLY DEFERRED,

            CONSTRAINT ck_helpdesk_ticket_idempotency_key_nonempty
                CHECK (length(trim(idempotency_key)) > 0),
            CONSTRAINT ck_helpdesk_ticket_idempotency_hash_format
                CHECK (request_hash ~ '^[0-9a-f]{64}$')
        );
        """
    )

    # ==========================================================================
    # RLS: enabled AND forced on all 8 tables
    # ==========================================================================
    for table in HELPDESK_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table} FOR ALL
                USING (
                    tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid
                )
                WITH CHECK (
                    tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid
                );
            """
        )

    # ==========================================================================
    # Least-Privilege Database Grants to corebase_app
    # ==========================================================================
    # Mutable domain tables (SELECT, INSERT, UPDATE, NO DELETE)
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON "
        "helpdesk_teams, "
        "helpdesk_team_members, "
        "helpdesk_tickets, "
        "helpdesk_ticket_resolution_cycles "
        "TO corebase_app;"
    )

    # Append-only / create-only tables (SELECT, INSERT, NO UPDATE, NO DELETE)
    op.execute(
        "GRANT SELECT, INSERT ON "
        "helpdesk_sla_policies, "
        "helpdesk_sla_rules, "
        "helpdesk_ticket_messages, "
        "helpdesk_ticket_idempotency "
        "TO corebase_app;"
    )


def downgrade() -> None:
    raise NotImplementedError("Phase 7 chain is forward-only (§41)")
