"""Inventory HTTP API — §30 Inventory row (Phase 6), mounted by the composition root.

Same conventions as the Platform Core, Foundation, CRM, Sales, and Purchase
APIs: session auth through the ONE ``get_security_context`` (server-derived
tenant; closed ``extra="forbid"`` schemas; no tenant/company authority
fields on bodies beyond the acting company/branch references validated
against this tenant), every route authorizes through ``require_permission``
→ PolicyService (INV-15/INV-21), bounded pagination, validation → 422
(exact-decimal parsing/magnitude at the schema boundary), state conflicts →
409, absent → 404, denials → 403 — never a 500 for domain errors.
"""

from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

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

from .catalog import (
    CATALOG_MANAGE,
    CATALOG_READ,
    REORDER_MANAGE,
    WAREHOUSE_MANAGE,
    WAREHOUSE_READ,
    InventoryCatalogService,
)
from .errors import (
    CatalogError,
    DocumentNotFoundError,
    DocumentStateError,
    InventoryError,  # noqa: F401 (error-mapper exhaustiveness contract)
    StockError,
    WarehouseNotFoundError,
)
from .quantities import QuantityError, _check_exact_nonnegative, _check_exact_positive
from .stock import (
    RECEIPT_MANAGE,
    RECEIPT_READ,
    SHIPMENT_MANAGE,
    SHIPMENT_READ,
    StockService,
)

INVENTORY_PREFIX = "/inventory"

router_inventory = APIRouter(prefix=INVENTORY_PREFIX, tags=["inventory"])


def _inventory_error(exc: ValueError) -> HTTPException:
    """Map Inventory domain errors to transport semantics (never 500)."""
    if isinstance(exc, DocumentNotFoundError):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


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


class WarehouseCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: UUID
    company_id: UUID
    code: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=300)


class WarehouseOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    branch_id: str
    company_id: str
    code: str
    name: str
    deactivated_at: str | None
    created_at: str


class ProductCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=300)
    unit_of_measure: str = Field(min_length=1, max_length=50)


class ProductOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    code: str
    name: str
    unit_of_measure_id: str
    unit_of_measure: str
    deactivated_at: str | None
    created_at: str


class ReorderPolicyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    warehouse_id: UUID
    product_id: UUID
    #: Exact decimal STRING — floats can never carry an exact threshold.
    reorder_point: str = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def _exact_point_invariants(self) -> "ReorderPolicyBody":
        """Exact-threshold invariants at the API boundary (→ 422); the
        service re-applies the same function (defense in depth)."""
        point = _parse_decimal(self.reorder_point, field="reorder_point")
        try:
            checked = _check_exact_nonnegative(point, field="reorder_point")
        except QuantityError as exc:
            raise ValueError(str(exc)) from exc
        object.__setattr__(self, "reorder_point", str(checked))
        return self


class ReorderPolicyOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    warehouse_id: str
    product_id: str
    reorder_point: str
    low_stock_flag: bool
    created_at: str


class DocumentLineBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: UUID
    #: Exact decimal STRINGS — floats can never carry an exact quantity (INV-09).
    quantity: str = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def _exact_line_invariants(self) -> "DocumentLineBody":
        """Exact-quantity invariants at the API boundary (→ 422); the
        service re-applies the same function (defense in depth)."""
        qty = _parse_decimal(self.quantity, field="quantity")
        try:
            checked = _check_exact_positive(qty, field="quantity")
        except QuantityError as exc:
            raise ValueError(str(exc)) from exc
        object.__setattr__(self, "quantity", str(checked))
        return self


class ReceiptCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    warehouse_id: UUID
    company_id: UUID | None = None
    lines: list[DocumentLineBody] = Field(min_length=1, max_length=200)


class ShipmentCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    warehouse_id: UUID
    company_id: UUID | None = None
    lines: list[DocumentLineBody] = Field(min_length=1, max_length=200)


class LineOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str
    quantity: str


class ReceiptOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    warehouse_id: str
    company_id: str
    owner_user_id: str | None
    receipt_number: str
    status: str
    received_at: str | None
    cancelled_at: str | None
    created_at: str
    lines: list[LineOut] = Field(default_factory=list)


class ShipmentOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    warehouse_id: str
    company_id: str
    owner_user_id: str | None
    shipment_number: str
    status: str
    shipped_at: str | None
    cancelled_at: str | None
    created_at: str
    lines: list[LineOut] = Field(default_factory=list)


class DocumentCreatedOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    number: str


class TransferCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_warehouse_id: UUID
    destination_warehouse_id: UUID
    lines: list[DocumentLineBody] = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=500)


class TransferOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    company_id: str
    source_warehouse_id: str
    destination_warehouse_id: str
    transfer_number: str
    note: str | None
    created_at: str
    lines: list[LineOut] = Field(default_factory=list)


class StockCountCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    warehouse_id: UUID
    product_id: UUID
    counted_quantity: str = Field(min_length=1, max_length=60)
    movement_count: str = Field(pattern=r"^[0-9]{1,19}$")
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _validate_count(self) -> "StockCountCreateBody":
        quantity = _parse_decimal(self.counted_quantity, field="counted_quantity")
        if quantity < 0:
            raise ValueError("A physical count cannot be negative.")
        _check_exact_nonnegative(quantity, field="counted_quantity")
        if int(self.movement_count) >= 2**63:
            raise ValueError("The stock movement count is invalid.")
        if not self.reason.strip():
            raise ValueError("Enter a reason for the count.")
        return self


class StockCountOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    warehouse_id: str
    product_id: str
    count_number: str
    previous_quantity: str
    counted_quantity: str
    difference: str
    movement_count: str
    reason: str
    created_at: str


class TransitionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LedgerEntryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    warehouse_id: str
    product_id: str
    direction: int
    quantity: str
    entry_kind: str
    source_type: str
    source_id: str | None
    #: The producing document when the entry originated from one (the ledger
    #: projection carries both nullable provenance columns).
    receipt_id: str | None = None
    shipment_id: str | None = None
    created_at: str


class StockProductOut(BaseModel):
    code: str
    name: str
    unit_of_measure: str


class StockLevelOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str
    balance: str
    movement_count: str
    product: StockProductOut | None = None


class StockLocationOut(BaseModel):
    id: str
    code: str
    name: str
    deactivated_at: str | None
    balance: str


def _line_dicts(lines: list[DocumentLineBody]) -> list[dict[str, object]]:
    return [{"product_id": line.product_id, "quantity": Decimal(line.quantity)} for line in lines]


# --- warehouses ----------------------------------------------------------------


@router_inventory.post(
    "/warehouses", response_model=WarehouseOut, status_code=status.HTTP_201_CREATED
)
async def create_warehouse(
    body: WarehouseCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(WAREHOUSE_MANAGE))],
) -> WarehouseOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = InventoryCatalogService(session)
        try:
            warehouse_id = await service.create_warehouse(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                branch_id=body.branch_id,
                company_id=body.company_id,
                code=body.code,
                name=body.name,
            )
            row = await service.get_warehouse(warehouse_id)
        except WarehouseNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except CatalogError as exc:
            raise _inventory_error(exc) from exc
    assert row is not None
    return WarehouseOut(**row)


@router_inventory.get("/warehouses", response_model=list[WarehouseOut])
async def list_warehouses(
    ctx: Annotated[SecurityContext, Depends(require_permission(WAREHOUSE_READ))],
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str | None, Query(max_length=100)] = None,
    active_only: bool = False,
    company_id: UUID | None = None,
) -> list[WarehouseOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await InventoryCatalogService(session).list_warehouses(
            limit=page.limit,
            offset=page.offset,
            q=q,
            active_only=active_only,
            company_id=company_id,
        )
    return [WarehouseOut(**r) for r in rows]


@router_inventory.get("/warehouses/{warehouse_id}", response_model=WarehouseOut)
async def get_warehouse(
    warehouse_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(WAREHOUSE_READ))],
) -> WarehouseOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await InventoryCatalogService(session).get_warehouse(warehouse_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "warehouse not found")
    return WarehouseOut(**row)


@router_inventory.post(
    "/warehouses/{warehouse_id}/deactivate", status_code=status.HTTP_204_NO_CONTENT
)
async def deactivate_warehouse(
    warehouse_id: UUID,
    body: TransitionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(WAREHOUSE_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await InventoryCatalogService(session).deactivate_warehouse(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                warehouse_id=warehouse_id,
            )
        except WarehouseNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except CatalogError as exc:
            raise _inventory_error(exc) from exc


# --- products ------------------------------------------------------------------


@router_inventory.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
async def create_product(
    body: ProductCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(CATALOG_MANAGE))],
) -> ProductOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = InventoryCatalogService(session)
        try:
            product_id = await service.create_product(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                code=body.code,
                name=body.name,
                unit_of_measure=body.unit_of_measure,
            )
            row = await service.get_product(product_id)
        except CatalogError as exc:
            raise _inventory_error(exc) from exc
    assert row is not None
    return ProductOut(**row)


