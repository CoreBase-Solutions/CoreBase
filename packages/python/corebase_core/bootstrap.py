"""Tenant provisioning bootstrap — the trusted tenant-creation path.

Real tenant provisioning runs under the **explicit maintenance path**
(``maintenance_session``, migrator role — see db.py §52): creating tenants
is a platform-operator act, deliberately NOT reachable through the runtime
role or the public API (no client may mint tenants or grant itself admin).
Every use is greppable as ``maintenance_session`` and covered by the
isolation suite's privileged-path test.

The first tenant-admin role and user are created here so a provisioned
tenant is immediately usable without any superuser seeding.

Security notes:
- the created admin's password is passed as an argument by the operator
  flow, hashed immediately with Argon2id, and never logged;
- the whole provisioning act is audited (security-sensitive events chained);
- provisioning is idempotence-safe: slug conflicts fail loudly rather than
  silently reusing an existing tenant.
"""

from uuid import UUID, uuid4

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import AuditService
from .authentication import authenticate_user_in_tenant, mint_session
from .identity import hash_password

PLATFORM_SLUG = "platform"

#: The system tenant-admin role: full platform-core administration. Created
#: per-tenant at provisioning; nothing auto-joins it (INV-13/§43).
TENANT_ADMIN_PERMISSIONS: tuple[str, ...] = (
    "corebase.users.read",
    "corebase.users.manage",
    "corebase.roles.read",
    "corebase.roles.manage",
    "corebase.modules.lifecycle.manage",
    "corebase.modules.consent.grant",
    "corebase.modules.read",
    "corebase.approvals.request",
    "corebase.approvals.decide",
    "corebase.approvals.read",
    "corebase.storage.objects.manage",
    "corebase.settings.read",
    "corebase.settings.manage",
    "corebase.audit.read",
    "corebase.tenancy.read",
    "corebase.tenancy.manage",
    # Business Foundation (Phase 2, ADR-0019): the foundation declares its own
    # permission namespace; the tenant-admin role carries it so a provisioned
    # tenant can use the foundation immediately. Declaring the strings here is
    # role SEEDING data — the core imports nothing from the foundation (INV-01
    # is an import-graph rule, not a vocabulary rule).
    "corebase.foundation.parties.read",
    "corebase.foundation.parties.manage",
    "corebase.foundation.units.read",
    "corebase.foundation.units.manage",
    # CRM (Phase 3, §30 "2 — CRM"): the first standard business module.
    # Same doctrine as the foundation strings above — role SEEDING data only
    # (the core imports nothing from the module; INV-01 is an import-graph
    # rule). The module's manifest remains the authority for what CRM may
    # declare; a tenant can revoke these from roles like any permission.
    "corebase.crm.contact.read",
    "corebase.crm.contact.manage",
    "corebase.crm.lead.read",
    "corebase.crm.lead.manage",
    "corebase.crm.deal.read",
    "corebase.crm.deal.manage",
    "corebase.crm.activity.read",
    "corebase.crm.activity.manage",
    # Sales (Phase 4, §30 Sales row per ADR-0022 numbering): the second
    # standard business module. Same doctrine as the foundation/CRM strings
    # above — role SEEDING data only (the core imports nothing from the
    # module; INV-01 is an import-graph rule). The module's manifest remains
    # the authority for what Sales may declare; a tenant can revoke these
    # from roles like any permission.
    "corebase.sales.quote.read",
    "corebase.sales.quote.manage",
    "corebase.sales.order.read",
    "corebase.sales.order.manage",
    "corebase.sales.pricing.read",
    "corebase.sales.pricing.manage",
    # Purchase (Phase 5, §30 Purchase row per ADR-0022 numbering): the third
    # standard business module. Same doctrine as the foundation/CRM/Sales
    # strings above — role SEEDING data only (the core imports nothing from
    # the module; INV-01 is an import-graph rule). The module's manifest
    # remains the authority for what Purchase may declare; a tenant can
    # revoke these from roles like any permission.
    "corebase.purchase.vendor.read",
    "corebase.purchase.vendor.manage",
    "corebase.purchase.rfq.read",
    "corebase.purchase.rfq.manage",
    "corebase.purchase.order.read",
    "corebase.purchase.order.manage",
    # Inventory (Phase 6, §30 "5 — Inventory + Integration platform v1" row
    # executed per ADR-0022): the fourth standard business module. Same
    # doctrine as the strings above — role SEEDING data only (the core
    # imports nothing from the module; INV-01 is an import-graph rule). The
    # module's manifest remains the authority for what Inventory may declare.
    "corebase.inventory.warehouse.read",
    "corebase.inventory.warehouse.manage",
    "corebase.inventory.catalog.read",
    "corebase.inventory.catalog.manage",
    "corebase.inventory.receipt.read",
    "corebase.inventory.receipt.manage",
    "corebase.inventory.shipment.read",
    "corebase.inventory.shipment.manage",
    "corebase.inventory.reorder.manage",
    # Integration v1 webhook registry (Phase 6, §18.2): tenant configuration
    # surface owned by Platform Core itself (no module package exists for
    # it — the network runtime is a separate module-tier package that holds
    # NO routes). Seeded for the tenant admin role like the surface above.
    "corebase.integration.webhook.read",
    "corebase.integration.webhook.manage",
    # Helpdesk / Service Management (Phase 7, §30 Helpdesk row): the fifth
    # standard business module. Same doctrine as the strings above — role
    # SEEDING data only (the core imports nothing from the module; INV-01 is
    # an import-graph rule). The module's manifest remains the authority for
    # what Helpdesk may declare.
    "corebase.helpdesk.ticket.read",
    "corebase.helpdesk.ticket.write",
    "corebase.helpdesk.ticket.admin",
    "corebase.helpdesk.assignment.write",
    "corebase.helpdesk.transition.write",
    "corebase.helpdesk.message.write",
    "corebase.helpdesk.note.read",
    "corebase.helpdesk.note.write",
    "corebase.helpdesk.team.write",
    "corebase.helpdesk.sla.write",
    # Accounting Core (Phase 8, §30 Accounting row): the sixth standard
    # business module. Same doctrine as above — role SEEDING data only (the
    # core imports nothing from the module; INV-01 is an import-graph rule).
    "corebase.accounting.accounts.read",
    "corebase.accounting.accounts.manage",
    "corebase.accounting.periods.read",
    "corebase.accounting.periods.manage",
    "corebase.accounting.journals.read",
    "corebase.accounting.journals.manage",
    "corebase.accounting.entries.read",
    "corebase.accounting.entries.create",
    "corebase.accounting.entries.post",
    "corebase.accounting.entries.reverse",
    # New tenants only. Existing roles require an explicit operator upgrade.
    "corebase.projects.project.read",
    "corebase.projects.project.manage",
    "corebase.projects.task.read",
    "corebase.projects.task.manage",
    "corebase.projects.task.comment",
    "corebase.maintenance.read",
    "corebase.maintenance.manage",
    "corebase.fleet.read",
    "corebase.fleet.manage",
)


