"""Purchase HTTP API — §30 Purchase row (Phase 5), mounted by the composition root.

Same conventions as the Platform Core, Foundation, CRM, and Sales APIs:
- session auth through the ONE ``get_security_context`` (server-derived
  tenant — client-supplied tenant ids are structurally impossible: closed
  schemas, extra="forbid", no tenant/company authority fields on any body;
  ``company_id`` on orders is the ACTING fiscal company for numbering and
  is validated against this tenant's companies by FK + tenancy CHECK);
- every route authorizes through ``require_permission`` → PolicyService
  (INV-15/INV-21 single choke point);
- bounded pagination; validation → 422 (decimal parsing/magnitude at the
  schema boundary, M-NEW pattern), state conflicts → 409, absent → 404,
  denials → 403 (never 500 for domain errors);
- responses carry the service-created persisted IDs.
"""

from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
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

from .approvals import PurchaseApprovalService
from .orders import (
    ORDER_MANAGE,
    ORDER_READ,
    OrderError,
    OrderNotFoundError,
    PurchaseOrderService,
)
from .pricing import PurchasePricingError, validate_purchase_input
from .rfqs import (
    RFQ_MANAGE,
    RFQ_READ,
    PurchaseRFQService,
    RFQError,
    RFQNotFoundError,
)
from .vendors import (
    VENDOR_MANAGE,
    VENDOR_READ,
    VendorError,
    VendorNotFoundError,
    VendorService,
)

PURCHASE_PREFIX = "/purchase"

router_purchase = APIRouter(prefix=PURCHASE_PREFIX, tags=["purchase"])


def _purchase_error(exc: ValueError) -> HTTPException:
    """Map Purchase domain errors to transport semantics (never 500, never leak)."""
    if isinstance(exc, (VendorError, RFQError, OrderError, PurchasePricingError)):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return HTTPException(status.HTTP_409_CONFLICT, "request conflicts with Purchase state")


def _actor(ctx: SecurityContext) -> Actor:
    return Actor(type="user", id=str(ctx.user_id))


def _parse_decimal(raw: str, *, field: str) -> Decimal:
    """Exact decimal-string parse (422 at the schema boundary — no floats)."""
    try:
        parsed = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field} must be a decimal string") from exc
    if not parsed.is_finite():
        raise ValueError(f"{field} must be a finite decimal string")
    return parsed


# --- schemas (closed; no mass assignment) -------------------------------------


class VendorCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    org_name: str = Field(min_length=1, max_length=300)
    vendor_code: str | None = Field(default=None, min_length=1, max_length=100)


class VendorOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    party_id: str
    owner_user_id: str | None
    vendor_code: str | None
    deactivated_at: str | None
    created_at: str
    org_name: str | None
    person_name: str | None


class RFQLineBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_code: str = Field(min_length=1, max_length=100)
    unit_of_measure: str = Field(min_length=1, max_length=50)
    #: Exact decimal STRINGS — floats can never carry an exact amount (INV-09).
    quantity: str = Field(min_length=1, max_length=60)
    #: Optional target price (an RFQ may ask without a number).
    unit_price: str | None = Field(default=None, min_length=1, max_length=60)

    @model_validator(mode="after")
    def _exact_line_invariants(self) -> "RFQLineBody":
        """M-1/M-2/M-NEW discipline at the API boundary: parse + canonical
        exact-positive/magnitude/scale rules run HERE (→ 422), so an
        unrepresentable amount never reaches the service or PostgreSQL.
        The service re-applies the same function (defense in depth)."""
        if self.unit_price is not None:
            price = _parse_decimal(self.unit_price, field="unit_price")
            qty = _parse_decimal(self.quantity, field="quantity")
            checked_price, checked_qty = validate_purchase_input(price, qty)
            object.__setattr__(self, "unit_price", str(checked_price))
            object.__setattr__(self, "quantity", str(checked_qty))
        else:
            qty = _parse_decimal(self.quantity, field="quantity")
            _price, checked_qty = validate_purchase_input(Decimal("1"), qty)
            object.__setattr__(self, "quantity", str(checked_qty))
        return self


class RFQCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vendor_party_id: UUID
    currency: str = Field(min_length=3, max_length=3)
    lines: list[RFQLineBody] = Field(default_factory=list, max_length=200)


class RFQLineOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_code: str
    unit_of_measure: str
    quantity: str
    target_price: str | None


class RFQOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    vendor_party_id: str
    owner_user_id: str | None
    currency: str
    status: str
    awarded_order_id: str | None
    awarded_at: str | None
    created_at: str
    lines: list[RFQLineOut] = Field(default_factory=list)


class RFQTransitionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RFQAwardBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    prices: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(
        min_length=1, max_length=200
    )

    @model_validator(mode="after")
    def _exact_prices(self) -> "RFQAwardBody":
        self.prices = [
            str(validate_purchase_input(_parse_decimal(price, field="price"), Decimal(1))[0])
            for price in self.prices
        ]
        return self


class OrderLineBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_code: str = Field(min_length=1, max_length=100)
    unit_of_measure: str = Field(min_length=1, max_length=50)
    #: Exact decimal STRINGS — floats can never carry an exact amount (INV-09).
    quantity: str = Field(min_length=1, max_length=60)
    unit_price: str = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def _exact_line_invariants(self) -> "OrderLineBody":
        price = _parse_decimal(self.unit_price, field="unit_price")
        qty = _parse_decimal(self.quantity, field="quantity")
        checked_price, checked_qty = validate_purchase_input(price, qty)
        object.__setattr__(self, "unit_price", str(checked_price))
        object.__setattr__(self, "quantity", str(checked_qty))
        return self


class OrderCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vendor_party_id: UUID
    company_id: UUID
    currency: str = Field(min_length=3, max_length=3)
    rfq_id: UUID | None = None
    lines: list[OrderLineBody] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _rfq_xor_lines(self) -> "OrderCreateBody":
        """An award order carries NO lines (they come from the RFQ);
        a standalone order requires exactly the explicit lines."""
        if self.rfq_id is not None and self.lines:
            raise ValueError("awarded orders must not carry inline lines")
        if self.rfq_id is None and not self.lines:
            raise ValueError("standalone orders require lines")
        return self


class OrderLineOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_code: str
    unit_of_measure: str
    quantity: str
    unit_price: str


class OrderOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    vendor_party_id: str
    rfq_id: str | None
    company_id: str
    owner_user_id: str | None
    po_number: str | None
    currency: str
    status: str
    confirmed_at: str | None
    cancelled_at: str | None
    created_at: str
    received_at: str | None
    receipt_note: str | None
    draft_version: int
    lines: list[OrderLineOut] = Field(default_factory=list)


class ConfirmOrderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: UUID | None = None
    approval_request_id: UUID | None = None
    expected_version: int | None = Field(default=None, ge=1)


class OrderEditBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, strict=True)
    lines: list[OrderLineBody] = Field(min_length=1, max_length=200)


class ReceiveOrderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=500)


class OrderReceiptOut(BaseModel):
    received_at: str
    receipt_note: str | None


class ConfirmationStatusOut(BaseModel):
    draft_version: int
    edit_available: bool
    has_items: bool
    vendor_available: bool
    numbering_available: bool
    approval_required: bool
    approval_available: bool


class OrderApprovalOut(BaseModel):
    draft_version: int
    required: bool
    request_id: str | None
    status: str | None
    can_decide: bool


class OrderApprovalRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int | None = Field(default=None, ge=1)


class ConfirmOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str
    po_number: str
    total_minor: int


def _rfq_line_dicts(lines: list[RFQLineBody]) -> list[dict[str, object]]:
    return [
        {
            "product_code": line.product_code,
            "unit_of_measure": line.unit_of_measure,
            "quantity": Decimal(line.quantity),
            "unit_price": Decimal(line.unit_price) if line.unit_price else None,
        }
        for line in lines
    ]


def _order_line_dicts(lines: list[OrderLineBody]) -> list[dict[str, object]]:
    return [
        {
            "product_code": line.product_code,
            "unit_of_measure": line.unit_of_measure,
            "quantity": Decimal(line.quantity),
            "unit_price": Decimal(line.unit_price),
        }
        for line in lines
    ]


# --- vendors ------------------------------------------------------------------


@router_purchase.post("/vendors", response_model=VendorOut, status_code=status.HTTP_201_CREATED)
async def register_vendor(
    body: VendorCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(VENDOR_MANAGE))],
) -> VendorOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = VendorService(session)
        try:
            vendor_id = await service.register_vendor(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                actor=_actor(ctx),
                org_name=body.org_name,
                vendor_code=body.vendor_code,
            )
            row = await service.get_vendor(vendor_id)
        except VendorError as exc:
            raise _purchase_error(exc) from exc
    assert row is not None
    return VendorOut(**row)


