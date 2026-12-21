"""Core services for Legal Companies, Branches, and Shared Parties."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Branch, Company, Party
from corebase.core.policy import Actor, PolicyService
from corebase.core.schemas import (
    BranchCreate,
    CompanyCreate,
    CompanyUpdate,
    PartyCreate,
    PartyUpdate,
)

MAX_PAGE_LIMIT = 100


def _clamp_pagination(limit: int, offset: int) -> tuple[int, int]:
    return max(1, min(limit, MAX_PAGE_LIMIT)), max(0, offset)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_companies(
    session: AsyncSession,
    actor: Actor,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Company], int]:
    await PolicyService.require(session, actor, "core.company.read")
    limit, offset = _clamp_pagination(limit, offset)
    total = int((await session.scalar(select(func.count(Company.id)))) or 0)
    rows = list(
        (
            await session.scalars(
                select(Company)
                .order_by(Company.name.asc(), Company.id.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def create_company(
    session: AsyncSession,
    actor: Actor,
    data: CompanyCreate,
) -> Company:
    await PolicyService.require(session, actor, "core.company.write")
    company = Company(
        tenant_id=actor.tenant_id,
        code=data.code.upper(),
        name=data.name,
        currency=data.currency,
        country_code=data.country_code,
        tax_id=data.tax_id,
        tax_regime=data.tax_regime,
        is_vat_payer=data.is_vat_payer or data.tax_regime == "vat",
        voen_type=data.voen_type,
        accounting_method=data.accounting_method,
        legal_address=data.legal_address,
        bank_name=data.bank_name,
        iban=data.iban,
        swift=data.swift,
        require_four_eyes=data.require_four_eyes,
    )
    session.add(company)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Company code '{data.code.upper()}' already exists.") from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.company.created",
        resource_type="company",
        resource_id=company.id,
        payload={"code": company.code, "name": company.name, "currency": company.currency},
    )
    await session.commit()
    return company


async def update_company(
    session: AsyncSession,
    actor: Actor,
    company_id: UUID,
    data: CompanyUpdate,
) -> Company:
    await PolicyService.require(session, actor, "core.company.write", company_id=company_id)
    company = await session.scalar(
        select(Company).where(Company.id == company_id).with_for_update()
    )
    if company is None:
        raise NotFoundError("Company not found.")
    if company.version != data.version:
        raise ConflictError("Company was modified concurrently; reload and retry.")

    changes: dict[str, object] = {}
    non_nullable = {
        "name",
        "tax_regime",
        "is_vat_payer",
        "accounting_method",
        "is_active",
        "require_four_eyes",
    }
    for field in (
        "name",
        "tax_id",
        "tax_regime",
        "is_vat_payer",
        "voen_type",
        "accounting_method",
        "legal_address",
        "bank_name",
        "iban",
        "swift",
        "require_four_eyes",
        "is_active",
    ):
        if field in data.model_fields_set:
            val = getattr(data, field)
            if field in non_nullable and val is None:
                continue
            setattr(company, field, val)
            changes[field] = val
    company.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.company.updated",
        resource_type="company",
        resource_id=company.id,
        payload={"version": company.version, "changes": changes},
    )
    await session.commit()
    return company


async def list_branches(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Branch], int]:
    await PolicyService.require(session, actor, "core.company.read", company_id=company_id)
    limit, offset = _clamp_pagination(limit, offset)
    base = select(Branch)
    count_q = select(func.count(Branch.id))
    if company_id is not None:
        base = base.where(Branch.company_id == company_id)
        count_q = count_q.where(Branch.company_id == company_id)
    total = int((await session.scalar(count_q)) or 0)
    rows = list(
        (
            await session.scalars(
                base.order_by(Branch.name.asc(), Branch.id.asc()).limit(limit).offset(offset)
            )
        ).all()
    )
    return rows, total


async def create_branch(
    session: AsyncSession,
    actor: Actor,
    data: BranchCreate,
) -> Branch:
    await PolicyService.require(session, actor, "core.company.write", company_id=data.company_id)
    company = await session.get(Company, data.company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    branch = Branch(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        code=data.code.upper(),
        name=data.name,
    )
    session.add(branch)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Branch code '{data.code.upper()}' already exists.") from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.branch.created",
        resource_type="branch",
        resource_id=branch.id,
        payload={"company_id": str(branch.company_id), "code": branch.code},
    )
    await session.commit()
    return branch


async def list_parties(
    session: AsyncSession,
    actor: Actor,
    *,
    search: str | None = None,
    is_customer: bool | None = None,
    is_vendor: bool | None = None,
    include_inactive: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Party], int]:
    await PolicyService.require(session, actor, "core.party.read")
    limit, offset = _clamp_pagination(limit, offset)

    filters: list[ColumnElement[bool]] = []
    if not include_inactive:
        filters.append(Party.is_active.is_(True))
    if is_customer is not None:
        filters.append(Party.is_customer.is_(is_customer))
    if is_vendor is not None:
        filters.append(Party.is_vendor.is_(is_vendor))
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        filters.append(
            or_(
                Party.name.ilike(pattern, escape="\\"),
                Party.code.ilike(pattern, escape="\\"),
                Party.email.ilike(pattern, escape="\\"),
            )
        )

    total = int((await session.scalar(select(func.count(Party.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(Party)
                .where(*filters)
                .order_by(Party.name.asc(), Party.id.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def get_party(session: AsyncSession, actor: Actor, party_id: UUID) -> Party:
    await PolicyService.require(session, actor, "core.party.read")
    party = await session.get(Party, party_id)
    if party is None:
        raise NotFoundError("Party not found.")
    return party


async def create_party(session: AsyncSession, actor: Actor, data: PartyCreate) -> Party:
    await PolicyService.require(session, actor, "core.party.write")
    party = Party(
        tenant_id=actor.tenant_id,
        party_type=data.party_type,
        code=data.code,
        name=data.name,
        email=data.email,
        phone=data.phone,
        tax_id=data.tax_id,
        legal_address=data.legal_address,
        bank_name=data.bank_name,
        iban=data.iban,
        swift=data.swift,
        private_note=data.private_note,
        is_customer=data.is_customer,
        is_vendor=data.is_vendor,
    )
    session.add(party)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.party.created",
        resource_type="party",
        resource_id=party.id,
        payload={"name": party.name, "party_type": party.party_type},
    )
    await session.commit()
    return party


async def update_party(
    session: AsyncSession,
    actor: Actor,
    party_id: UUID,
    data: PartyUpdate,
) -> Party:
    await PolicyService.require(session, actor, "core.party.write")
    party = await session.scalar(select(Party).where(Party.id == party_id).with_for_update())
    if party is None:
        raise NotFoundError("Party not found.")
    if party.version != data.version:
        raise ConflictError("Party was modified concurrently; reload and retry.")

    changes: dict[str, object] = {}
    non_nullable_party = {"name", "is_customer", "is_vendor", "is_active"}
    for field in (
        "name",
        "code",
        "email",
        "phone",
        "tax_id",
        "legal_address",
        "bank_name",
        "iban",
        "swift",
        "private_note",
        "is_customer",
        "is_vendor",
        "is_active",
    ):
        if field in data.model_fields_set:
            val = getattr(data, field)
            if field in non_nullable_party and val is None:
                continue
            setattr(party, field, val)
            changes[field] = val
    party.version += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.party.updated",
        resource_type="party",
        resource_id=party.id,
        payload={"version": party.version, "changes": changes},
    )
    await session.commit()
    return party