@router_inventory.get("/products", response_model=list[ProductOut])
async def list_products(
    ctx: Annotated[SecurityContext, Depends(require_permission(CATALOG_READ))],
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str | None, Query(max_length=100)] = None,
    active_only: bool = False,
) -> list[ProductOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await InventoryCatalogService(session).list_products(
            limit=page.limit, offset=page.offset, q=q, active_only=active_only
        )
    return [ProductOut(**r) for r in rows]


@router_inventory.get("/products/{product_id}", response_model=ProductOut)
async def get_product(
    product_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(CATALOG_READ))],
) -> ProductOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await InventoryCatalogService(session).get_product(product_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "product not found")
    return ProductOut(**row)


@router_inventory.post("/products/{product_id}/deactivate", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_product(
    product_id: UUID,
    body: TransitionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(CATALOG_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await InventoryCatalogService(session).deactivate_product(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                product_id=product_id,
            )
        except CatalogError as exc:
            raise _inventory_error(exc) from exc


# --- reorder policies -----------------------------------------------------------


@router_inventory.put(
    "/reorder-policies",
    response_model=ReorderPolicyOut,
    status_code=status.HTTP_200_OK,
)
async def set_reorder_policy(
    body: ReorderPolicyBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(REORDER_MANAGE))],
) -> ReorderPolicyOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        service = InventoryCatalogService(session)
        try:
            await service.set_reorder_policy(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                warehouse_id=body.warehouse_id,
                product_id=body.product_id,
                reorder_point=Decimal(body.reorder_point),
            )
            row = await service.get_reorder_policy(body.warehouse_id, body.product_id)
        except CatalogError as exc:
            raise _inventory_error(exc) from exc
    assert row is not None
    return ReorderPolicyOut(**row)


@router_inventory.get(
    "/reorder-policies/{warehouse_id}/{product_id}",
    response_model=ReorderPolicyOut | None,
)
async def get_reorder_policy(
    warehouse_id: UUID,
    product_id: UUID,
    policy: Annotated[PolicyService, Depends(require_permission(REORDER_MANAGE))],
) -> ReorderPolicyOut | None:
    settings = get_settings()
    async with tenant_session(settings, policy.tenant_id, commit=False) as session:
        row = await InventoryCatalogService(session).get_reorder_policy(warehouse_id, product_id)
    return ReorderPolicyOut(**row) if row is not None else None


@router_inventory.delete(
    "/reorder-policies/{warehouse_id}/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_reorder_policy(
    warehouse_id: UUID,
    product_id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(REORDER_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await InventoryCatalogService(session).delete_reorder_policy(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor_id=str(ctx.user_id),
                warehouse_id=warehouse_id,
                product_id=product_id,
            )
        except CatalogError as exc:
            raise _inventory_error(exc) from exc


# --- receipts ---------------------------------------------------------------------


@router_inventory.post(
    "/receipts", response_model=DocumentCreatedOut, status_code=status.HTTP_201_CREATED
)
async def create_receipt(
    body: ReceiptCreateBody,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(RECEIPT_MANAGE))],
    request_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> DocumentCreatedOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            result = await StockService(session).receive(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                warehouse_id=body.warehouse_id,
                company_id=body.company_id,
                lines=_line_dicts(body.lines),
                request_key=request_key,
            )
        except (StockError, CatalogError) as exc:
            raise _inventory_error(exc) from exc
    if result.get("replayed"):
        response.status_code = status.HTTP_200_OK
    return DocumentCreatedOut(id=str(result["receipt_id"]), number=result["receipt_number"])


@router_inventory.get("/receipts", response_model=list[ReceiptOut])
async def list_receipts(
    ctx: Annotated[SecurityContext, Depends(require_permission(RECEIPT_READ))],
    page: Annotated[Page, Depends(Page)],
) -> list[ReceiptOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await StockService(session).list_receipts(limit=page.limit, offset=page.offset)
    return [
        ReceiptOut(
            id=r["id"],
            warehouse_id=r["warehouse_id"],
            company_id=r["company_id"],
            owner_user_id=None,
            receipt_number=r["receipt_number"],
            status=r["status"],
            received_at=r["received_at"],
            cancelled_at=None,
            created_at=r["created_at"],
            lines=[],
        )
        for r in rows
    ]


@router_inventory.get("/receipts/{receipt_id}", response_model=ReceiptOut)
async def get_receipt(
    receipt_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(RECEIPT_READ))],
) -> ReceiptOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await StockService(session).get_receipt(receipt_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "receipt not found")
    return ReceiptOut(**row)


@router_inventory.post("/receipts/{receipt_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_receipt(
    receipt_id: UUID,
    body: TransitionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(RECEIPT_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await StockService(session).cancel_receipt(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                receipt_id=receipt_id,
            )
        except DocumentNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except (DocumentStateError, StockError) as exc:
            raise _inventory_error(exc) from exc


# --- shipments ---------------------------------------------------------------------


@router_inventory.post(
    "/shipments", response_model=DocumentCreatedOut, status_code=status.HTTP_201_CREATED
)
async def create_shipment(
    body: ShipmentCreateBody,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(SHIPMENT_MANAGE))],
    request_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> DocumentCreatedOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            result = await StockService(session).ship(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                warehouse_id=body.warehouse_id,
                company_id=body.company_id,
                lines=_line_dicts(body.lines),
                request_key=request_key,
            )
        except (StockError, CatalogError) as exc:
            raise _inventory_error(exc) from exc
    if result.get("replayed"):
        response.status_code = status.HTTP_200_OK
    return DocumentCreatedOut(id=str(result["shipment_id"]), number=result["shipment_number"])


@router_inventory.get("/shipments", response_model=list[ShipmentOut])
async def list_shipments(
    ctx: Annotated[SecurityContext, Depends(require_permission(SHIPMENT_READ))],
    page: Annotated[Page, Depends(Page)],
) -> list[ShipmentOut]:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        rows = await StockService(session).list_shipments(limit=page.limit, offset=page.offset)
    return [
        ShipmentOut(
            id=r["id"],
            warehouse_id=r["warehouse_id"],
            company_id=r["company_id"],
            owner_user_id=None,
            shipment_number=r["shipment_number"],
            status=r["status"],
            shipped_at=r["shipped_at"],
            cancelled_at=None,
            created_at=r["created_at"],
            lines=[],
        )
        for r in rows
    ]


@router_inventory.get("/shipments/{shipment_id}", response_model=ShipmentOut)
async def get_shipment(
    shipment_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(SHIPMENT_READ))],
) -> ShipmentOut:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        row = await StockService(session).get_shipment(shipment_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "shipment not found")
    return ShipmentOut(**row)