@router_purchase.get("/vendors", response_model=list[VendorOut])
async def list_vendors(
    ctx: Annotated[SecurityContext, Depends(require_permission(VENDOR_READ))],
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str, Query(max_length=200)] = "",
    active: bool | None = None,
    party_id: UUID | None = None,
) -> list[VendorOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await VendorService(session).list_vendors(
            limit=page.limit, offset=page.offset, q=q, active=active, party_id=party_id
        )
    return [VendorOut(**r) for r in rows]


@router_purchase.get("/vendors/{vendor_id}", response_model=VendorOut)
async def get_vendor(
    vendor_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(VENDOR_READ))],
) -> VendorOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await VendorService(session).get_vendor(vendor_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "vendor not found")
    return VendorOut(**row)


@router_purchase.post("/vendors/{vendor_id}/deactivate", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_vendor(
    vendor_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(VENDOR_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await VendorService(session).deactivate_vendor(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                vendor_id=vendor_id,
            )
        except VendorNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except VendorError as exc:
            raise _purchase_error(exc) from exc


# --- RFQs ---------------------------------------------------------------------


@router_purchase.post("/rfqs", response_model=RFQOut, status_code=status.HTTP_201_CREATED)
async def create_rfq(
    body: RFQCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(RFQ_MANAGE))],
    request_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> RFQOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = PurchaseRFQService(session)
        try:
            rfq_id = await service.create_rfq(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                vendor_party_id=body.vendor_party_id,
                currency=body.currency,
                lines=_rfq_line_dicts(body.lines),
                request_key=request_key,
            )
            row = await service.get_rfq(rfq_id)
        except (RFQError, PurchasePricingError) as exc:
            raise _purchase_error(exc) from exc
    assert row is not None
    return RFQOut(**row)


@router_purchase.get("/rfqs", response_model=list[RFQOut])
async def list_rfqs(
    ctx: Annotated[SecurityContext, Depends(require_permission(RFQ_READ))],
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str, Query(max_length=200)] = "",
    state: Annotated[
        Literal["draft", "sent", "awarded", "cancelled"] | None, Query(alias="status")
    ] = None,
) -> list[RFQOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await PurchaseRFQService(session).list_rfqs(
            limit=page.limit, offset=page.offset, q=q, status=state
        )
    return [RFQOut(**r) for r in rows]


@router_purchase.get("/rfqs/{rfq_id}", response_model=RFQOut)
async def get_rfq(
    rfq_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(RFQ_READ))],
) -> RFQOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await PurchaseRFQService(session).get_rfq(rfq_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "RFQ not found")
    return RFQOut(**row)