async def platform_tenant_id(session: AsyncSession) -> UUID:
    """Resolve the platform bootstrap tenant (server-side, from its slug)."""
    row = (
        await session.execute(
            text("SELECT id FROM tenants WHERE slug = :slug"),
            {"slug": PLATFORM_SLUG},
        )
    ).first()
    if row is None:  # pragma: no cover - migration 0002 guarantees the row
        raise RuntimeError("platform tenant missing — run migrations")
    found: UUID = row[0]
    return found


async def provision_tenant(
    session: AsyncSession,
    *,
    name: str,
    slug: str,
    admin_email: str,
    admin_name: str,
    admin_password: SecretStr,
) -> tuple[UUID, UUID, UUID]:
    """Create a tenant, its admin role, and its first admin user.

    Returns ``(tenant_id, admin_role_id, admin_user_id)``.

    Caller contract: ``session`` is the EXPLICIT maintenance session
    (``db.maintenance_session``); all inserts carry the new tenant's id.
    """
    tenant_id = uuid4()
    role_id = uuid4()
    user_id = uuid4()

    await session.execute(
        text("INSERT INTO tenants (id, name, slug) VALUES (:id, :name, :slug)"),
        {"id": str(tenant_id), "name": name, "slug": slug},
    )
    await session.execute(
        text(
            "INSERT INTO roles (id, tenant_id, name, description, is_system)"
            " VALUES (:id, :tid, :name, :desc, true)"
        ),
        {
            "id": str(role_id),
            "tid": str(tenant_id),
            "name": "tenant_admin",
            "desc": "Platform system role: full Platform Core administration.",
        },
    )
    for perm in TENANT_ADMIN_PERMISSIONS:
        await session.execute(
            text(
                "INSERT INTO role_permissions (id, tenant_id, role_id, permission)"
                " VALUES (:id, :tid, :rid, :perm)"
            ),
            {
                "id": str(uuid4()),
                "tid": str(tenant_id),
                "rid": str(role_id),
                "perm": perm,
            },
        )
    await session.execute(
        text(
            "INSERT INTO users (id, tenant_id, email, display_name, password_hash)"
            " VALUES (:id, :tid, :email, :name, :hash)"
        ),
        {
            "id": str(user_id),
            "tid": str(tenant_id),
            "email": admin_email,
            "name": admin_name,
            "hash": hash_password(admin_password.get_secret_value()),
        },
    )
    await session.execute(
        text(
            "INSERT INTO user_roles (id, tenant_id, user_id, role_id)"
            " VALUES (:id, :tid, :uid, :rid)"
        ),
        {
            "id": str(uuid4()),
            "tid": str(tenant_id),
            "uid": str(user_id),
            "rid": str(role_id),
        },
    )

    audit = AuditService(session)
    await audit.record(
        tenant_id=tenant_id,
        actor_type="system",
        actor_id="corebase.bootstrap",
        action="corebase.audit.permission_granted",
        resource_type="role",
        resource_id=str(role_id),
        context={
            "provisioning": True,
            "role": "tenant_admin",
            "permissions": list(TENANT_ADMIN_PERMISSIONS),
        },
    )
    await audit.record(
        tenant_id=tenant_id,
        actor_type="system",
        actor_id="corebase.bootstrap",
        action="corebase.audit.permission_granted",
        resource_type="user_role",
        resource_id=str(user_id),
        context={"role": "tenant_admin"},
    )
    return tenant_id, role_id, user_id