@router_inventory.post("/shipments/{shipment_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_shipment(
    shipment_id: UUID,
    body: TransitionBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(SHIPMENT_MANAGE))],
) -> None:
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id) as session:
        try:
            await StockService(session).cancel_shipment(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                shipment_id=shipment_id,
            )
        except DocumentNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except (DocumentStateError, StockError) as exc:
            raise _inventory_error(exc) from exc


# --- transfers ---------------------------------------------------------------------


@router_inventory.post(
    "/transfers",
    response_model=DocumentCreatedOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(RECEIPT_MANAGE))],
)
async def create_transfer(
    body: TransferCreateBody,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(SHIPMENT_MANAGE))],
    request_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> DocumentCreatedOut:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        try:
            result = await StockService(session).transfer(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                source_warehouse_id=body.source_warehouse_id,
                destination_warehouse_id=body.destination_warehouse_id,
                lines=[line.model_dump() for line in body.lines],
                request_key=request_key,
                note=body.note,
            )
        except (CatalogError, StockError) as exc:
            raise _inventory_error(exc) from exc
    if result.get("replayed"):
        response.status_code = status.HTTP_200_OK
    return DocumentCreatedOut(id=str(result["id"]), number=result["number"])


@router_inventory.get(
    "/transfers",
    response_model=list[TransferOut],
    dependencies=[Depends(require_permission(RECEIPT_READ))],
)
async def list_transfers(
    ctx: Annotated[SecurityContext, Depends(require_permission(SHIPMENT_READ))],
    page: Annotated[Page, Depends(Page)],
) -> list[TransferOut]:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        rows = await StockService(session).list_transfers(limit=page.limit, offset=page.offset)
    return [TransferOut(**row) for row in rows]


@router_inventory.get(
    "/transfers/{transfer_id}",
    response_model=TransferOut,
    dependencies=[Depends(require_permission(RECEIPT_READ))],
)
async def get_transfer(
    transfer_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(SHIPMENT_READ))],
) -> TransferOut:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        row = await StockService(session).get_transfer(transfer_id)
    if row is None:
        raise _inventory_error(DocumentNotFoundError("Transfer not found."))
    return TransferOut(**row)


# --- physical stock counts ----------------------------------------------------------


