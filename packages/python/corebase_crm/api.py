"""CRM HTTP API — §30 Phase 3, mounted by the composition root (ADR-0019).

Same conventions as the Platform Core and Foundation APIs:
- session auth through the ONE ``get_security_context`` (server-derived
  tenant — client-supplied tenant/company ids are structurally impossible:
  closed schemas, extra="forbid");
- every route authorizes through ``require_permission`` → PolicyService
  (INV-15/INV-21 single choke point);
- bounded pagination; validation → 422, state conflicts → 409, absent → 404,
  denials → 403 (never 500 for domain errors);
- responses carry the service-created persisted IDs.
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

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
from corebase_platform import Actor

from .activities import ACTIVITY_MANAGE, ACTIVITY_READ, CrmActivityError, CrmActivityService
from .contacts import CONTACT_MANAGE, CONTACT_READ, CrmContactError, CrmContactService
from .deals import DEAL_MANAGE, DEAL_READ, CrmDealError, CrmDealService, resolve_expected_value
from .leads import LEAD_MANAGE, LEAD_READ, CrmLeadError, CrmLeadService
from .reporting import router as reporting_router

CRM_PREFIX = "/crm"


def _crm_error(exc: ValueError) -> HTTPException:
    """Map CRM domain errors to transport semantics (never 500, never leak)."""
    if isinstance(exc, (CrmContactError, CrmLeadError, CrmDealError, CrmActivityError)):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return HTTPException(status.HTTP_409_CONFLICT, "request conflicts with CRM state")


def _actor(ctx: SecurityContext) -> Actor:
    return Actor(type="user", id=str(ctx.user_id))


# --- schemas (closed; no mass assignment) -------------------------------------


class ContactCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    party_id: UUID
    display_name: str = Field(min_length=1, max_length=300)
    account_party_id: UUID | None = None


class ContactOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    party_id: str
    display_name: str
    account_party_id: str | None
    owner_user_id: str | None
    deactivated: bool
    created_at: str


class LeadCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=300)
    source: str | None = Field(default=None, max_length=100)


class LeadOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    display_name: str
    source: str | None
    status: str
    party_id: str | None
    contact_id: str | None
    owner_user_id: str | None
    qualified_at: str | None
    disqualified_at: str | None
    created_at: str


class DisqualifyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=500)


class QualifyOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lead_id: str
    party_id: str
    contact_id: str


class DealCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    party_id: UUID
    stage: str = Field(default="new", min_length=1, max_length=50)
    #: Exact decimal STRING — floats can never carry an exact amount (INV-09).
    expected_value: str | None = Field(default=None, min_length=1, max_length=60)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    lead_id: UUID | None = None

    @model_validator(mode="after")
    def _value_currency_invariant(self) -> "DealCreateBody":
        """M-1/M-2: the ONE canonical invariant at the API boundary too.

        ``resolve_expected_value`` enforces NULL-IFF-NULL pairing (no silent
        dropping of either field) and the exact NUMERIC(20,6) magnitude/scale
        rules, so an unrepresentable amount is 422 here — never a database
        overflow, never a 500. The service re-applies the same function, so
        non-FastAPI callers are equally protected.
        """
        resolve_expected_value(self.expected_value, self.currency)
        return self


class DealOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    party_id: str
    lead_id: str | None
    stage: str
    status: str
    expected_value: str | None
    currency: str | None
    owner_user_id: str | None
    closed_at: str | None
    created_at: str


class StageBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str = Field(min_length=1, max_length=50)


class CloseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: str = Field(pattern="^(won|lost)$")


class ActivityCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_type: str = Field(pattern="^(deal|contact|lead)$")
    subject_id: UUID
    subject_title: str = Field(min_length=1, max_length=300)
    kind: str = Field(default="note", min_length=1, max_length=50)
    body: str | None = Field(default=None, max_length=5000)


class ActivityOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    subject_type: str
    subject_id: str | None
    kind: str
    subject_title: str
    body: str | None
    owner_user_id: str | None
    created_at: str


router_crm = APIRouter(prefix=CRM_PREFIX, tags=["crm"])
router_crm.include_router(reporting_router, prefix="")


# --- contacts -----------------------------------------------------------------


@router_crm.post("/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
async def create_contact(
    body: ContactCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(CONTACT_MANAGE))],
) -> ContactOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = CrmContactService(session)
        try:
            contact_id = await service.create_contact(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                party_id=body.party_id,
                display_name=body.display_name,
                account_party_id=body.account_party_id,
            )
            row = await service.get_contact(contact_id)
        except CrmContactError as exc:
            raise _crm_error(exc) from exc
    assert row is not None
    return ContactOut(**row)


@router_crm.get("/contacts", response_model=list[ContactOut])
async def list_contacts(
    ctx: Annotated[SecurityContext, Depends(require_permission(CONTACT_READ))],
    page: Annotated[Page, Depends(Page)],
    related_party_id: Annotated[UUID | None, Query()] = None,
    q: Annotated[str, Query(max_length=200)] = "",
    active: bool | None = None,
    newest: bool = False,
) -> list[ContactOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await CrmContactService(session).list_contacts(
            limit=page.limit,
            offset=page.offset,
            related_party_id=related_party_id,
            q=q,
            active=active,
            newest=newest,
        )
    return [ContactOut(**r) for r in rows]


@router_crm.get("/contacts/{contact_id}", response_model=ContactOut)
async def get_contact(
    contact_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(CONTACT_READ))],
) -> ContactOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await CrmContactService(session).get_contact(contact_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "contact not found")
    return ContactOut(**row)


@router_crm.post("/contacts/{contact_id}/deactivate", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_contact(
    contact_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(CONTACT_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await CrmContactService(session).deactivate_contact(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                contact_id=contact_id,
            )
        except CrmContactError as exc:
            raise _crm_error(exc) from exc


# --- leads --------------------------------------------------------------------


@router_crm.post("/leads", response_model=LeadOut, status_code=status.HTTP_201_CREATED)
async def create_lead(
    body: LeadCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(LEAD_MANAGE))],
) -> LeadOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = CrmLeadService(session)
        try:
            lead_id = await service.create_lead(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                display_name=body.display_name,
                source=body.source,
            )
            row = await service.get_lead(lead_id)
        except CrmLeadError as exc:
            raise _crm_error(exc) from exc
    assert row is not None
    return LeadOut(**row)


@router_crm.get("/leads", response_model=list[LeadOut])
async def list_leads(
    ctx: Annotated[SecurityContext, Depends(require_permission(LEAD_READ))],
    page: Annotated[Page, Depends(Page)],
) -> list[LeadOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await CrmLeadService(session).list_leads(limit=page.limit, offset=page.offset)
    return [LeadOut(**r) for r in rows]


@router_crm.get("/leads/{lead_id}", response_model=LeadOut)
async def get_lead(
    lead_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(LEAD_READ))],
) -> LeadOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await CrmLeadService(session).get_lead(lead_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "lead not found")
    return LeadOut(**row)


@router_crm.post("/leads/{lead_id}/qualify", response_model=QualifyOut)
async def qualify_lead(
    lead_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(LEAD_MANAGE))],
) -> QualifyOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            result = await CrmLeadService(session).qualify_lead(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                lead_id=lead_id,
            )
        except CrmLeadError as exc:
            raise _crm_error(exc) from exc
    return QualifyOut(lead_id=str(lead_id), **result)


@router_crm.post("/leads/{lead_id}/disqualify", status_code=status.HTTP_204_NO_CONTENT)
async def disqualify_lead(
    lead_id: UUID,
    body: DisqualifyBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(LEAD_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await CrmLeadService(session).disqualify_lead(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                lead_id=lead_id,
                reason=body.reason,
            )
        except CrmLeadError as exc:
            raise _crm_error(exc) from exc


# --- deals --------------------------------------------------------------------


@router_crm.post("/deals", response_model=DealOut, status_code=status.HTTP_201_CREATED)
async def create_deal(
    body: DealCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(DEAL_MANAGE))],
) -> DealOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = CrmDealService(session)
        try:
            deal_id = await service.create_deal(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                title=body.title,
                party_id=body.party_id,
                stage=body.stage,
                expected_value=body.expected_value,
                currency=body.currency,
                lead_id=body.lead_id,
            )
            row = await service.get_deal(deal_id)
        except CrmDealError as exc:
            raise _crm_error(exc) from exc
    assert row is not None
    return DealOut(**row)


@router_crm.get("/deals", response_model=list[DealOut])
async def list_deals(
    ctx: Annotated[SecurityContext, Depends(require_permission(DEAL_READ))],
    page: Annotated[Page, Depends(Page)],
    party_id: Annotated[UUID | None, Query()] = None,
    q: Annotated[str, Query(max_length=200)] = "",
    status: Literal["open", "won", "lost"] | None = None,
    stage: Annotated[str | None, Query(max_length=50)] = None,
    newest: bool = False,
) -> list[DealOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await CrmDealService(session).list_deals(
            limit=page.limit,
            offset=page.offset,
            party_id=party_id,
            q=q,
            status=status,
            stage=stage,
            newest=newest,
        )
    return [DealOut(**r) for r in rows]


@router_crm.get("/deals/{deal_id}", response_model=DealOut)
async def get_deal(
    deal_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(DEAL_READ))],
) -> DealOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await CrmDealService(session).get_deal(deal_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "deal not found")
    return DealOut(**row)


@router_crm.post("/deals/{deal_id}/stage", status_code=status.HTTP_204_NO_CONTENT)
async def move_stage(
    deal_id: UUID,
    body: StageBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(DEAL_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await CrmDealService(session).move_stage(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                deal_id=deal_id,
                stage=body.stage,
            )
        except CrmDealError as exc:
            raise _crm_error(exc) from exc


@router_crm.post("/deals/{deal_id}/close", status_code=status.HTTP_204_NO_CONTENT)
async def close_deal(
    deal_id: UUID,
    body: CloseBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(DEAL_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await CrmDealService(session).close_deal(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                deal_id=deal_id,
                outcome=body.outcome,
            )
        except CrmDealError as exc:
            raise _crm_error(exc) from exc


# --- activities ---------------------------------------------------------------


@router_crm.post("/activities", response_model=ActivityOut, status_code=status.HTTP_201_CREATED)
async def log_activity(
    body: ActivityCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ACTIVITY_MANAGE))],
) -> ActivityOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = CrmActivityService(session)
        try:
            activity_id = await service.log_activity(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                subject_type=body.subject_type,
                subject_id=body.subject_id,
                subject_title=body.subject_title,
                kind=body.kind,
                body=body.body,
            )
            rows = await service.list_activities(
                subject_type=body.subject_type, subject_id=body.subject_id
            )
        except CrmActivityError as exc:
            raise _crm_error(exc) from exc
    for r in rows:
        if r["id"] == str(activity_id):
            return ActivityOut(**r)
    raise HTTPException(status.HTTP_409_CONFLICT, "activity logging failed")  # pragma: no cover


@router_crm.get("/activities", response_model=list[ActivityOut])
async def list_activities(
    ctx: Annotated[SecurityContext, Depends(require_permission(ACTIVITY_READ))],
    subject_type: Annotated[str, Query(pattern="^(deal|contact|lead)$")],
    subject_id: Annotated[UUID, Query()],
    page: Annotated[Page, Depends(Page)],
) -> list[ActivityOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        try:
            rows = await CrmActivityService(session).list_activities(
                subject_type=subject_type,
                subject_id=subject_id,
                limit=page.limit,
                offset=page.offset,
            )
        except CrmActivityError as exc:
            raise _crm_error(exc) from exc
    return [ActivityOut(**r) for r in rows]


__all__ = ["CRM_PREFIX", "router_crm"]
