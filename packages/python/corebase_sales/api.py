"""Sales HTTP API — §30 Sales row (Phase 4), mounted by the composition root.

Same conventions as the Platform Core, Foundation, and CRM APIs:
- session auth through the ONE ``get_security_context`` (server-derived
  tenant — client-supplied tenant ids are structurally impossible: closed
  schemas, extra="forbid", no tenant/company authority fields on any body;
  ``company_id`` on orders is the ACTING fiscal company for numbering and
  is validated against this tenant's companies by FK + tenancy CHECK);
- every route authorizes through ``require_permission`` → PolicyService
  (INV-15/INV-21 single choke point);
- bounded pagination; validation → 422 (decimal parsing/magnitude at the
  schema boundary, CRM M-NEW pattern), state conflicts → 409, absent → 404,
  denials → 403 (never 500 for domain errors);
- responses carry the service-created persisted IDs.
"""

from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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

from .approvals import SalesApprovalService
from .orders import (
    ORDER_MANAGE,
    ORDER_READ,
    OrderError,
    OrderNotFoundError,
    SalesOrderService,
)
from .pricing import (
    PRICING_MANAGE,
    PRICING_READ,
    PriceBookError,
    PriceBookService,
    validate_price_input,
)
from .quotes import (
    QUOTE_MANAGE,
    QUOTE_READ,
    QuoteError,
    QuoteNotFoundError,
    SalesQuoteService,
)

SALES_PREFIX = "/sales"

router_sales = APIRouter(prefix=SALES_PREFIX, tags=["sales"])


def _sales_error(exc: ValueError) -> HTTPException:
    """Map Sales domain errors to transport semantics (never 500, never leak)."""
    if isinstance(exc, (QuoteError, OrderError, PriceBookError)):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return HTTPException(status.HTTP_409_CONFLICT, "request conflicts with Sales state")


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


class LineBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_code: str = Field(min_length=1, max_length=100)
    unit_of_measure: str = Field(min_length=1, max_length=50)
    #: Exact decimal STRINGS — floats can never carry an exact amount (INV-09).
    quantity: str = Field(min_length=1, max_length=60)
    unit_price: str = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def _exact_line_invariants(self) -> "LineBody":
        """M-1/M-2/M-NEW discipline at the API boundary: parse + canonical
        exact-positive/magnitude/scale rules run HERE (→ 422), so an
        unrepresentable amount never reaches the service or PostgreSQL.
        The service re-applies the same function (defense in depth)."""
        price = _parse_decimal(self.unit_price, field="unit_price")
        qty = _parse_decimal(self.quantity, field="quantity")
        checked_price, checked_qty = validate_price_input(price, qty)
        object.__setattr__(self, "unit_price", str(checked_price))
        object.__setattr__(self, "quantity", str(checked_qty))
        return self


class QuoteCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    party_id: UUID
    currency: str = Field(min_length=3, max_length=3)
    contact_party_id: UUID | None = None
    lines: list[LineBody] = Field(default_factory=list, max_length=200)


class QuoteUpdateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, le=2_147_483_646)
    party_id: UUID
    currency: str = Field(min_length=3, max_length=3)
    lines: list[LineBody] = Field(min_length=1, max_length=200)


class QuoteConvertBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: UUID
    expected_version: int = Field(ge=1, le=2_147_483_646)


class LineOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_code: str
    unit_of_measure: str
    quantity: str
    unit_price: str


class QuoteOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    party_id: str
    contact_party_id: str | None
    owner_user_id: str | None
    currency: str
    status: str
    version: int
    converted_order_id: str | None
    converted_at: str | None
    created_at: str
    lines: list[LineOut] = Field(default_factory=list)


class OrderCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_party_id: UUID
    company_id: UUID
    currency: str = Field(min_length=3, max_length=3)
    quote_id: UUID | None = None
    lines: list[LineBody] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _quote_xor_lines(self) -> "OrderCreateBody":
        """A conversion order carries NO lines (they come from the quote);
        a standalone order requires exactly the explicit lines."""
        if self.quote_id is not None and self.lines:
            raise ValueError("converted orders must not carry inline lines")
        return self


class ConfirmOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str
    order_number: str
    total_minor: int


class ConfirmOrderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: UUID | None = None
    approval_request_id: UUID | None = None
    expected_version: int = Field(default=1, ge=1, le=2_147_483_647)


class ConfirmationStatusOut(BaseModel):
    has_items: bool
    approval_required: bool
    approval_available: bool
    numbering_available: bool
    draft_version: int
    edit_available: bool


class OrderApprovalOut(BaseModel):
    required: bool
    request_id: str | None
    status: str | None
    can_decide: bool
    draft_version: int


class OrderApprovalRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(default=1, ge=1, le=2_147_483_647)


class OrderEditBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, le=2_147_483_646)
    lines: list[LineBody] = Field(min_length=1, max_length=200)


class OrderOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    customer_party_id: str
    quote_id: str | None
    company_id: str
    owner_user_id: str | None
    order_number: str | None
    currency: str
    status: str
    confirmed_at: str | None
    delivered_at: str | None
    cancelled_at: str | None
    created_at: str
    draft_version: int
    lines: list[LineOut] = Field(default_factory=list)


class PriceUpsertBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    party_id: UUID
    product_code: str = Field(min_length=1, max_length=100)
    #: Exact decimal STRING — floats can never carry an exact amount (INV-09).
    unit_price: str = Field(min_length=1, max_length=60)
    currency: str = Field(min_length=3, max_length=3)
    # Omitted preserves the original upsert. Explicit null requires no active row.
    expected_price_id: UUID | None = None

    @field_validator("unit_price")
    @classmethod
    def _exact_price(cls, v: str) -> str:
        checked, _qty = validate_price_input(_parse_decimal(v, field="unit_price"), Decimal("1"))
        return str(checked)


class PriceOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_code: str
    unit_price: str
    currency: str


class ListedPriceOut(PriceOut):
    id: UUID


class PriceResolveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    party_id: UUID
    product_code: str = Field(min_length=1, max_length=100)


def _line_dicts(lines: list[LineBody]) -> list[dict[str, object]]:
    return [
        {
            "product_code": line.product_code,
            "unit_of_measure": line.unit_of_measure,
            "quantity": Decimal(line.quantity),
            "unit_price": Decimal(line.unit_price),
        }
        for line in lines
    ]


# --- quotes -------------------------------------------------------------------


@router_sales.post("/quotes", response_model=QuoteOut, status_code=status.HTTP_201_CREATED)
async def create_quote(
    body: QuoteCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(QUOTE_MANAGE))],
    request_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> QuoteOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = SalesQuoteService(session)
        try:
            quote_id = await service.create_quote(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                party_id=body.party_id,
                currency=body.currency,
                contact_party_id=body.contact_party_id,
                lines=_line_dicts(body.lines),
                request_key=request_key,
            )
            row = await service.get_quote(quote_id)
        except QuoteNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except QuoteError as exc:
            raise _sales_error(exc) from exc
    assert row is not None
    return QuoteOut(**row)


@router_sales.get("/quotes", response_model=list[QuoteOut])
async def list_quotes(
    ctx: Annotated[SecurityContext, Depends(require_permission(QUOTE_READ))],
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str, Query(max_length=200)] = "",
    state: Annotated[Literal["open", "converted"] | None, Query(alias="status")] = None,
) -> list[QuoteOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await SalesQuoteService(session).list_quotes(
            limit=page.limit, offset=page.offset, q=q, status=state
        )
    return [QuoteOut(**r) for r in rows]


@router_sales.get("/quotes/{quote_id}", response_model=QuoteOut)
async def get_quote(
    quote_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(QUOTE_READ))],
) -> QuoteOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await SalesQuoteService(session).get_quote(quote_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "quote not found")
    return QuoteOut(**row)


