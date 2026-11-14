"""Business Foundation API — Phase 2 (ADR-0019/0020/0021, directive I4).

HTTP surface for the foundation primitives. Conventions (identical to the
Platform Core API):

- session auth through the ONE ``get_security_context`` (server-derived
  tenant — never client input);
- every route authorizes through PolicyService via ``require_permission``
  (INV-15/INV-21 — the single authorization choke point);
- every request runs inside the actor's tenant context (RLS-scoped sessions);
- bounded pagination on collections (§56);
- errors: validation → 422, state conflicts → 409, denials → 403 (never 500);
- mass-assignment safety: request models are ``extra="forbid"`` closed
  schemas with explicitly validated fields.

Composition (ADR-0019): the core's ``create_app`` never imports this package
(INV-01); a deployment's composition root mounts these routers explicitly::

    create_app(extra_routers=corebase_business_foundation.foundation_routers())
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from corebase_core import (
    AuditService,
    Page,
    PolicyService,
    SecurityContext,
    get_security_context,
    get_settings,
    require_permission,
    tenant_session,
)

from .imports import router as imports_router
from .parties import (
    PARTY_MANAGE,
    PARTY_READ,
    PartyError,
    PartyNotFoundError,
    PartyService,
)
from .units import UNIT_MANAGE, UNIT_READ, UnitError, UnitService

PARTIES_PREFIX = "/foundation/parties"
UNITS_PREFIX = "/foundation/units"


def _party_conflict(exc: PartyError) -> HTTPException:
    """Map party errors to their precise transport semantics:

    - absent resource -> 404 (indistinguishable from another tenant's resource
      by design - RLS gives no cross-tenant oracle);
    - deactivated-party references -> 409 (state conflict, ADR-0021 §8);
    - every other contract violation -> 409 (never 500, never 403).
    """
    if isinstance(exc, PartyNotFoundError):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


def _unit_conflict(exc: UnitError) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


# --- parties -----------------------------------------------------------------


class PartyCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    party_kind: str = Field(pattern="^(person|organization)$")
    name: str = Field(min_length=1, max_length=300)


class PartyOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    party_kind: str
    name: str
    deactivated: bool
    created_at: str


class RoleAssignBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str = Field(min_length=1, max_length=100)


class RoleOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str
    created_at: str


class IdentifierBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_type: str = Field(min_length=1, max_length=50)
    value: str = Field(min_length=1, max_length=200)


class IdentifierOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_type: str
    value: str
    created_at: str


class RelationshipBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_party_id: UUID
    to_party_id: UUID
    relationship_type: str = Field(min_length=1, max_length=100)


class RelationshipOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    from_party_id: str
    to_party_id: str
    relationship_type: str


class ContactPointBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(pattern="^(email|phone|web|other)$")
    value: str = Field(min_length=1, max_length=320)
    purpose: str = Field(default="default", min_length=1, max_length=100)


class ContactPointOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: str
    value: str
    purpose: str
    deactivated: bool


class AddressBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lines: list[str] = Field(default_factory=list, max_length=20)
    postal_code: str | None = Field(default=None, max_length=20)
    locality: str | None = Field(default=None, max_length=200)
    region: str | None = Field(default=None, max_length=200)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)

    def is_empty(self) -> bool:
        return not (self.lines or self.postal_code or self.locality or self.region)


class AddressOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    lines: list[str]
    postal_code: str | None
    locality: str | None
    region: str | None
    country_code: str | None
    deactivated: bool


router_parties = APIRouter(prefix=PARTIES_PREFIX, tags=["foundation: parties"])
router_parties.include_router(imports_router)


@router_parties.post("", response_model=PartyOut, status_code=status.HTTP_201_CREATED)
async def create_party(
    body: PartyCreateRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PARTY_MANAGE))],
) -> PartyOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            party_id = await PartyService(session).create_party(
                tenant_id=ctx.tenant_id,
                policy=policy,
                party_kind=body.party_kind,
                name=body.name,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
            )
            row = await PartyService(session).get_party(party_id)
        except PartyError as exc:
            raise _party_conflict(exc) from exc
    assert row is not None
    return PartyOut(**row)


@router_parties.get("", response_model=list[PartyOut])
async def list_parties(
    ctx: Annotated[SecurityContext, Depends(require_permission(PARTY_READ))],
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str, Query(max_length=200)] = "",
    party_kind: Literal["person", "organization"] | None = None,
    active: bool | None = None,
    newest: bool = False,
) -> list[PartyOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await PartyService(session).list_parties(
            limit=page.limit,
            offset=page.offset,
            q=q,
            party_kind=party_kind,
            active=active,
            newest=newest,
        )
    return [PartyOut(**r) for r in rows]


@router_parties.get("/{party_id}", response_model=PartyOut)
async def get_party(
    party_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(PARTY_READ))],
) -> PartyOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await PartyService(session).get_party(party_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "party not found")
    return PartyOut(**row)


@router_parties.post("/{party_id}/deactivate", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_party(
    party_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PARTY_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await PartyService(session).deactivate_party(
                tenant_id=ctx.tenant_id,
                policy=policy,
                party_id=party_id,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
            )
        except PartyError as exc:
            raise _party_conflict(exc) from exc


@router_parties.post("/{party_id}/reactivate", status_code=status.HTTP_204_NO_CONTENT)
async def reactivate_party(
    party_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PARTY_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await PartyService(session).reactivate_party(
                tenant_id=ctx.tenant_id,
                policy=policy,
                party_id=party_id,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
            )
        except PartyError as exc:
            raise _party_conflict(exc) from exc


@router_parties.post(
    "/{party_id}/roles", response_model=RoleOut, status_code=status.HTTP_201_CREATED
)
async def assign_role(
    party_id: UUID,
    body: RoleAssignBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PARTY_MANAGE))],
) -> RoleOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = PartyService(session)
        try:
            await service.assign_role(
                tenant_id=ctx.tenant_id,
                policy=policy,
                party_id=party_id,
                role=body.role,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
            )
            roles = await service.list_roles(party_id)
        except PartyError as exc:
            raise _party_conflict(exc) from exc
    for r in roles:
        if r["role"] == body.role:
            return RoleOut(**r)
    raise HTTPException(status.HTTP_409_CONFLICT, "role assignment failed")  # pragma: no cover


@router_parties.get("/{party_id}/roles", response_model=list[RoleOut])
async def list_roles(
    party_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(PARTY_READ))],
) -> list[RoleOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        roles = await PartyService(session).list_roles(party_id)
    return [RoleOut(**r) for r in roles]


@router_parties.post(
    "/{party_id}/identifiers", response_model=IdentifierOut, status_code=status.HTTP_201_CREATED
)
async def add_identifier(
    party_id: UUID,
    body: IdentifierBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PARTY_MANAGE))],
) -> IdentifierOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = PartyService(session)
        try:
            await service.add_identifier(
                tenant_id=ctx.tenant_id,
                policy=policy,
                party_id=party_id,
                id_type=body.id_type,
                value=body.value,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
            )
            identifiers = await service.list_identifiers(party_id)
        except PartyError as exc:
            raise _party_conflict(exc) from exc
    for i in identifiers:
        if i["id_type"] == body.id_type and i["value"] == body.value:
            return IdentifierOut(**i)
    raise HTTPException(
        status.HTTP_409_CONFLICT, "identifier registration failed"
    )  # pragma: no cover


@router_parties.get("/{party_id}/identifiers", response_model=list[IdentifierOut])
async def list_identifiers(
    party_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(PARTY_READ))],
) -> list[IdentifierOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        identifiers = await PartyService(session).list_identifiers(party_id)
    return [IdentifierOut(**i) for i in identifiers]


@router_parties.post(
    "/{party_id}/relationships", response_model=RelationshipOut, status_code=status.HTTP_201_CREATED
)
async def add_relationship(
    party_id: UUID,
    body: RelationshipBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PARTY_MANAGE))],
) -> RelationshipOut:
    if body.from_party_id != party_id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "from_party_id must match the path party",
        )
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            relationship_id = await PartyService(session).add_relationship(
                tenant_id=ctx.tenant_id,
                policy=policy,
                from_party_id=body.from_party_id,
                to_party_id=body.to_party_id,
                relationship_type=body.relationship_type,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
            )
        except PartyError as exc:
            raise _party_conflict(exc) from exc
    # The response ID is the persisted relationship's own UUID — never the
    # path party id.
    return RelationshipOut(
        id=str(relationship_id),
        from_party_id=str(body.from_party_id),
        to_party_id=str(body.to_party_id),
        relationship_type=body.relationship_type,
    )


@router_parties.post(
    "/{party_id}/contact-points",
    response_model=ContactPointOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_contact_point(
    party_id: UUID,
    body: ContactPointBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PARTY_MANAGE))],
) -> ContactPointOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = PartyService(session)
        try:
            contact_id = await service.add_contact_point(
                tenant_id=ctx.tenant_id,
                policy=policy,
                party_id=party_id,
                kind=body.kind,
                value=body.value,
                purpose=body.purpose,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
            )
            contacts = await service.list_contact_points(party_id)
        except PartyError as exc:
            raise _party_conflict(exc) from exc
    # Exact created-row identity: the service-returned UUID is the persisted
    # primary key (no ordering heuristic — contact points carry no uniqueness
    # constraint, so kind/value/purpose matching could select an older row).
    for c in contacts:
        if c["id"] == str(contact_id):
            return ContactPointOut(**c)
    raise HTTPException(
        status.HTTP_409_CONFLICT, "contact point registration failed"
    )  # pragma: no cover


@router_parties.get("/{party_id}/contact-points", response_model=list[ContactPointOut])
async def list_contact_points(
    party_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(PARTY_READ))],
) -> list[ContactPointOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        contacts = await PartyService(session).list_contact_points(party_id)
    return [ContactPointOut(**c) for c in contacts]


@router_parties.post(
    "/{party_id}/contact-points/{contact_point_id}/deactivate",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def deactivate_contact_point(
    party_id: UUID,
    contact_point_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PARTY_MANAGE))],
) -> None:
    """Deactivate one reachability entry (lifecycle, never delete)."""
    del party_id  # scoping path segment; the target is contact_point_id
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await PartyService(session).deactivate_contact_point(
                tenant_id=ctx.tenant_id,
                policy=policy,
                contact_point_id=contact_point_id,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
            )
        except PartyError as exc:
            raise _party_conflict(exc) from exc


@router_parties.post(
    "/{party_id}/addresses", response_model=AddressOut, status_code=status.HTTP_201_CREATED
)
async def add_address(
    party_id: UUID,
    body: AddressBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PARTY_MANAGE))],
) -> AddressOut:
    if body.is_empty():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "address requires at least one component",
        )
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = PartyService(session)
        try:
            address_id = await service.add_address(
                tenant_id=ctx.tenant_id,
                policy=policy,
                party_id=party_id,
                lines=body.lines,
                postal_code=body.postal_code,
                locality=body.locality,
                region=body.region,
                country_code=body.country_code,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
            )
            addresses = await service.list_addresses(party_id)
        except PartyError as exc:
            raise _party_conflict(exc) from exc
    # Exact created-row identity: match the service-returned UUID against the
    # persisted primary key — with multiple existing addresses, "last list
    # entry" could select a different row.
    for a in addresses:
        if a["id"] == str(address_id):
            return AddressOut(**a)
    raise HTTPException(status.HTTP_409_CONFLICT, "address registration failed")  # pragma: no cover


@router_parties.get("/{party_id}/addresses", response_model=list[AddressOut])
async def list_addresses(
    party_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(PARTY_READ))],
) -> list[AddressOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        addresses = await PartyService(session).list_addresses(party_id)
    return [AddressOut(**a) for a in addresses]


@router_parties.post(
    "/{party_id}/addresses/{address_id}/deactivate",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def deactivate_address(
    party_id: UUID,
    address_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PARTY_MANAGE))],
) -> None:
    """Deactivate one address (lifecycle, never delete)."""
    del party_id  # scoping path segment; the target is address_id
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await PartyService(session).deactivate_address(
                tenant_id=ctx.tenant_id,
                policy=policy,
                address_id=address_id,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
            )
        except PartyError as exc:
            raise _party_conflict(exc) from exc


# --- units of measure ---------------------------------------------------------


class UnitBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=50)
    dimension: str = Field(min_length=1, max_length=50)


class UnitOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    dimension: str


class ConversionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_code: str = Field(min_length=1, max_length=50)
    to_code: str = Field(min_length=1, max_length=50)
    #: Exact decimal string — floats can never carry an exact factor.
    factor: str = Field(min_length=1, max_length=60)


class ConversionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_code: str
    to_code: str
    converted_amount: str


class ConvertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: str = Field(min_length=1, max_length=60)
    from_code: str = Field(min_length=1, max_length=50)
    to_code: str = Field(min_length=1, max_length=50)


router_units = APIRouter(prefix=UNITS_PREFIX, tags=["foundation: units"])


@router_units.post("", status_code=status.HTTP_201_CREATED)
async def define_unit(
    body: UnitBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(UNIT_MANAGE))],
) -> dict[str, str]:
    """Declare (or fetch) a unit of measure — open dimension vocabulary."""
    del policy  # authorization enforced by the dependency above
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            unit_id = await UnitService(session).define_unit(
                tenant_id=ctx.tenant_id, code=body.code, dimension=body.dimension
            )
        except UnitError as exc:
            raise _unit_conflict(exc) from exc
    return {"id": str(unit_id), "code": body.code, "dimension": body.dimension}


@router_units.post("/conversions", status_code=status.HTTP_201_CREATED)
async def define_conversion(
    body: ConversionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(UNIT_MANAGE))],
) -> dict[str, str]:
    """Declare an explicit conversion edge (factor supplied as exact decimal
    string — floats can never carry an exact factor)."""
    del policy  # authorization enforced by the dependency above
    from decimal import Decimal, InvalidOperation

    try:
        factor = Decimal(body.factor)
    except (InvalidOperation, AttributeError) as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "factor must be a decimal string",
        ) from exc
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            edge_id = await UnitService(session).define_conversion(
                tenant_id=ctx.tenant_id,
                from_code=body.from_code,
                to_code=body.to_code,
                factor=factor,
            )
        except UnitError as exc:
            raise _unit_conflict(exc) from exc
    return {"id": str(edge_id)}


@router_units.post("/convert", response_model=ConversionOut)
async def convert_amount(
    body: ConvertRequest,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(UNIT_READ))],
) -> ConversionOut:
    """Convert an exact decimal amount through the tenant's explicit edges."""
    del policy  # authorization enforced by the dependency above
    from decimal import Decimal, InvalidOperation

    try:
        amount = Decimal(body.amount)
    except (InvalidOperation, AttributeError) as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "amount must be a decimal string",
        ) from exc
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        try:
            result = await UnitService(session).convert(
                tenant_id=ctx.tenant_id,
                amount=amount,
                from_code=body.from_code,
                to_code=body.to_code,
            )
        except UnitError as exc:
            raise _unit_conflict(exc) from exc
    return ConversionOut(
        from_code=body.from_code, to_code=body.to_code, converted_amount=str(result)
    )


def foundation_routers() -> tuple[APIRouter, ...]:
    """Routers to mount through ``create_app(extra_routers=...)`` (ADR-0019)."""
    return (router_parties, router_units)


__all__ = [
    "PARTIES_PREFIX",
    "UNITS_PREFIX",
    "foundation_routers",
    "router_parties",
    "router_units",
]