async def disable_tenant(session: AsyncSession, *, tenant_id: UUID) -> None:
    """Platform-operator tenant soft-disable (explicit maintenance path).

    Sets ``tenants.disabled_at`` (soft-disable, §44 — audit preservation) and
    revokes ALL live sessions of the tenant. The runtime role can never reach
    this (RLS denies UPDATE on other tenants' registry rows and this helper
    is only ever called under ``maintenance_session``); tenant disable is an
    explicitly authorized, audited platform act.
    """
    await session.execute(
        text("UPDATE tenants SET disabled_at = NOW() WHERE id = :tid AND disabled_at IS NULL"),
        {"tid": str(tenant_id)},
    )
    await session.execute(
        text(
            "UPDATE sessions SET revoked_at = NOW() WHERE tenant_id = :tid AND revoked_at IS NULL"
        ),
        {"tid": str(tenant_id)},
    )
    await AuditService(session).record(
        tenant_id=tenant_id,
        actor_type="system",
        actor_id="corebase.bootstrap",
        action="corebase.audit.tenant_disabled",
        resource_type="tenant",
        resource_id=str(tenant_id),
    )


async def authenticate(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    email: str,
    password: SecretStr,
) -> tuple[UUID, str] | None:
    """Verify credentials and mint a server-side session (service path).

    DELEGATES to the single authoritative authentication core
    (``authentication.authenticate_user_in_tenant``) so service-level logins
    enforce the exact same security rules as API/web logins: active tenant,
    active user, Argon2id. Returns ``(session_id, raw_token)`` or ``None`` on
    any failure (invalid credentials, disabled user, disabled tenant). The
    raw token exists only here — returned once to the caller; only its
    SHA-256 hash is persisted.
    """
    user = await authenticate_user_in_tenant(
        session,
        tenant_id=tenant_id,
        email=email,
        password=password.get_secret_value(),
    )
    if user is None:
        return None
    session_id, raw_token = await mint_session(session, tenant_id=tenant_id, user_id=user.user_id)
    return session_id, raw_token


__all__ = [
    "PLATFORM_SLUG",
    "TENANT_ADMIN_PERMISSIONS",
    "authenticate",
    "disable_tenant",
    "platform_tenant_id",
    "provision_tenant",
]
