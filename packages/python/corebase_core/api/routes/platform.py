"""Platform-core read/lifecycle routes: tenancy, audit, events (§12, §54, §56).

Tenancy: organizations/companies/branches under the caller's tenant. The
company binds the country-pack seam (ADR-0008) — the core stores the pack id
and contains zero country logic.

Audit: tenant-scoped read (RLS) + on-demand hash-chain verification
(security-sensitive events must chain — §54).

Events: read-only view of the tenant's outbox (envelope inspection).
"""

import json
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from ...audit import verify_chain
from ...db import tenant_session
from ...settings import get_settings
from ..pagination import Page
from ..security import SecurityContext, require_permission

router = APIRouter(tags=["tenancy", "audit", "events"])


# --------------------------------------------------------------------------
# Tenancy: organizations / companies / branches
# --------------------------------------------------------------------------


class OrganizationOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str


class CompanyOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    organization_id: str | None
    name: str
    country_pack: str | None
    currency: str | None


class BranchOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    company_id: str
    name: str


class OrganizationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)


class CompanyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    organization_id: UUID | None = None
    #: Country-pack binding (fiscal resolution happens ONLY here — ADR-0008).
    country_pack: str | None = Field(default=None, max_length=100)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class BranchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    name: str = Field(min_length=1, max_length=200)


@router.get("/organizations", response_model=list[OrganizationOut])
async def list_organizations(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.tenancy.read"))],
    page: Annotated[Page, Depends(Page)],
) -> list[OrganizationOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, name FROM organizations"
                    " ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": page.limit, "offset": page.offset},
            )
        ).all()
    return [OrganizationOut(id=str(r[0]), name=str(r[1])) for r in rows]


@router.post("/organizations", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
async def create_organization(
    body: OrganizationCreate,
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.tenancy.manage"))],
) -> OrganizationOut:
    settings = get_settings()
    org_id = uuid4()
    async with tenant_session(settings, ctx.tenant_id) as session:
        await session.execute(
            text("INSERT INTO organizations (id, tenant_id, name) VALUES (:id, :tid, :name)"),
            {"id": str(org_id), "tid": str(ctx.tenant_id), "name": body.name},
        )
    return OrganizationOut(id=str(org_id), name=body.name)


@router.get("/companies", response_model=list[CompanyOut])
async def list_companies(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.tenancy.read"))],
    page: Annotated[Page, Depends(Page)],
    company_id: UUID | None = None,
) -> list[CompanyOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, organization_id, name, country_pack, currency"
                    " FROM companies"
                    " WHERE (CAST(:cid AS uuid) IS NULL OR id = CAST(:cid AS uuid))"
                    " ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {
                    "limit": page.limit,
                    "offset": page.offset,
                    "cid": str(company_id) if company_id else None,
                },
            )
        ).all()
    return [
        CompanyOut(
            id=str(r[0]),
            organization_id=str(r[1]) if r[1] else None,
            name=str(r[2]),
            country_pack=r[3],
            currency=r[4],
        )
        for r in rows
    ]


@router.post("/companies", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
async def create_company(
    body: CompanyCreate,
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.tenancy.manage"))],
) -> CompanyOut:
    settings = get_settings()
    company_id = uuid4()
    async with tenant_session(settings, ctx.tenant_id) as session:
        if body.organization_id is not None:
            org = (
                await session.execute(
                    text("SELECT 1 FROM organizations WHERE id = :oid"),
                    {"oid": str(body.organization_id)},
                )
            ).first()
            if org is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "organization not found")
        await session.execute(
            text(
                "INSERT INTO companies (id, tenant_id, organization_id, name,"
                " country_pack, currency) VALUES (:id, :tid, :oid, :name, :pack, :cur)"
            ),
            {
                "id": str(company_id),
                "tid": str(ctx.tenant_id),
                "oid": str(body.organization_id) if body.organization_id else None,
                "name": body.name,
                "pack": body.country_pack,
                "cur": body.currency,
            },
        )
    return CompanyOut(
        id=str(company_id),
        organization_id=str(body.organization_id) if body.organization_id else None,
        name=body.name,
        country_pack=body.country_pack,
        currency=body.currency,
    )