@router_sales.patch("/quotes/{quote_id}", response_model=QuoteOut)
async def update_quote(
    quote_id: UUID,
    body: QuoteUpdateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(QUOTE_MANAGE))],
) -> QuoteOut:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        service = SalesQuoteService(session)
        try:
            await service.update_quote(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                quote_id=quote_id,
                expected_version=body.expected_version,
                party_id=body.party_id,
                currency=body.currency,
                lines=_line_dicts(body.lines),
            )
            row = await service.get_quote(quote_id)
        except QuoteNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except QuoteError as exc:
            raise _sales_error(exc) from exc
    assert row is not None
    return QuoteOut(**row)


# --- orders -------------------------------------------------------------------


@router_sales.post("/quotes/{quote_id}/convert", response_model=OrderOut, status_code=201)
async def convert_quote(
    quote_id: UUID,
    body: QuoteConvertBody,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> OrderOut:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        service = SalesOrderService(session)
        try:
            order_id, created = await service.convert_quote(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                quote_id=quote_id,
                company_id=body.company_id,
                expected_version=body.expected_version,
            )
            row = await service.get_order(order_id)
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except (OrderError, QuoteError) as exc:
            raise _sales_error(exc) from exc
    assert row is not None
    response.status_code = 201 if created else 200
    return OrderOut(**row)


@router_sales.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def create_order(
    body: OrderCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> OrderOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = SalesOrderService(session)
        try:
            order_id = await service.create_order(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                customer_party_id=body.customer_party_id,
                company_id=body.company_id,
                currency=body.currency,
                quote_id=body.quote_id,
                lines=_line_dicts(body.lines),
            )
            row = await service.get_order(order_id)
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _sales_error(exc) from exc
    assert row is not None
    return OrderOut(**row)


@router_sales.get("/orders", response_model=list[OrderOut])
async def list_orders(
    ctx: Annotated[SecurityContext, Depends(require_permission(ORDER_READ))],
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str, Query(max_length=200)] = "",
    state: Annotated[
        Literal["open", "confirmed", "delivered", "cancelled"] | None, Query(alias="status")
    ] = None,
) -> list[OrderOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await SalesOrderService(session).list_orders(
            limit=page.limit, offset=page.offset, q=q, status=state
        )
    return [OrderOut(**r) for r in rows]


@router_sales.get("/orders/{order_id}", response_model=OrderOut)
async def get_order(
    order_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(ORDER_READ))],
) -> OrderOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await SalesOrderService(session).get_order(order_id, for_share=True)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "order not found")
    return OrderOut(**row)


