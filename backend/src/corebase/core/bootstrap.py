"""Tenant provisioning helper (creates tenant, company, admin role & user)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.db import get_migrator_session_factory, set_tenant_context
from corebase.core.models import (
    Company,
    Role,
    RoleAssignment,
    RolePermission,
    Tenant,
    TenantModule,
    User,
)
from corebase.core.permissions import CORE_PERMISSION_KEYS
from corebase.core.security import hash_password


@dataclass(frozen=True, slots=True)
class ProvisionedTenant:
    tenant: Tenant
    company: Company
    admin_user: User
    admin_role: Role


async def provision_tenant(
    session: AsyncSession,
    *,
    slug: str,
    tenant_name: str,
    admin_email: str,
    admin_password: str,
    admin_name: str = "Administrator",
    company_code: str = "HQ",
    company_name: str | None = None,
    currency: str = "AZN",
    country_code: str = "AZ",
    tax_id: str | None = None,
    tax_regime: str = "simplified",
    legal_address: str | None = None,
    bank_name: str | None = None,
    iban: str | None = None,
    swift: str | None = None,
    enable_modules: Mapping[str, Sequence[str]] | None = None,
) -> ProvisionedTenant:
    """Provision a new tenant atomically under forced RLS.

    Tenant row insertion uses the privileged migrator role because ``corebase_app``
    has ``INSERT`` revoked on the global ``tenants`` table.
    """
    mig_factory = get_migrator_session_factory()
    async with mig_factory() as mig_session:
        tenant = Tenant(slug=slug.strip().lower(), name=tenant_name.strip())
        mig_session.add(tenant)
        await mig_session.commit()
        await mig_session.refresh(tenant)

    await set_tenant_context(session, tenant.id)

    company = Company(
        tenant_id=tenant.id,
        code=company_code.strip().upper(),
        name=(company_name or tenant_name).strip(),
        currency=currency.strip().upper(),
        country_code=country_code.strip().upper(),
        tax_id=tax_id.strip() if tax_id else None,
        tax_regime=tax_regime,
        legal_address=legal_address.strip() if legal_address else None,
        bank_name=bank_name.strip() if bank_name else None,
        iban=iban.strip() if iban else None,
        swift=swift.strip() if swift else None,
    )
    session.add(company)

    admin_role = Role(
        tenant_id=tenant.id,
        name="Tenant Admin",
        description="Full administrative access to core platform settings",
        is_system=True,
    )
    session.add(admin_role)
    await session.flush()

    granted_keys = set(CORE_PERMISSION_KEYS)
    if enable_modules:
        for mod_key, mod_perms in enable_modules.items():
            clean_perms = sorted(set(mod_perms))
            session.add(
                TenantModule(
                    tenant_id=tenant.id,
                    module_key=mod_key.strip().lower(),
                    is_enabled=True,
                    consented_permissions=clean_perms,
                )
            )
            granted_keys.update(clean_perms)

    for perm_key in sorted(granted_keys):
        session.add(
            RolePermission(
                tenant_id=tenant.id,
                role_id=admin_role.id,
                permission_key=perm_key,
            )
        )

    admin_user = User(
        tenant_id=tenant.id,
        email=admin_email.strip().lower(),
        display_name=admin_name.strip(),
        password_hash=hash_password(admin_password),
    )
    session.add(admin_user)
    await session.flush()

    session.add(
        RoleAssignment(
            tenant_id=tenant.id,
            user_id=admin_user.id,
            role_id=admin_role.id,
            scope_type="tenant",
            scope_id=None,
        )
    )

    AuditService.record(
        session,
        tenant_id=tenant.id,
        actor_id=admin_user.id,
        action="core.tenant.provisioned",
        resource_type="tenant",
        resource_id=tenant.id,
        payload={"slug": tenant.slug, "company_code": company.code},
    )

    await session.commit()
    return ProvisionedTenant(
        tenant=tenant,
        company=company,
        admin_user=admin_user,
        admin_role=admin_role,
    )