@router.get("/branches", response_model=list[BranchOut])
async def list_branches(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.tenancy.read"))],
    page: Annotated[Page, Depends(Page)],
    company_id: UUID | None = None,
    branch_id: UUID | None = None,
) -> list[BranchOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, company_id, name FROM branches"
                    " WHERE (CAST(:cid AS uuid) IS NULL OR company_id = :cid)"
                    " AND (CAST(:bid AS uuid) IS NULL OR id = :bid)"
                    " ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {
                    "limit": page.limit,
                    "offset": page.offset,
                    "cid": str(company_id) if company_id else None,
                    "bid": str(branch_id) if branch_id else None,
                },
            )
        ).all()
    return [BranchOut(id=str(r[0]), company_id=str(r[1]), name=str(r[2])) for r in rows]


@router.post("/branches", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
async def create_branch(
    body: BranchCreate,
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.tenancy.manage"))],
) -> BranchOut:
    settings = get_settings()
    branch_id = uuid4()
    async with tenant_session(settings, ctx.tenant_id) as session:
        company = (
            await session.execute(
                text("SELECT 1 FROM companies WHERE id = :cid"),
                {"cid": str(body.company_id)},
            )
        ).first()
        if company is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "company not found")
        await session.execute(
            text(
                "INSERT INTO branches (id, tenant_id, company_id, name)"
                " VALUES (:id, :tid, :cid, :name)"
            ),
            {
                "id": str(branch_id),
                "tid": str(ctx.tenant_id),
                "cid": str(body.company_id),
                "name": body.name,
            },
        )
    return BranchOut(id=str(branch_id), company_id=str(body.company_id), name=body.name)


# --------------------------------------------------------------------------
# Audit (read + chain verification) — tenant-scoped by RLS
# --------------------------------------------------------------------------


class AuditOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    actor_type: str
    actor_id: str
    actor_on_behalf_of: str | None
    action: str
    resource_type: str
    resource_id: str | None
    context: dict[str, Any]
    occurred_at: str
    chained: bool


class ChainVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    first_broken_entry_id: str | None


@router.get("/audit", response_model=list[AuditOut])
async def read_audit(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.audit.read"))],
    page: Annotated[Page, Depends(Page)],
) -> list[AuditOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, actor_type, actor_id, actor_on_behalf_of, action,"
                    " resource_type, resource_id, context, occurred_at, chain_hash"
                    " FROM audit_log"
                    " ORDER BY occurred_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": page.limit, "offset": page.offset},
            )
        ).all()
    out: list[AuditOut] = []
    for r in rows:
        context = r[7] if isinstance(r[7], dict) else json.loads(str(r[7]))
        out.append(
            AuditOut(
                id=str(r[0]),
                actor_type=str(r[1]),
                actor_id=str(r[2]),
                actor_on_behalf_of=r[3],
                action=str(r[4]),
                resource_type=str(r[5]),
                resource_id=r[6],
                context=context,
                occurred_at=str(r[8]),
                chained=r[9] is not None,
            )
        )
    return out


@router.get("/audit/verify", response_model=ChainVerification)
async def verify_audit_chain(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.audit.read"))],
) -> ChainVerification:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        ok, broken = await verify_chain(session, ctx.tenant_id)
    return ChainVerification(ok=ok, first_broken_entry_id=broken)


# --------------------------------------------------------------------------
# Events (outbox read view)
# --------------------------------------------------------------------------


class EventOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    version: int
    payload: dict[str, Any]
    occurred_at: str
    published: bool


@router.get("/events", response_model=list[EventOut])
async def list_events(
    ctx: Annotated[SecurityContext, Depends(require_permission("corebase.tenancy.read"))],
    page: Annotated[Page, Depends(Page)],
) -> list[EventOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, name, version, payload, occurred_at, published_at"
                    " FROM event_outbox"
                    " ORDER BY occurred_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {"limit": page.limit, "offset": page.offset},
            )
        ).all()
    return [
        EventOut(
            id=str(r[0]),
            name=str(r[1]),
            version=int(r[2]),
            payload=r[3] if isinstance(r[3], dict) else json.loads(str(r[3])),
            occurred_at=str(r[4]),
            published=r[5] is not None,
        )
        for r in rows
    ]


__all__ = ["router"]