@router_sales.patch(
    "/orders/{order_id}",
    response_model=OrderOut,
    dependencies=[Depends(require_permission(ORDER_READ))],
)
async def edit_order(
    order_id: UUID,
    body: OrderEditBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> OrderOut:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        service = SalesOrderService(session)
        try:
            await service.edit_draft(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                order_id=order_id,
                expected_version=body.expected_version,
                lines=_line_dicts(body.lines),
            )
            row = await service.get_order(order_id)
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except (OrderError, QuoteError) as exc:
            raise _sales_error(exc) from exc
    assert row is not None
    return OrderOut(**row)


@router_sales.get("/orders/{order_id}/approval", response_model=OrderApprovalOut)
async def order_approval_status(
    order_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> OrderApprovalOut:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        try:
            result = await SalesApprovalService(session).status(
                order_id=order_id, policy=policy, actor_id=str(ctx.user_id)
            )
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _sales_error(exc) from exc
    return OrderApprovalOut(**result)


@router_sales.post("/orders/{order_id}/approval", response_model=OrderApprovalOut)
async def request_order_approval(
    order_id: UUID,
    body: OrderApprovalRequestBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> OrderApprovalOut:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        try:
            result = await SalesApprovalService(session).request(
                order_id=order_id,
                policy=policy,
                actor_id=str(ctx.user_id),
                expected_version=body.expected_version,
            )
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _sales_error(exc) from exc
    return OrderApprovalOut(**result)


@router_sales.post("/orders/{order_id}/confirm", response_model=ConfirmOut)
async def confirm_order(
    order_id: UUID,
    body: ConfirmOrderBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> ConfirmOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = SalesOrderService(session)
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
            raise _sales_error(exc) from exc
    return ConfirmOut(order_id=str(order_id), **result)


@router_sales.get("/orders/{order_id}/confirmation", response_model=ConfirmationStatusOut)
async def confirmation_status(
    order_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> ConfirmationStatusOut:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        try:
            state = await SalesOrderService(session).confirmation_status(
                order_id=order_id, policy=policy
            )
        except OrderNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except OrderError as exc:
            raise _sales_error(exc) from exc
    return ConfirmationStatusOut(**state)


@router_sales.post("/orders/{order_id}/deliver", status_code=status.HTTP_204_NO_CONTENT)
async def deliver_order(
    order_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await SalesOrderService(session).deliver_order(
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
            raise _sales_error(exc) from exc


@router_sales.post("/orders/{order_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_order(
    order_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(ORDER_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await SalesOrderService(session).cancel_order(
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
            raise _sales_error(exc) from exc


# --- pricing ------------------------------------------------------------------


@router_sales.get("/prices", response_model=list[ListedPriceOut])
async def list_prices(
    party_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(PRICING_READ))],
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str, Query(max_length=100)] = "",
) -> list[ListedPriceOut]:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        rows = await PriceBookService(session).list_prices(
            tenant_id=ctx.tenant_id,
            party_id=party_id,
            q=q,
            limit=page.limit,
            offset=page.offset,
        )
    return [
        ListedPriceOut(id=price_id, product_code=code, unit_price=str(price), currency=currency)
        for price_id, code, price, currency in rows
    ]


@router_sales.delete("/prices/{price_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_price(
    price_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PRICING_MANAGE))],
) -> None:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        await PriceBookService(session).archive_price(
            tenant_id=ctx.tenant_id,
            policy=policy,
            audit=AuditService(session),
            actor_id=str(ctx.user_id),
            actor=_actor(ctx),
            price_id=price_id,
        )


@router_sales.post("/prices", response_model=PriceOut, status_code=status.HTTP_201_CREATED)
async def upsert_price(
    body: PriceUpsertBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(PRICING_MANAGE))],
) -> PriceOut:
    settings = get_settings()
    price = Decimal(body.unit_price)
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = PriceBookService(session)
        try:
            await service.upsert_price(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                actor=_actor(ctx),
                party_id=body.party_id,
                product_code=body.product_code,
                unit_price=price,
                currency=body.currency,
                expected_price_id=(
                    body.expected_price_id
                    if "expected_price_id" in body.model_fields_set
                    else "any"
                ),
            )
            resolved = await service.resolve_price(
                tenant_id=ctx.tenant_id,
                party_id=body.party_id,
                product_code=body.product_code,
            )
        except PriceBookError as exc:
            raise _sales_error(exc) from exc
    assert resolved is not None
    return PriceOut(
        product_code=body.product_code,
        unit_price=str(resolved[0]),
        currency=resolved[1],
    )


@router_sales.post("/prices/resolve", response_model=PriceOut | None)
async def resolve_price(
    body: PriceResolveBody,
    ctx: Annotated[SecurityContext, Depends(require_permission(PRICING_READ))],
) -> PriceOut | None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        resolved = await PriceBookService(session).resolve_price(
            tenant_id=ctx.tenant_id,
            party_id=body.party_id,
            product_code=body.product_code,
        )
    if resolved is None:
        return None
    return PriceOut(
        product_code=body.product_code,
        unit_price=str(resolved[0]),
        currency=resolved[1],
    )


__all__ = ["SALES_PREFIX", "router_sales"]