@router_inventory.post(
    "/stock-counts",
    response_model=DocumentCreatedOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(RECEIPT_MANAGE))],
)
async def create_stock_count(
    body: StockCountCreateBody,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(require_permission(SHIPMENT_MANAGE))],
    request_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> DocumentCreatedOut:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        try:
            result = await StockService(session).record_count(
                tenant_id=ctx.tenant_id,
                policy=policy,
                audit=AuditService(session),
                actor=_actor(ctx),
                actor_id=str(ctx.user_id),
                warehouse_id=body.warehouse_id,
                product_id=body.product_id,
                counted_quantity=Decimal(body.counted_quantity),
                expected_movement_count=int(body.movement_count),
                reason=body.reason,
                request_key=request_key,
            )
        except (CatalogError, StockError, QuantityError) as exc:
            raise _inventory_error(exc) from exc
    if result.get("replayed"):
        response.status_code = status.HTTP_200_OK
    return DocumentCreatedOut(id=str(result["id"]), number=result["number"])


@router_inventory.get(
    "/stock-counts",
    response_model=list[StockCountOut],
    dependencies=[Depends(require_permission(RECEIPT_READ))],
)
async def list_stock_counts(
    ctx: Annotated[SecurityContext, Depends(require_permission(SHIPMENT_READ))],
    page: Annotated[Page, Depends(Page)],
) -> list[StockCountOut]:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        rows = await StockService(session).list_counts(limit=page.limit, offset=page.offset)
    return [StockCountOut(**row) for row in rows]


@router_inventory.get(
    "/stock-counts/{count_id}",
    response_model=StockCountOut,
    dependencies=[Depends(require_permission(RECEIPT_READ))],
)
async def get_stock_count(
    count_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(SHIPMENT_READ))],
) -> StockCountOut:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        row = await StockService(session).get_count(count_id)
    if row is None:
        raise _inventory_error(DocumentNotFoundError("Stock count not found."))
    return StockCountOut(**row)


# --- ledger / stock levels -----------------------------------------------------------


@router_inventory.get(
    "/warehouses/{warehouse_id}/stock-levels",
    response_model=list[StockLevelOut],
    response_model_exclude_none=True,
)
async def get_stock_levels(
    warehouse_id: UUID,
    policy: Annotated[PolicyService, Depends(require_permission(WAREHOUSE_READ))],
    page: Annotated[Page, Depends(Page)],
    product_id: UUID | None = None,
    q: Annotated[str, Query(max_length=100)] = "",
    include_product: bool = False,
) -> list[StockLevelOut]:
    q = q.strip()
    if q or include_product:
        try:
            policy.require(CATALOG_READ)
        except PermissionError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden") from exc
    settings = get_settings()
    async with tenant_session(settings, policy.tenant_id, commit=False) as session:
        if await InventoryCatalogService(session).get_warehouse(warehouse_id) is None:
            raise HTTPException(status_code=404, detail="Warehouse not found.")
        rows = await StockService(session).stock_levels(
            warehouse_id,
            limit=page.limit,
            offset=page.offset,
            product_id=product_id,
            q=q,
            include_product=include_product,
        )
    return [StockLevelOut(**r) for r in rows]


@router_inventory.get(
    "/products/{product_id}/stock-locations",
    response_model=list[StockLocationOut],
    dependencies=[Depends(require_permission(CATALOG_READ))],
)
async def get_stock_locations(
    product_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(WAREHOUSE_READ))],
    page: Annotated[Page, Depends(Page)],
) -> list[StockLocationOut]:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        if await InventoryCatalogService(session).get_product(product_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "product not found")
        rows = await StockService(session).stock_locations(
            product_id, limit=page.limit, offset=page.offset
        )
    return [StockLocationOut(**row) for row in rows]


@router_inventory.get("/warehouses/{warehouse_id}/ledger", response_model=list[LedgerEntryOut])
async def get_ledger(
    warehouse_id: UUID,
    ctx: Annotated[SecurityContext, Depends(require_permission(WAREHOUSE_READ))],
    page: Annotated[Page, Depends(Page)],
    product_id: UUID | None = None,
    newest_first: bool = False,
    movement_type: Literal["receipt", "shipment", "transfer", "stock_count"] | None = None,
    created_from: AwareDatetime | None = None,
    created_before: AwareDatetime | None = None,
) -> list[LedgerEntryOut]:
    if created_from is not None and created_before is not None and created_from >= created_before:
        raise HTTPException(422, "created_from must be earlier than created_before")
    settings = get_settings()
    async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
        if await InventoryCatalogService(session).get_warehouse(warehouse_id) is None:
            raise HTTPException(status_code=404, detail="Warehouse not found.")
        rows = await StockService(session).ledger_entries(
            warehouse_id,
            limit=page.limit,
            offset=page.offset,
            product_id=product_id,
            newest_first=newest_first,
            source_type=f"inventory.{movement_type}" if movement_type else None,
            created_from=created_from,
            created_before=created_before,
        )
    return [LedgerEntryOut(**r) for r in rows]


__all__ = ["INVENTORY_PREFIX", "router_inventory"]