@router_purchase.post("/rfqs/{rfq_id}/send", status_code=status.HTTP_204_NO_CONTENT)
async def send_rfq(
    rfq_id: UUID,
    body: RFQTransitionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(RFQ_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await PurchaseRFQService(session).send_rfq(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                rfq_id=rfq_id,
            )
        except RFQNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except RFQError as exc:
            raise _purchase_error(exc) from exc


@router_purchase.post("/rfqs/{rfq_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_rfq(
    rfq_id: UUID,
    body: RFQTransitionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(RFQ_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await PurchaseRFQService(session).cancel_rfq(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                rfq_id=rfq_id,
            )
        except RFQNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except RFQError as exc:
            raise _purchase_error(exc) from exc


# --- orders -------------------------------------------------------------------


@router_purchase.post(
    "/rfqs/{rfq_id}/award",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(RFQ_READ)), Depends(require_permission(ORDER_READ))],
)
async def award_rfq(
    rfq_id: UUID,
    body: RFQAwardBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> OrderOut:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        rfq = await PurchaseRFQService(session).get_rfq(rfq_id)
        if rfq is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "RFQ not found")
        service = PurchaseOrderService(session)
        try:
            order_id = await service.create_order(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                vendor_party_id=UUID(rfq["vendor_party_id"]),
                company_id=body.company_id,
                currency=rfq["currency"],
                rfq_id=rfq_id,
                quoted_prices=[Decimal(price) for price in body.prices],
            )
            row = await service.get_order(order_id)
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except (OrderError, RFQError, VendorError, PurchasePricingError) as exc:
            raise _purchase_error(exc) from exc
    assert row is not None
    return OrderOut(**row)


@router_purchase.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def create_order(
    body: OrderCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
    request_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> OrderOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = PurchaseOrderService(session)
        try:
            order_id = await service.create_order(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                vendor_party_id=body.vendor_party_id,
                company_id=body.company_id,
                currency=body.currency,
                rfq_id=body.rfq_id,
                lines=_order_line_dicts(body.lines),
                request_key=request_key,
            )
            row = await service.get_order(order_id)
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except (OrderError, RFQError, VendorError, PurchasePricingError) as exc:
            raise _purchase_error(exc) from exc
    assert row is not None
    return OrderOut(**row)


@router_purchase.get("/orders", response_model=list[OrderOut])
async def list_orders(
    ctx: Annotated[SecurityContext, Depends(require_permission(ORDER_READ))],
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str, Query(max_length=200)] = "",
    state: Annotated[
        Literal["open", "confirmed", "cancelled"] | None, Query(alias="status")
    ] = None,
    receipt_status: Literal["awaiting", "received"] | None = None,
    vendor_party_id: UUID | None = None,
) -> list[OrderOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await PurchaseOrderService(session).list_orders(
            limit=page.limit,
            offset=page.offset,
            q=q,
            status=state,
            receipt_status=receipt_status,
            vendor_party_id=vendor_party_id,
        )
    return [OrderOut(**r) for r in rows]


@router_purchase.get("/orders/{order_id}", response_model=OrderOut)
async def get_order(
    order_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(ORDER_READ))],
) -> OrderOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await PurchaseOrderService(session).get_order(order_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "order not found")
    return OrderOut(**row)


@router_purchase.patch("/orders/{order_id}", response_model=OrderOut)
async def edit_order(
    order_id: UUID,
    body: OrderEditBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> OrderOut:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        service = PurchaseOrderService(session)
        try:
            await service.edit_draft(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                order_id=order_id,
                expected_version=body.expected_version,
                lines=[line.model_dump() for line in body.lines],
            )
            order = await service.get_order(order_id)
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _purchase_error(exc) from exc
    assert order is not None
    return OrderOut(**order)


@router_purchase.get("/orders/{order_id}/approval", response_model=OrderApprovalOut)
async def order_approval_status(
    order_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> OrderApprovalOut:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        try:
            result = await PurchaseApprovalService(session).status(
                order_id=order_id, policy=policy, actor_id=str(ctx.user_id)
            )
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _purchase_error(exc) from exc
    return OrderApprovalOut(**result)


@router_purchase.post("/orders/{order_id}/approval", response_model=OrderApprovalOut)
async def request_order_approval(
    order_id: UUID,
    body: OrderApprovalRequestBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> OrderApprovalOut:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        try:
            result = await PurchaseApprovalService(session).request(
                order_id=order_id,
                policy=policy,
                actor_id=str(ctx.user_id),
                expected_version=body.expected_version,
            )
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _purchase_error(exc) from exc
    return OrderApprovalOut(**result)


@router_purchase.get("/orders/{order_id}/confirmation", response_model=ConfirmationStatusOut)
async def confirmation_status(
    order_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> ConfirmationStatusOut:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        try:
            state = await PurchaseOrderService(session).confirmation_status(
                order_id=order_id, policy=policy
            )
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _purchase_error(exc) from exc
    return ConfirmationStatusOut(**state)


@router_purchase.post("/orders/{order_id}/confirm", response_model=ConfirmOut)
async def confirm_order(
    order_id: UUID,
    body: ConfirmOrderBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> ConfirmOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = PurchaseOrderService(session)
        try:
            result = await service.confirm_order(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                order_id=order_id,
                company_id=body.company_id,
                approval_request_id=body.approval_request_id,
                expected_version=body.expected_version,
            )
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _purchase_error(exc) from exc
    return ConfirmOut(order_id=str(order_id), **result)


@router_purchase.post("/orders/{order_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_order(
    order_id: UUID,
    body: RFQTransitionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await PurchaseOrderService(session).cancel_order(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                order_id=order_id,
            )
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _purchase_error(exc) from exc


@router_purchase.post("/orders/{order_id}/receive", response_model=OrderReceiptOut)
async def receive_order(
    order_id: UUID,
    body: ReceiveOrderBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> OrderReceiptOut:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        try:
            receipt = await PurchaseOrderService(session).receive_order(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                order_id=order_id,
                note=body.note,
            )
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _purchase_error(exc) from exc
    return OrderReceiptOut(**receipt)


__all__ = ["PURCHASE_PREFIX", "router_purchase"]
